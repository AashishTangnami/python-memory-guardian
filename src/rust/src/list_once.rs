//! Memory swell: a list used once, the counterpart of src/python/rules/list_once.py.
use std::collections::{HashMap, HashSet};

use tree_sitter::Node;

use crate::positions::*;
use crate::syntax::*;
use crate::tables::*;
use crate::visitor::*;

// ---------------------------------------------------------------- memory swell: a list used once
// Mirrors _list_once in src/python/rules/list_once.py: `name = list(x)` or `name = [comprehension]`, then `name` used
// exactly once, only to iterate it. Not reported when the list is used again, indexed, sliced, measured
// with len(), or rebound.
pub(crate) const ITERATING_CALLS: &[&str] = &["sum", "any", "all", "min", "max", "iter", "enumerate", "zip"];

const OTHER_CHANGING_METHODS: &[&str] = &["sort", "reverse", "close", "execute", "executemany",
    "difference_update", "intersection_update", "symmetric_difference_update"];
const STARTS_WORK: &[&str] = &["submit", "create_task", "ensure_future", "start", "apply_async",
    "run_coroutine_threadsafe", "Thread", "Process"];
const READ_ONLY_CALLS: &[&str] = &["sum", "any", "all", "min", "max", "sorted", "set", "frozenset", "tuple",
    "print", "len", "str", "repr", "int", "float", "bool", "iter", "enumerate", "zip", "isinstance", "format"];
const OWN_SOURCES: &[&str] = &["range", "open", "io.open", "csv.reader", "csv.DictReader"];
const OPENERS: &[&str] = &["open", "io.open"];

pub(crate) fn call_name(call: Node, src: &[u8]) -> Option<String> {
    callee(call).filter(|f| f.kind() == "identifier").map(|f| txt(f, src).to_string())
}

/// Positional arguments of a call (keyword arguments and comments left out); a generator-expression argument
/// (`f(x for x in y)`) is the single argument.
pub(crate) fn positional_args(call: Node) -> Vec<Node> {
    match field(call, "arguments") {
        Some(a) if a.kind() == "generator_expression" => vec![a],
        Some(a) => named_children(a).into_iter().map(unwrap).filter(|c| !["keyword_argument", "comment"].contains(&c.kind())).collect(),
        None => vec![],
    }
}

pub(crate) fn direct_iteration(n: Node, src: &[u8]) -> Option<String> {
    let p = outer(n)?;
    match p.kind() {
        "for_statement" if same(field(p, "right"), n) => Some("a for loop".into()),
        "for_in_clause" if same(field(p, "right"), n) => Some("a comprehension".into()),
        "argument_list" => {
            let call = p.parent().filter(|c| c.kind() == "call")?;
            let f = call_name(call, src)?;
            ITERATING_CALLS.contains(&f.as_str()).then(|| format!("{f}()"))
        }
        _ => None,
    }
}

/// Positional parameter names, in order, up to `*`, `*args` or `**kwargs`.
pub(crate) fn positional_params(func: Node, src: &[u8]) -> Vec<String> {
    let mut out = Vec::new();
    let Some(params) = field(func, "parameters") else { return out };
    for c in named_children(params) {
        match c.kind() {
            "identifier" => out.push(txt(c, src).to_string()),
            "default_parameter" | "typed_default_parameter" => {
                if let Some(nm) = field(c, "name").filter(|x| x.kind() == "identifier") { out.push(txt(nm, src).to_string()); } else { break; }
            }
            "typed_parameter" => match named_children(c).into_iter().find(|x| x.kind() == "identifier") {
                Some(nm) if !same(field(c, "type"), nm) => out.push(txt(nm, src).to_string()),
                _ => break,
            },
            "positional_separator" | "comment" => {}
            _ => break,
        }
    }
    out
}

/// Whether `load` can run more than once for one run of `start` (the assignment that builds the list;
/// `None` for a parameter): it sits in a loop, or in a part of a comprehension that runs for each item,
/// and `start` is not inside that same loop (= rules/list_once.py `_read_again`).
pub(crate) fn read_again(load: Node, start: Option<Node>) -> bool {
    let mut around = HashSet::new();
    let mut up = start;
    while let Some(a) = up {
        around.insert(a.id());
        up = a.parent();
    }
    let first_clause = |p: Node| named_children(p).into_iter().find(|c| c.kind() == "for_in_clause").map(|c| c.id());
    let mut child = load;
    while let Some(p) = outer(child) {
        if around.contains(&p.id()) { break; }
        match p.kind() {
            "for_statement" if same(field(p, "body"), child) => return true,
            "while_statement" if same(field(p, "body"), child) || same(field(p, "condition"), child) => return true,
            k if COMPREHENSIONS.contains(&k) && first_clause(p) != Some(child.id()) => return true,
            // Only the first iterable of a comprehension is evaluated once.
            "for_in_clause" if !same(field(p, "right"), child) || outer(p).and_then(first_clause) != Some(p.id()) => return true,
            _ => {}
        }
        child = p;
    }
    false
}

/// Whether `n` is written to: `x = ..`, `x += ..`, `for x in ..`, `x := ..`, `with .. as x`, `del x`.
/// `n` may be one element of a tuple or list target. `except .. as x`, imports and `global` are not
/// counted: CPython's ast has no name node there.
fn written(n: Node) -> bool {
    let mut cur = n;
    while let Some(p) = outer(cur) {
        match p.kind() {
            "pattern_list" | "tuple_pattern" | "list_pattern" | "list_splat_pattern" | "tuple" | "list"
            | "expression_list" | "as_pattern_target" => cur = p,
            "assignment" | "augmented_assignment" | "for_statement" | "for_in_clause" => return same(field(p, "left"), cur),
            "named_expression" => return same(field(p, "name"), cur),
            "as_pattern" => return same(field(p, "alias"), cur) && outer(p).is_some_and(|o| o.kind() == "with_item"),
            "delete_statement" => return true,
            _ => return false,
        }
    }
    false
}

/// A call other than a short list of calls that change nothing.
fn is_other_call(x: Node, src: &[u8]) -> bool {
    x.kind() == "call" && !call_name(x, src).is_some_and(|f| READ_ONLY_CALLS.contains(&f.as_str()))
}

fn calls_something(value: Node, src: &[u8]) -> bool {
    let mut found = false;
    for_each_node(value, |x| found |= is_other_call(x, src));
    found
}

/// `range(..)`, a file, a CSV reader or a generator function of this file, or a name bound to one.
fn own_source(e: Node, src: &[u8], generators: &HashSet<String>, names: &HashSet<String>) -> bool {
    match e.kind() {
        "identifier" => names.contains(txt(e, src)),
        "call" => callee(e).and_then(|f| dotted(f, src))
            .is_some_and(|f| OWN_SOURCES.contains(&f.as_str()) || generators.contains(&f)),
        _ => false,
    }
}

/// The names that a scope with these nodes binds to such a source (= rules/list_once.py `_own_names`).
fn own_names(nodes: &[Node], src: &[u8], generators: &HashSet<String>) -> HashSet<String> {
    let mut names = HashSet::new();
    for &n in nodes {
        let (target, bound) = match n.kind() {
            "assignment" if field(n, "type").is_none() && !outer(n).is_some_and(|p| p.kind() == "assignment") => {
                (field(n, "left"), field(n, "right"))
            }
            "as_pattern" if outer(n).is_some_and(|p| p.kind() == "with_item") => {
                (field(n, "alias").and_then(|a| a.named_child(0)), n.named_child(0).map(unwrap))
            }
            _ => continue,
        };
        let (Some(target), Some(bound)) = (target.map(unwrap_target), bound) else { continue };
        if target.kind() == "identifier" && own_source(bound, src, generators, &names) {
            names.insert(txt(target, src).to_string());
        }
    }
    names
}

/// A list that gets the same items whether it is built at once or item by item (= rules/list_once.py
/// `_independent`).
fn independent(value: Node, src: &[u8], generators: &HashSet<String>, names: &HashSet<String>) -> bool {
    let value = if value.kind() == "call" {
        match positional_args(value).first() { Some(a) => *a, None => return false }
    } else {
        value
    };
    if !["list_comprehension", "generator_expression"].contains(&value.kind()) {
        return own_source(value, src, generators, names);
    }
    let parts = named_children(value);
    let clauses: Vec<&Node> = parts.iter().filter(|c| c.kind() == "for_in_clause").collect();
    let [clause] = clauses.as_slice() else { return false };
    field(**clause, "right").is_some_and(|s| own_source(s, src, generators, names))
        && !parts.iter().filter(|c| c.kind() != "for_in_clause").any(|c| calls_something(*c, src))
}

/// A list that a generator cannot stand in for: it awaits, or it starts work.
fn eager_only(value: Node, src: &[u8]) -> bool {
    let mut found = false;
    for_each_node(value, |x| {
        found |= match x.kind() {
            "await" => true,
            "for_in_clause" => x.child(0).is_some_and(|c| c.kind() == "async"),
            "call" => callee(x).is_some_and(|f| {
                let name = match f.kind() {
                    "identifier" => txt(f, src),
                    "attribute" => attr_name(f, src),
                    _ => "",
                };
                STARTS_WORK.contains(&name)
            }),
            _ => false,
        };
    });
    found
}

/// Whether the load is in the block of the assignment, or in a block inside it.
fn read_in_same_block(node: Node, load: Node) -> bool {
    let block = outer(node).and_then(|statement| statement.parent());
    let mut up = Some(load);
    while let Some(n) = up {
        if n.parent().map(|p| p.id()) == block.map(|b| b.id()) { return true; }
        up = n.parent();
    }
    false
}

/// Whether something that the list is built from changes after the assignment and before the list has
/// been read (= rules/list_once.py `_source_changes`).
/// `nodes` are the nodes of the scope, in the order of the source.
fn source_changes(nodes: &[Node], node: Node, value: Node, load: Node, src: &[u8], independent: bool) -> bool {
    let (mut own, mut sources) = (HashSet::new(), HashSet::new());
    for_each_node(value, |x| {
        if x.kind() == "for_in_clause" {
            if let Some(target) = field(x, "left") {
                for_each_node(target, |t| {
                    if t.kind() == "identifier" { own.insert(txt(t, src).to_string()); }
                });
            }
        }
        if x.kind() == "identifier" && is_variable(x) && !is_binding(x) {
            sources.insert(txt(x, src).to_string());
        } else if x.kind() == "attribute" {
            sources.extend(dotted(x, src));
        }
    });
    sources.retain(|s| !own.contains(s));
    let mut stmt = load;
    while let Some(p) = stmt.parent() {
        // The cases of a `match` sit in a block of their own inside one statement.
        if matches!(p.kind(), "block" | "module") && !p.parent().is_some_and(|m| m.kind() == "match_statement") { break; }
        stmt = p;
    }
    let (first, last) = (node.end_byte(), stmt.end_byte());
    let after = &nodes[nodes.partition_point(|x| x.start_byte() < first)..];
    after.iter().copied().take_while(|x| x.start_byte() < last).any(|x| {
        // Other code runs, and it may change the source. An independent source is only reopened.
        if independent {
            if x.kind() == "call"
                && callee(x).and_then(|f| dotted(f, src)).is_some_and(|f| OPENERS.contains(&f.as_str())) {
                return true;
            }
        } else if matches!(x.kind(), "await" | "yield") || is_other_call(x, src) {
            return true;
        }
        let changed = match x.kind() {
            "call" => callee(x)
                .filter(|f| f.kind() == "attribute" && {
                    let method = attr_name(*f, src);
                    GROW_METHODS.contains(&method) || SHRINK_METHODS.contains(&method) || OTHER_CHANGING_METHODS.contains(&method)
                })
                .and_then(|f| field(f, "object")),
            "subscript" if written(x) => field(x, "value"),
            "identifier" if is_variable(x) && written(x) => Some(x),
            "attribute" if written(x) => Some(x),
            _ => None,
        };
        changed.and_then(|c| dotted(c, src)).is_some_and(|name| sources.contains(&name))
    })
}

pub(crate) fn single_use(n: Node, src: &[u8], funcs: &HashMap<String, Node>) -> Option<String> {
    if let Some(u) = direct_iteration(n, src) { return Some(u); }
    let args = outer(n).filter(|p| p.kind() == "argument_list")?;
    let call = args.parent().filter(|c| c.kind() == "call")?;
    let name = call_name(call, src)?;
    let func = *funcs.get(&name)?;
    let positional = positional_args(call);
    if positional.iter().any(|a| a.kind() == "list_splat") { return None; }
    let i = positional.iter().position(|a| a.id() == n.id())?;
    let param = positional_params(func, src).into_iter().nth(i)?;
    let (loads, binds) = occurrences(func, &param, src, false);
    if binds == 0 && loads.len() == 1 && direct_iteration(loads[0], src).is_some() && !read_again(loads[0], None) {
        return Some(format!("{name}(), which only iterates it"));
    }
    None
}

pub(crate) fn list_once(root: Node, src: &[u8]) -> Vec<Finding> {
    let mut funcs: HashMap<String, Node> = HashMap::new();
    for c in named_children(root) {
        let def = if c.kind() == "decorated_definition" { field(c, "definition") } else { Some(c) };
        if let Some(d) = def.filter(|d| d.kind() == "function_definition") {
            if let Some(nm) = field(d, "name") { funcs.entry(txt(nm, src).to_string()).or_insert(d); }
        }
    }
    let mut scopes = vec![root];
    fn defs<'t>(n: Node<'t>, out: &mut Vec<Node<'t>>) {
        if n.kind() == "function_definition" { out.push(n); }
        for c in named_children(n) { defs(c, out); }
    }
    defs(root, &mut scopes);
    let generators: HashSet<String> = funcs.iter()
        .filter(|(_, f)| scope_nodes(**f).iter().any(|x| x.kind() == "yield"))
        .map(|(name, _)| name.clone())
        .collect();
    let mut out = Vec::new();
    for scope in scopes {
        let nodes = scope_nodes(scope);
        let mut names = None;
        for &node in &nodes {
            if node.kind() != "assignment" || field(node, "type").is_some()
                || outer(node).is_some_and(|p| p.kind() == "assignment") { continue; }
            let (Some(left), Some(right)) = (field(node, "left"), field(node, "right")) else { continue };
            if left.kind() != "identifier" { continue; }
            let call = match right.kind() {
                "list_comprehension" => "a list comprehension",
                "call" if call_name(right, src).as_deref() == Some("list") => {
                    let a = positional_args(right);
                    let keywords = field(right, "arguments").is_some_and(|x| named_children(x).iter().any(|c| c.kind() == "keyword_argument"));
                    if a.len() != 1 || keywords || ["list_splat", "dictionary_splat"].contains(&a[0].kind()) { continue; }
                    "list(...)"
                }
                _ => continue,
            };
            let name = txt(left, src).to_string();
            let (loads, binds) = occurrences(scope, &name, src, false);
            if binds != 1 || loads.len() != 1 || loads[0].start_byte() <= node.start_byte() { continue; }
            // Used inside a nested function, which may run many times.
            if in_nested_scope(loads[0], scope) { continue; }
            if eager_only(right, src) || !read_in_same_block(node, loads[0]) { continue; }
            // `all` and `any` stop early, so a generator would not make every call.
            let early = outer(loads[0]).filter(|p| p.kind() == "argument_list").and_then(|p| p.parent())
                .and_then(|c| call_name(c, src)).is_some_and(|f| f == "all" || f == "any");
            if early && calls_something(right, src) { continue; }
            if read_again(loads[0], Some(node)) { continue; }
            let names = names.get_or_insert_with(|| own_names(&nodes, src, &generators));
            if source_changes(&nodes, node, right, loads[0], src, independent(right, src, &generators, names)) {
                continue;
            }
            if let Some(use_) = single_use(loads[0], src, &funcs) {
                out.push(Finding { start: right.start_position(), end: right.end_position(), key: "memory-swell.list-once".into(),
                    sev: I, local: vec![("name", name.clone()), ("call", call.into()), ("use", use_)], related: vec![],
                    scope: scope_label(right, src), subject: Some(name), text: None, once: None });
            }
        }
    }
    out
}
