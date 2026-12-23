//! Whether the text of a query shows that its result is small, the counterpart of rules/sql.py.
use std::collections::{HashMap, HashSet};

use tree_sitter::Node;

use crate::syntax::*;

const CATALOGS: &[&str] = &["sqlite_master", "sqlite_schema", "information_schema", "pg_catalog"];
const AGGREGATES: &[&str] = &["count", "min", "max", "sum", "avg", "total"];
const ONE_ROW: &[&str] = &["select sqlite_version()", "select version()"];
const SAME_TEXT: &[&str] = &["format", "strip", "lstrip", "rstrip"];
const WRAPPERS: &[&str] = &["text", "dedent", "textwrap.dedent", "sqlalchemy.text"];
const EXECUTES: &[&str] = &["execute", "executemany"];
const OTHER_RESULTS: &[&str] = &["callproc", "nextset", "executescript"];

fn is_value(word: &str) -> bool {
    (!word.is_empty() && word.chars().all(|c| c.is_ascii_digit()))
        || ["?", "%s", "{}"].contains(&word)
        || word.starts_with(':')
        || word.starts_with('$')
}

fn bounded_query(text: &str) -> bool {
    let lower = text.to_lowercase();
    let lines: Vec<&str> = lower.split('\n').map(|l| l.split("--").next().unwrap_or("")).collect();
    let joined = lines.join(" ").split_whitespace().collect::<Vec<_>>().join(" ");
    let query = joined.trim_end_matches([';', ' ']);
    if query.starts_with("pragma ") || ONE_ROW.contains(&query) || from_catalog(query) {
        return true;
    }
    if let Some((_, rest)) = query.rsplit_once(" limit ") {
        let spaced = rest.replace(',', " , ");
        let words: Vec<&str> = spaced.split_whitespace().collect();
        if (words.len() == 1 || words.len() == 3 && [",", "offset"].contains(&words[1]))
            && is_value(words[0]) && is_value(words[words.len() - 1]) {
            return true;
        }
    }
    one_row(query)
}

/// Whether the table of the query itself, not of a filter in it, is a schema table.
fn from_catalog(query: &str) -> bool {
    if !query.starts_with("select ") || query.contains(" union ") { return false; }
    let words: Vec<&str> = query.split(' ').collect();
    let mut depth = 0i64;
    for pair in words.windows(2) {
        if pair[0] == "from" && depth == 0 {
            return pair[1].trim_matches(['(', ')', ';', ',']).split('.')
                .any(|part| CATALOGS.contains(&part.trim_matches(['"', '`', '[', ']'])));
        }
        depth += pair[0].matches('(').count() as i64 - pair[0].matches(')').count() as i64;
    }
    false
}

/// `select count(*), max(a) from t`: aggregates only, so one row.
fn one_row(query: &str) -> bool {
    let Some(rest) = query.strip_prefix("select ") else { return false };
    if [" group by ", " union ", " over ", " over("].iter().any(|word| query.contains(word)) { return false; }
    let mut selected = rest.split(" from ").next().unwrap_or("").to_string();
    while !selected.is_empty() {
        let Some((name, after)) = selected.split_once('(') else { return false };
        let Some((argument, after)) = after.split_once(')') else { return false };
        if !AGGREGATES.contains(&name.trim()) || argument.contains(',') || argument.contains('(') { return false; }
        let mut after = after.trim();
        if after.starts_with("as ") {
            after = after.find(',').map_or("", |i| &after[i..]);
        }
        if after.is_empty() { return true; }
        let Some(next) = after.strip_prefix(',') else { return false };
        selected = next.trim().to_string();
    }
    false
}

/// The literal text of a string node, with `{}` for each part that is not known. None for bytes.
fn literal(e: Node, src: &[u8]) -> Option<String> {
    let mut out = String::new();
    let (mut raw, mut format) = (false, false);
    let mut cursor = e.walk();
    for part in e.children(&mut cursor) {
        match part.kind() {
            "string_start" => {
                let prefix = txt(part, src).to_lowercase();
                if prefix.contains('b') { return None; }
                raw = prefix.contains('r');
                format = prefix.contains('f');
            }
            "string_content" => {
                let mut content = txt(part, src).to_string();
                if !raw {
                    content = content.replace("\\\r\n", "").replace("\\\n", "").replace("\\n", "\n")
                        .replace("\\t", " ").replace("\\r", " ").replace("\\\"", "\"").replace("\\'", "'");
                }
                if format {
                    content = content.replace("{{", "{").replace("}}", "}");
                }
                out.push_str(&content);
            }
            "interpolation" => out.push_str("{}"),
            _ => {}
        }
    }
    Some(out)
}

/// How often a scope (node id) binds a name, and the values of its plain assignments.
type Assigned<'t> = HashMap<(usize, String), (usize, Vec<Node<'t>>)>;

fn assignments<'t>(scope: Node<'t>, name: &str, src: &[u8]) -> (usize, Vec<Node<'t>>) {
    let binds = occurrences(scope, name, src, false).1;
    if binds == 0 { return (0, Vec::new()); }
    let values = scope_nodes(scope).into_iter()
        .filter(|n| n.kind() == "assignment" && field(*n, "type").is_none()
            && !outer(*n).is_some_and(|p| p.kind() == "assignment")
            && field(*n, "left").map(unwrap_target)
                .is_some_and(|l| l.kind() == "identifier" && txt(l, src) == name))
        .filter_map(|n| field(n, "right"))
        .collect();
    (binds, values)
}

/// The literal text of a query (= rules/sql.py `_text`).
fn text<'t>(
    e: Node<'t>, scopes: &[Node<'t>], src: &[u8], imports: &HashMap<String, String>, seen: &HashSet<String>,
    assigned: &mut Assigned<'t>,
) -> Option<String> {
    let e = unwrap(e);
    match e.kind() {
        "string" => literal(e, src),
        "concatenated_string" => {
            let mut out = String::new();
            for part in named_children(e).into_iter().filter(|p| p.kind() == "string") {
                out.push_str(&literal(part, src)?);
            }
            Some(out)
        }
        "binary_operator" => {
            let op = field(e, "operator").map(|o| txt(o, src)).unwrap_or("");
            if op != "+" && op != "%" { return None; }
            let left = field(e, "left").and_then(|l| text(l, scopes, src, imports, seen, assigned));
            if op == "%" { return left; }
            let right = field(e, "right").and_then(|r| text(r, scopes, src, imports, seen, assigned));
            if left.is_none() && right.is_none() { return None; }
            Some(left.unwrap_or_else(|| "{}".into()) + &right.unwrap_or_else(|| "{}".into()))
        }
        "call" => {
            let f = callee(e)?;
            if f.kind() == "attribute" && SAME_TEXT.contains(&attr_name(f, src)) {
                return field(f, "object").and_then(|o| text(o, scopes, src, imports, seen, assigned));
            }
            let wrapper = qualname(f, src, imports).is_some_and(|q| WRAPPERS.contains(&q.as_str()));
            let first = call_args(e).0.into_iter().next()?;
            if wrapper { text(first, scopes, src, imports, seen, assigned) } else { None }
        }
        "identifier" => {
            let name = txt(e, src).to_string();
            if seen.contains(&name) { return None; }
            for &scope in scopes {
                let (binds, values) = assigned.entry((scope.id(), name.clone()))
                    .or_insert_with(|| assignments(scope, &name, src)).clone();
                if binds == 0 { continue; }
                if binds != 1 || values.len() != 1 { return None; }
                let mut seen = seen.clone();
                seen.insert(name);
                return text(values[0], scopes, src, imports, &seen, assigned);
            }
            None
        }
        _ => None,
    }
}

/// The query of `x.execute(query)`.
fn executed<'t>(call: Node<'t>, src: &[u8]) -> Option<Node<'t>> {
    let mut call = unwrap(call);
    if call.kind() == "await" { call = unwrap(call.named_child(0)?); }
    if call.kind() != "call" { return None; }
    let f = callee(call)?;
    if f.kind() != "attribute" || !EXECUTES.contains(&attr_name(f, src)) { return None; }
    call_args(call).0.into_iter().next()
}

/// What the write `n` gives its name: `Some(Some(value))` for `n = value`, `n := value` and
/// `with value as n`, `Some(None)` for any other write, `None` when `n` is not written.
fn write<'t>(n: Node<'t>) -> Option<Option<Node<'t>>> {
    let mut cur = n;
    let mut part = false; // one element of a tuple or list target
    while let Some(p) = outer(cur) {
        match p.kind() {
            "pattern_list" | "tuple_pattern" | "list_pattern" | "list_splat_pattern" | "tuple" | "list"
            | "expression_list" => {
                cur = p;
                part = true;
            }
            "assignment" if same(field(p, "left"), cur) => {
                return Some(if part { None } else { assign_targets(p).1 });
            }
            "named_expression" if same(field(p, "name"), cur) => return Some(field(p, "value")),
            "as_pattern_target" => {
                let pattern = outer(p)?;
                let entered = outer(pattern).is_some_and(|o| o.kind() == "with_item");
                return entered.then(|| pattern.named_child(0).map(unwrap));
            }
            "augmented_assignment" | "for_statement" | "for_in_clause" if same(field(p, "left"), cur) => {
                return Some(None);
            }
            "delete_statement" => return Some(None),
            _ => return None,
        }
    }
    None
}

/// Something that happens to an object that may hold rows.
struct Event<'t> {
    at: usize,
    /// Handed to a call, so that it may come back with other rows.
    given: bool,
    /// None is a query that cannot be read, or a value that the object gets from somewhere else.
    query: Option<Node<'t>>,
}

/// What is known about the queries of the file, worked out one time (the keys are node ids).
#[derive(Default)]
pub(crate) struct Queries<'t> {
    events: HashMap<usize, HashMap<String, Vec<Event<'t>>>>,
    bounded: HashMap<usize, bool>,
    assigned: Assigned<'t>,
}

/// What happens in `scope` to each object (= rules/sql.py `_events`).
fn events<'t>(scope: Node<'t>, src: &[u8]) -> HashMap<String, Vec<Event<'t>>> {
    let mut events: HashMap<String, Vec<Event>> = HashMap::new();
    let mut event = |object: Node, at: usize, given: bool, query: Option<Node<'t>>| {
        if let Some(name) = dotted(object, src) {
            events.entry(name).or_default().push(Event { at, given, query });
        }
    };
    for n in scope_nodes(scope) {
        let at = n.start_byte();
        match n.kind() {
            "call" => {
                let (args, keywords) = call_args(n);
                if let Some(f) = callee(n).filter(|f| f.kind() == "attribute") {
                    let method = attr_name(f, src);
                    if let Some(object) = field(f, "object") {
                        if EXECUTES.contains(&method) {
                            event(object, at, false, args.first().copied());
                        } else if OTHER_RESULTS.contains(&method) {
                            event(object, at, true, None);
                        }
                    }
                }
                for a in args.into_iter().chain(keywords.into_iter().filter_map(|k| field(k, "value"))) {
                    event(a, at, true, None);
                }
            }
            "identifier" | "attribute" if n.kind() == "attribute" || is_variable(n) => {
                let Some(value) = write(n) else { continue };
                let mut value = value.map(unwrap);
                if let Some(v) = value.filter(|v| v.kind() == "await") { value = v.named_child(0).map(unwrap); }
                let cursor = value.is_some_and(|v| v.kind() == "call"
                    && callee(v).is_some_and(|f| f.kind() == "attribute" && attr_name(f, src) == "cursor"));
                if !cursor { // a new cursor has no rows yet
                    event(n, at, false, value.and_then(|v| executed(v, src)));
                }
            }
            _ => {}
        }
    }
    events
}

/// Whether every query that `node` (`x.fetchall()`) can return the rows of is bounded
/// (= rules/sql.py `bounded_fetch`).
pub(crate) fn bounded_fetch<'t>(
    node: Node<'t>, src: &[u8], imports: &HashMap<String, String>, known: &mut Queries<'t>,
) -> bool {
    let Some(object) = callee(node).and_then(|f| field(f, "object")) else { return false };
    let here = node.start_byte();
    let (mut scope, mut loop_end) = (node, here);
    while let Some(p) = scope.parent() {
        scope = p;
        match scope.kind() {
            "function_definition" => break,
            "for_statement" | "while_statement" => loop_end = loop_end.max(scope.end_byte()),
            _ => {}
        }
    }
    let mut scopes = vec![scope];
    if scope.kind() == "function_definition" {
        let mut module = scope;
        while let Some(p) = module.parent() { module = p; }
        scopes.push(module);
    }
    let Queries { events: all, bounded, assigned } = known;
    let mut is_bounded = |query: Node<'t>| *bounded.entry(query.id()).or_insert_with(|| {
        text(query, &scopes, src, imports, &HashSet::new(), assigned).is_some_and(|t| bounded_query(&t))
    });
    if let Some(query) = executed(object, src) { return is_bounded(query); }
    let all = all.entry(scope.id()).or_insert_with(|| events(scope, src));
    let Some(of_object) = dotted(object, src).and_then(|name| all.get(&name)) else { return false };
    let (mut last, mut handed, mut found) = (0, Vec::new(), false);
    for event in of_object.iter().filter(|e| e.at < loop_end) {
        if event.given {
            handed.push(event.at);
        } else if event.query.is_some_and(&mut is_bounded) {
            last = last.max(event.at);
            found = true;
        } else {
            return false;
        }
    }
    found && !handed.into_iter().any(|at| last < at && at < here)
}
