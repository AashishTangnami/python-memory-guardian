//! Tree helpers, the counterpart of src/python/rules/syntax.py.
use std::collections::{HashMap, HashSet};

use tree_sitter::Node;

use crate::tables::*;

// ---------------------------------------------------------------- tree helpers
pub(crate) fn txt<'a>(n: Node, src: &'a [u8]) -> &'a str {
    n.utf8_text(src).unwrap_or("")
}

// CPython's ast has no node for redundant parentheses: `(f)(x)` is `f(x)`, and `x = (g())` is `x = g()`.
// tree-sitter keeps each pair as a `parenthesized_expression`. So that both servers read the same tree,
// `field`, `call_args` and `outer` step over these nodes; use them and not `child_by_field_name` or
// `Node::parent` when the kind or the identity of the node matters.

/// The child in field `f`, without redundant parentheses around it.
pub(crate) fn field<'t>(n: Node<'t>, f: &str) -> Option<Node<'t>> {
    n.child_by_field_name(f).map(unwrap)
}

/// The callee of a call. A finding on the callee of `(f)(x)` sits on `f`.
pub(crate) fn callee(call: Node) -> Option<Node> {
    field(call, "function")
}

/// The nearest ancestor that is not a redundant pair of parentheses (= the ast parent).
pub(crate) fn outer(n: Node) -> Option<Node> {
    let mut p = n.parent()?;
    while p.kind() == "parenthesized_expression" {
        p = p.parent()?;
    }
    Some(p)
}

/// Strip redundant parentheses, as CPython's ast does.
pub(crate) fn unwrap(mut n: Node) -> Node {
    while n.kind() == "parenthesized_expression" {
        match named_children(n).into_iter().find(|c| c.kind() != "comment") {
            Some(c) => n = c,
            None => break,
        }
    }
    n
}

pub(crate) fn for_each_node<'t>(root: Node<'t>, mut f: impl FnMut(Node<'t>)) {
    let mut c = root.walk();
    'outer: loop {
        f(c.node());
        if c.goto_first_child() {
            continue;
        }
        loop {
            if c.goto_next_sibling() {
                continue 'outer;
            }
            if !c.goto_parent() {
                break 'outer;
            }
        }
    }
}

/// identifier used as a variable reference (not `obj.<attr>` or `kw=` names), = ast.Name.
pub(crate) fn is_name_ref(n: Node) -> bool {
    if n.kind() != "identifier" {
        return false;
    }
    match outer(n) {
        Some(p) if p.kind() == "attribute" => field(p, "attribute").map(|a| a.id()) != Some(n.id()),
        Some(p) if p.kind() == "keyword_argument" => field(p, "name").map(|a| a.id()) != Some(n.id()),
        _ => true,
    }
}

pub(crate) fn is_self(n: Option<Node>, src: &[u8]) -> bool {
    n.is_some_and(|n| n.kind() == "identifier" && txt(n, src) == "self")
}

pub(crate) fn named_children(n: Node) -> Vec<Node> {
    let mut c = n.walk();
    n.named_children(&mut c).filter(|x| x.kind() != "comment").collect()
}

/// Positional args (= ast Call.args) and keyword args of a call.
pub(crate) fn call_args(call: Node) -> (Vec<Node>, Vec<Node>) {
    match field(call, "arguments") {
        Some(a) if a.kind() == "generator_expression" => (vec![a], vec![]),
        Some(a) => named_children(a).into_iter().map(unwrap).partition(|x| x.kind() != "keyword_argument"),
        None => (vec![], vec![]),
    }
}

pub(crate) fn kwarg<'t>(kws: &[Node<'t>], name: &str, src: &[u8]) -> Option<Node<'t>> {
    kws.iter()
        .find(|k| field(**k, "name").is_some_and(|n| txt(n, src) == name))
        .and_then(|k| field(*k, "value"))
}

pub(crate) fn qualname(n: Node, src: &[u8], imports: &HashMap<String, String>) -> Option<String> {
    let mut parts = Vec::new();
    let mut cur = unwrap(n);
    while cur.kind() == "attribute" {
        parts.push(txt(field(cur, "attribute")?, src).to_string());
        cur = unwrap(field(cur, "object")?);
    }
    if cur.kind() != "identifier" {
        return None;
    }
    let base = txt(cur, src);
    let mut out = vec![imports.get(base).cloned().unwrap_or_else(|| base.to_string())];
    out.extend(parts.into_iter().rev());
    Some(out.join("."))
}

pub(crate) fn attr_name<'a>(f: Node, src: &'a [u8]) -> &'a str {
    if f.kind() == "attribute" { field(f, "attribute").map_or("", |a| txt(a, src)) } else { "" }
}

pub(crate) fn is_bytes_literal(n: Node, src: &[u8]) -> bool {
    n.child(0).is_some_and(|s| txt(s, src).to_ascii_lowercase().contains('b'))
}

pub(crate) fn is_strish(n: Node, src: &[u8]) -> bool {
    let n = unwrap(n);
    match n.kind() {
        "string" => !is_bytes_literal(n, src),
        "concatenated_string" => n.named_child(0).is_some_and(|s| !is_bytes_literal(s, src)),
        "call" => callee(n).is_some_and(|f| f.kind() == "identifier" && txt(f, src) == "str"),
        "binary_operator" => {
            field(n, "operator").is_some_and(|o| txt(o, src) == "+")
                && (field(n, "left").is_some_and(|l| is_strish(l, src))
                    || field(n, "right").is_some_and(|r| is_strish(r, src)))
        }
        _ => false,
    }
}

pub(crate) fn is_listish(n: Node, src: &[u8]) -> bool {
    let n = unwrap(n);
    matches!(n.kind(), "list" | "list_comprehension")
        || (n.kind() == "call"
            && callee(n).is_some_and(|f| f.kind() == "identifier" && txt(f, src) == "list"))
}

/// Inferred input dtypes are unknown. Require an explicit object dtype.
pub(crate) fn object_dtype(n: Node, src: &[u8], imports: &HashMap<String, String>) -> bool {
    let n = unwrap(n);
    match n.kind() {
        "identifier" | "attribute" => qualname(n, src, imports)
            .is_some_and(|q| q == "object" || q == "builtins.object"),
        "string" => !is_bytes_literal(n, src) && named_children(n).iter()
            .any(|c| c.kind() == "string_content" && txt(*c, src) == "object"),
        "dictionary" => named_children(n).into_iter().any(|pair|
            field(pair, "value").is_some_and(|v| object_dtype(v, src, imports))),
        _ => false,
    }
}

pub(crate) fn is_weakref_call(n: Node, src: &[u8]) -> bool {
    let n = unwrap(n);
    if n.kind() != "call" {
        return false;
    }
    let Some(f) = callee(n) else { return false };
    let name = match f.kind() {
        "attribute" => attr_name(f, src),
        "identifier" => txt(f, src),
        _ => "",
    };
    WEAKREF_CALLS.contains(&name)
}

pub(crate) fn is_async(fn_node: Node) -> bool {
    fn_node.child(0).is_some_and(|c| c.kind() == "async")
}

pub(crate) fn param_names(fn_node: Node, src: &[u8]) -> Vec<String> {
    let mut out = Vec::new();
    if let Some(ps) = field(fn_node, "parameters") {
        for p in named_children(ps) {
            let id = match p.kind() {
                "identifier" => Some(p),
                "default_parameter" | "typed_default_parameter" => field(p, "name"),
                "typed_parameter" | "list_splat_pattern" | "dictionary_splat_pattern" => p.named_child(0),
                _ => None,
            };
            // `*args: int` is a typed parameter around the splat.
            let id = id.and_then(|i| match i.kind() {
                "list_splat_pattern" | "dictionary_splat_pattern" => i.named_child(0),
                _ => Some(i),
            });
            if let Some(id) = id.filter(|i| i.kind() == "identifier") {
                out.push(txt(id, src).to_string());
            }
        }
    }
    out
}

pub(crate) fn decorators(def: Node) -> Vec<Node> {
    match def.parent() {
        Some(p) if p.kind() == "decorated_definition" => named_children(p)
            .into_iter()
            .filter(|d| d.kind() == "decorator")
            .filter_map(|d| d.named_child(0))
            .map(unwrap)
            .collect(),
        _ => vec![],
    }
}

/// Function defined directly in a class body (= rules/visitor.py `_pmg_method`).
pub(crate) fn is_method(def: Node) -> bool {
    let mut p = def.parent();
    if p.is_some_and(|x| x.kind() == "decorated_definition") {
        p = p.and_then(|x| x.parent());
    }
    p.filter(|x| x.kind() == "block")
        .and_then(|b| b.parent())
        .is_some_and(|c| c.kind() == "class_definition")
}

/// `self.buf` / `cur` / `pd.read_csv` as written (= rules.dotted); None otherwise.
pub(crate) fn dotted(n: Node, src: &[u8]) -> Option<String> {
    let n = unwrap(n);
    match n.kind() {
        "identifier" => Some(txt(n, src).to_string()),
        "attribute" => {
            let base = dotted(field(n, "object")?, src)?;
            Some(format!("{base}.{}", txt(field(n, "attribute")?, src)))
        }
        _ => None,
    }
}

pub(crate) fn file_open(n: Node, f: Node, q: &str, src: &[u8], imports: &HashMap<String, String>) -> bool {
    if ["open", "builtins.open", "io.open"].contains(&q) { return true; }
    if attr_name(f, src) != "open" { return false; }
    field(f, "object").map(unwrap).is_some_and(|o| {
        o.kind() == "call" && callee(o)
            .and_then(|of| qualname(of, src, imports)).as_deref() == Some("pathlib.Path")
    }) && n.kind() == "call"
}

pub(crate) fn unmanaged_open(n: Node, src: &[u8]) -> bool {
    let mut cur = n;
    let mut consumed = false; // past `.read()` or `[0]`: the value is no longer the handle
    while let Some(parent) = outer(cur) {
        match parent.kind() {
            "with_item" => return false,
            // A child process gets its own copy of a standard stream; this one stays open.
            "keyword_argument" => return field(parent, "name")
                .is_some_and(|k| ["stdin", "stdout", "stderr"].contains(&txt(k, src))),
            "argument_list" | "dictionary_splat" => return false, // callee may take ownership
            "return_statement" | "yield" => return false,
            "assignment" if field(parent, "right").map(|r| r.id()) == Some(cur.id()) => {
                let (targets, _) = assign_targets(parent);
                if !consumed && targets.iter().any(|t| matches!(t.kind(), "attribute" | "subscript")) {
                    return false; // stored: the object or container that holds it owns it
                }
                let names: Vec<String> = targets.iter()
                    .filter(|t| t.kind() == "identifier")
                    .map(|t| txt(*t, src).to_string()).collect();
                if !names.is_empty() {
                    let mut scope = parent;
                    while let Some(p) = outer(scope) {
                        scope = p;
                        if matches!(scope.kind(), "module" | "function_definition" | "lambda") { break; }
                    }
                    if consumed {
                        if scope_nodes(scope).into_iter().any(|x| {
                            x.kind() == "attribute" && attr_name(x, src) == "close" && field(x, "object")
                                .is_some_and(|o| names.iter().any(|name| name == txt(o, src)))
                        }) { return false; }
                    } else if handed_on(scope, names, src) {
                        return false;
                    }
                }
                return true;
            }
            "expression_statement" | "call" | "attribute" | "await" | "subscript" | "as_pattern"
            | "conditional_expression" | "boolean_operator" | "named_expression" => {
                consumed |= matches!(parent.kind(), "attribute" | "subscript");
                cur = parent;
            }
            _ => return true,
        }
    }
    true
}

pub(crate) fn scope_nodes(root: Node) -> Vec<Node> {
    fn walk<'t>(n: Node<'t>, out: &mut Vec<Node<'t>>) {
        out.push(n);
        if !["function_definition", "class_definition", "lambda"].contains(&n.kind()) {
            // As the Python server, which does not walk the decorators of a nested definition.
            for c in named_children(n).into_iter().filter(|c| c.kind() != "decorator") { walk(c, out); }
        }
    }
    let mut out = Vec::new();
    if let Some(body) = field(root, "body") {
        walk(body, &mut out);
    } else {
        for c in named_children(root) { walk(c, &mut out); }
    }
    out
}

pub(crate) fn same(a: Option<Node>, b: Node) -> bool {
    a.is_some_and(|a| a.id() == b.id())
}

/// An identifier that names a variable: not an attribute name (`obj.name`) or a keyword name (`f(name=1)`).
pub(crate) fn is_variable(n: Node) -> bool {
    match outer(n) {
        Some(p) if p.kind() == "attribute" => !same(field(p, "attribute"), n),
        Some(p) if p.kind() == "keyword_argument" => !same(field(p, "name"), n),
        _ => true,
    }
}

/// Whether a variable identifier binds the name here: assignment, for and comprehension targets, walrus,
/// with/except/match `as`, del, global/nonlocal, parameters, def/class names, and any name in an import.
pub(crate) fn is_binding(n: Node) -> bool {
    let mut cur = n;
    while let Some(p) = outer(cur) {
        match p.kind() {
            "pattern_list" | "tuple_pattern" | "list_pattern" | "list_splat_pattern" | "dictionary_splat_pattern"
            | "tuple" | "list" | "expression_list" | "as_pattern_target" | "dotted_name" => { cur = p; }
            "assignment" | "augmented_assignment" | "for_statement" | "for_in_clause" => return same(field(p, "left"), cur),
            "named_expression" => return same(field(p, "name"), cur),
            "as_pattern" | "except_clause" => return same(field(p, "alias"), cur),
            "default_parameter" | "typed_default_parameter" => return same(field(p, "name"), cur),
            "typed_parameter" => return !same(field(p, "type"), cur),
            "function_definition" | "class_definition" => return same(field(p, "name"), cur),
            "delete_statement" | "global_statement" | "nonlocal_statement" | "parameters" | "lambda_parameters"
            | "import_statement" | "import_from_statement" | "aliased_import" => return true,
            _ => return false,
        }
    }
    false
}

/// The name bound by `except ... as name`, if the clause has one.
pub(crate) fn caught_alias(clause: Node) -> Option<Node> {
    field(clause, "value").filter(|v| v.kind() == "as_pattern")
        .and_then(|v| field(v, "alias")).and_then(|a| a.named_child(0)).filter(|a| a.kind() == "identifier")
}

/// Loads of `name` in a scope's body, or in a block itself (nested scopes included, so closures count), and
/// how often it is bound (= rules/syntax.py `_occurrences`). With `skip_handlers`, a nested `except ... as`
/// block is not searched; only its own name is counted.
pub(crate) fn occurrences<'t>(scope: Node<'t>, name: &str, src: &[u8], skip_handlers: bool) -> (Vec<Node<'t>>, usize) {
    fn walk<'t>(n: Node<'t>, name: &str, src: &[u8], skip_handlers: bool, loads: &mut Vec<Node<'t>>, binds: &mut usize) {
        if n.kind() == "identifier" && txt(n, src) == name && is_variable(n) {
            if is_binding(n) { *binds += 1; } else { loads.push(n); }
        }
        if let Some(alias) = caught_alias(n).filter(|_| skip_handlers && n.kind() == "except_clause") {
            if txt(alias, src) == name { *binds += 1; }
            return;
        }
        for c in named_children(n) { walk(c, name, src, skip_handlers, loads, binds); }
    }
    let (mut loads, mut binds) = (Vec::new(), 0);
    let body = if matches!(scope.kind(), "module" | "block") { Some(scope) } else { field(scope, "body") };
    if let Some(b) = body { walk(b, name, src, skip_handlers, &mut loads, &mut binds); }
    (loads, binds)
}

/// Whether `n` sits in a function, lambda or class nested inside `root` (= rules/syntax.py `in_nested_scope`).
pub(crate) fn in_nested_scope(n: Node, root: Node) -> bool {
    let mut up = n.parent();
    while let Some(p) = up {
        if p.id() == root.id() { return false; }
        if ["function_definition", "lambda", "class_definition"].contains(&p.kind()) { return true; }
        up = p.parent();
    }
    false
}

/// An assignment target without redundant parentheses: `(x) = v` parses as a one-element `tuple_pattern`
/// with no comma, which CPython's ast reads as the plain target `x`.
pub(crate) fn unwrap_target(mut n: Node) -> Node {
    loop {
        n = unwrap(n);
        let inner = named_children(n);
        let comma = (0..n.child_count()).filter_map(|i| n.child(i)).any(|c| c.kind() == ",");
        if n.kind() != "tuple_pattern" || inner.len() != 1 || comma {
            return n;
        }
        n = inner[0];
    }
}

/// The plain (not annotated, not chained) assignment whose whole right side is `value`, = an
/// `ast.Assign` with one target.
pub(crate) fn sole_assignment(value: Node) -> Option<Node> {
    outer(value).filter(|p| p.kind() == "assignment" && same(field(*p, "right"), value)
        && field(*p, "type").is_none() && outer(*p).filter(|o| o.kind() == "assignment").is_none())
}

/// The targets of an assignment statement and the value that they all get: `a = b = v` is a chain of
/// assignment nodes here and one `Assign` in CPython's ast. `n` is any node of the chain.
pub(crate) fn assign_targets(mut n: Node) -> (Vec<Node>, Option<Node>) {
    while let Some(p) = outer(n).filter(|p| p.kind() == "assignment") { n = p; }
    let mut targets = Vec::new();
    let mut value = Some(n);
    while let Some(a) = value.filter(|v| v.kind() == "assignment") {
        targets.extend(field(a, "left").map(unwrap_target));
        value = field(a, "right");
    }
    (targets, value)
}

/// Whether `n` is the expression `name`: a variable or an attribute, not the `x` of `r.x`, a keyword
/// name or a lambda parameter.
fn is_named(n: Node, name: &str, src: &[u8]) -> bool {
    if n.kind() == "identifier" && (!is_variable(n) || outer(n).is_some_and(|p| p.kind() == "lambda_parameters")) {
        return false;
    }
    dotted(n, src).as_deref() == Some(name)
}

/// Whether the statement `stmt` always gives `name` a new value that does not come from its old one
/// (= rules/syntax.py `_rebinds`).
fn rebinds(stmt: Node, name: &str, src: &[u8]) -> bool {
    match stmt.kind() {
        "if_statement" => {
            let mut cursor = stmt.walk();
            let branches: Vec<Node> = stmt.children_by_field_name("alternative", &mut cursor).collect();
            branches.last().is_some_and(|b| b.kind() == "else_clause")
                && field(stmt, "consequence").is_some_and(|b| settles(b, name, src))
                && branches.iter().all(|b| {
                    field(*b, "body").or_else(|| field(*b, "consequence")).is_some_and(|b| settles(b, name, src))
                })
        }
        "with_statement" => field(stmt, "body")
            .is_some_and(|b| named_children(b).into_iter().any(|s| rebinds(s, name, src))),
        "expression_statement" => {
            let (targets, value) = new_names(stmt, src);
            let mut reads = false;
            if let Some(value) = value.filter(|_| targets.contains(name)) {
                for_each_node(value, |x| reads |= is_named(x, name, src));
                return !reads;
            }
            false
        }
        _ => false,
    }
}

/// The names and attributes that an assignment statement gives a value, also by unpacking, and that
/// value (= rules/syntax.py `_targets`).
fn new_names<'t>(stmt: Node<'t>, src: &[u8]) -> (HashSet<String>, Option<Node<'t>>) {
    let mut names = HashSet::new();
    let Some(assign) = stmt.named_child(0).map(unwrap).filter(|a| a.kind() == "assignment") else {
        return (names, None);
    };
    let (mut targets, value) = assign_targets(assign);
    if value.is_none() { return (names, None); }
    while let Some(t) = targets.pop() {
        match t.kind() {
            "pattern_list" | "tuple_pattern" | "list_pattern" | "tuple" | "list" | "list_splat_pattern" => {
                targets.extend(named_children(t).into_iter().map(unwrap_target));
            }
            _ => names.extend(dotted(t, src)),
        }
    }
    (names, value)
}

/// A branch after which `name` is new: it assigns it, or it does not reach the code below.
fn settles(block: Node, name: &str, src: &[u8]) -> bool {
    named_children(block).into_iter().any(|s| {
        matches!(s.kind(), "return_statement" | "raise_statement" | "continue_statement" | "break_statement")
            || rebinds(s, name, src)
    })
}

/// Whether the target of the augmented assignment `n` gets a new value on every pass of the innermost
/// loop (= rules/syntax.py `fresh_each_pass`).
pub(crate) fn fresh_each_pass(n: Node, src: &[u8]) -> bool {
    let Some(target) = field(n, "left").map(unwrap_target) else { return false };
    let name = dotted(target, src);
    let mut base = target;
    while let Some(inner) = match base.kind() {
        "attribute" => field(base, "object"),
        "subscript" => field(base, "value"),
        _ => None,
    } {
        base = inner;
    }
    let mut child = n;
    while let Some(p) = outer(child) {
        match p.kind() {
            "block" | "module" => {
                if name.as_deref().is_some_and(|name| {
                    named_children(p).into_iter()
                        .take_while(|s| s.start_byte() < child.start_byte())
                        .any(|s| rebinds(s, name, src))
                }) { return true; }
                if p.kind() == "module" { return false; }
            }
            "for_statement" if same(field(p, "body"), child) => {
                let mut found = false;
                if let Some(left) = field(p, "left").filter(|_| base.kind() == "identifier") {
                    for_each_node(left, |t| {
                        found |= t.kind() == "identifier" && is_variable(t) && txt(t, src) == txt(base, src);
                    });
                }
                return found;
            }
            "while_statement" if same(field(p, "body"), child) => return false,
            "function_definition" | "class_definition" => return false,
            _ => {}
        }
        child = p;
    }
    false
}

/// A call by a class name (`TextIOWrapper(f)`, `_Reader(f)`) or `closing(f)`: the result holds the handle.
fn is_wrapper(call: Node, src: &[u8]) -> bool {
    let Some(f) = callee(call) else { return false };
    let last = match f.kind() {
        "identifier" => txt(f, src),
        "attribute" => attr_name(f, src),
        _ => "",
    };
    last == "closing" || last == "cls" || last.trim_start_matches('_').chars().next().is_some_and(char::is_uppercase)
}

/// Whether a handle bound to one of `names` is closed in `scope`, or leaves the code that opened it:
/// returned, yielded, stored in an object or container, or entered by `with`. A wrapper that holds the
/// handle is followed in the same way (= rules/syntax.py `handed_on`).
pub(crate) fn handed_on(scope: Node, names: Vec<String>, src: &[u8]) -> bool {
    let nodes = scope_nodes(scope);
    let mut held: HashSet<String> = names.iter().cloned().collect();
    let mut pending = names;
    while let Some(name) = pending.pop() {
        for &n in &nodes {
            if n.kind() == "attribute" && attr_name(n, src) == "close"
                && field(n, "object").and_then(|o| dotted(o, src)).as_deref() == Some(name.as_str()) {
                return true; // `f.close()`, or `f.close` given to a cleanup hook
            }
            if n.kind() != "identifier" || txt(n, src) != name || !is_variable(n) || is_binding(n) { continue; }
            let mut value = n;
            let mut parent = outer(value);
            while let Some(p) = parent {
                match p.kind() {
                    "argument_list" => match p.parent().filter(|c| c.kind() == "call" && is_wrapper(*c, src)) {
                        Some(call) => value = call,
                        None => break,
                    },
                    "keyword_argument" | "tuple" | "list" | "set" | "dictionary" | "pair" | "expression_list"
                    | "conditional_expression" | "boolean_operator" => value = p,
                    _ => break,
                }
                parent = outer(value);
            }
            if stored_into(n, src).is_some() || stored_into(value, src).is_some() { return true; }
            let Some(p) = parent else { continue };
            match p.kind() {
                "return_statement" | "yield" | "with_item" => return true,
                "as_pattern" if outer(p).is_some_and(|o| o.kind() == "with_item") => return true,
                "assignment" if same(field(p, "right"), value) => {
                    let (targets, _) = assign_targets(p);
                    if targets.iter().any(|t| matches!(t.kind(), "attribute" | "subscript")) { return true; }
                    for t in targets.into_iter().filter(|t| t.kind() == "identifier") {
                        let new = txt(t, src).to_string();
                        if held.insert(new.clone()) { pending.push(new); }
                    }
                }
                _ => {}
            }
        }
    }
    false
}

/// Where the value `n` is kept (= rules/syntax.py `stored_into`): `obj.attr` for `obj.attr = n`, `obj` for
/// `obj[key] = n` and for `obj.append(n)` (STORE_METHODS). `n` may be one element of a tuple or list display.
pub(crate) fn stored_into<'t>(n: Node<'t>, src: &[u8]) -> Option<Node<'t>> {
    let mut value = n;
    if let Some(display) = outer(value).filter(|p| matches!(p.kind(), "tuple" | "list" | "expression_list")) {
        value = display;
    }
    if let Some(assign) = sole_assignment(value) {
        let target = unwrap_target(field(assign, "left")?);
        return match target.kind() {
            "attribute" => Some(target),
            "subscript" => field(target, "value"),
            _ => None,
        };
    }
    let call = outer(value).filter(|p| p.kind() == "argument_list")?.parent().filter(|c| c.kind() == "call")?;
    let f = callee(call)?;
    let (args, kws) = call_args(call);
    if STORE_METHODS.contains(&attr_name(f, src)) && kws.is_empty() && args.len() == 1 && args[0].id() == value.id() {
        return field(f, "object");
    }
    None
}

/// A str literal with exactly this text, = an `ast.Constant` equal to `text`. Adjacent literals are joined
/// as CPython joins them; bytes, f-strings and literals with escape sequences do not match.
pub(crate) fn is_str_literal(n: Node, src: &[u8], text: &str) -> bool {
    let n = unwrap(n);
    let pieces = match n.kind() {
        "string" => vec![n],
        "concatenated_string" => named_children(n),
        _ => return false,
    };
    let mut joined = String::new();
    for piece in pieces {
        let plain = piece.kind() == "string"
            && piece.child(0).is_some_and(|start| !txt(start, src).to_ascii_lowercase().contains(['b', 'f']));
        if !plain {
            return false;
        }
        for part in named_children(piece) {
            match part.kind() {
                "string_start" | "string_end" => {}
                "string_content" => joined.push_str(txt(part, src)),
                _ => return false,
            }
        }
    }
    joined == text
}

/// The integer literal zero in any spelling (`0`, `00`, `0_0`, `0x0`), = an `ast.Constant` int equal to 0.
pub(crate) fn is_zero_literal(n: Node, src: &[u8]) -> bool {
    let n = unwrap(n);
    let text = txt(n, src).to_ascii_lowercase();
    let digits = ["0x", "0o", "0b"].iter().find_map(|p| text.strip_prefix(p)).unwrap_or(&text);
    n.kind() == "integer" && !digits.is_empty() && digits.chars().all(|c| c == '0' || c == '_')
}

/// An int literal equal to `value` in any spelling (`1`, `0x1`, `1_0` for 10), = an `ast.Constant` int.
/// `True` is a separate node kind, as in `ast` it is a bool.
pub(crate) fn is_int_literal(n: Node, src: &[u8], value: i64) -> bool {
    let n = unwrap(n);
    if n.kind() != "integer" {
        return false;
    }
    let text = txt(n, src).to_ascii_lowercase().replace('_', "");
    let parsed = match text.get(..2) {
        Some("0x") => i64::from_str_radix(&text[2..], 16),
        Some("0o") => i64::from_str_radix(&text[2..], 8),
        Some("0b") => i64::from_str_radix(&text[2..], 2),
        _ => text.parse::<i64>(),
    };
    parsed.is_ok_and(|v| v == value)
}

/// A list, dict or set display, or `list()` / `dict()` / `set()` with no argument (= rules/visitor.py
/// `_mutable_literal`).
pub(crate) fn mutable_literal(n: Node, src: &[u8]) -> bool {
    let n = unwrap(n);
    match n.kind() {
        "list" | "dictionary" | "set" => true,
        "call" => {
            let (args, kws) = call_args(n);
            args.is_empty() && kws.is_empty()
                && callee(n).is_some_and(|f| f.kind() == "identifier" && ["list", "dict", "set"].contains(&txt(f, src)))
        }
        _ => false,
    }
}

/// The target of a plain, augmented or annotated assignment: `x[k] = v`, `x[k] += v`, `x[k]: T = v`.
pub(crate) fn stored(n: Node) -> bool {
    outer(n).is_some_and(|p| matches!(p.kind(), "assignment" | "augmented_assignment") && same(field(p, "left"), n))
}

/// Inside the name list of an import statement (bindings there come from `import_bindings`).
pub(crate) fn in_import(n: Node) -> bool {
    let mut cur = n;
    while let Some(p) = cur.parent() {
        match p.kind() {
            "dotted_name" | "aliased_import" => cur = p,
            "import_statement" | "import_from_statement" => return true,
            _ => return false,
        }
    }
    false
}

/// The names an import statement binds, as `ast.alias` gives them: `import a.b` binds `a`,
/// `import a.b as c` binds `c`, `from m import x` binds `x`.
pub(crate) fn import_bindings(n: Node, src: &[u8]) -> Vec<String> {
    let mut cursor = n.walk();
    n.children_by_field_name("name", &mut cursor)
        .filter_map(|name| match name.kind() {
            "aliased_import" => field(name, "alias").map(|a| txt(a, src).to_string()),
            "dotted_name" if n.kind() == "import_statement" => name.named_child(0).map(|a| txt(a, src).to_string()),
            "dotted_name" => Some(txt(name, src).to_string()),
            _ => None,
        })
        .collect()
}

/// A file, CSV reader, query result or the rows of a frame, or a name bound to one (= rules/syntax.py
/// `_is_stream`). A name such as `cursor` or `reader` counts too, because it often comes in as a parameter.
fn is_stream(e: Node, names: &HashSet<String>, src: &[u8], imports: &HashMap<String, String>) -> bool {
    let mut e = unwrap(e);
    if e.kind() == "await" {
        let Some(inner) = e.named_child(0) else { return false };
        e = unwrap(inner);
    }
    match e.kind() {
        "boolean_operator" => ["left", "right"].iter()
            .any(|side| field(e, side).is_some_and(|v| is_stream(v, names, src, imports))),
        "list_comprehension" | "generator_expression" => named_children(e).into_iter()
            .find(|c| c.kind() == "for_in_clause").and_then(|c| field(c, "right"))
            .is_some_and(|v| is_stream(v, names, src, imports)),
        "identifier" | "attribute" => {
            let last = if e.kind() == "identifier" { txt(e, src) } else { attr_name(e, src) };
            dotted(e, src).is_some_and(|d| names.contains(&d))
                || qualname(e, src, imports).as_deref() == Some("sys.stdin")
                || ["cursor", "cur", "reader"].contains(&last.rsplit('_').next().unwrap_or(""))
        }
        "call" => {
            let Some(f) = callee(e) else { return false };
            let called = qualname(f, src, imports);
            if called.as_deref().is_some_and(|c| STREAM_CALLS.contains(&c)) { return true; }
            if called.as_deref().is_some_and(|c| ITEM_WRAPPERS.contains(&c)) {
                return call_args(e).0.into_iter().any(|a| is_stream(a, names, src, imports));
            }
            if f.kind() != "attribute" { return false; }
            let method = attr_name(f, src);
            if method == "split" || method == "splitlines" {
                return field(f, "object").is_some_and(|v| {
                    v.kind() == "call"
                        && callee(v).is_some_and(|g| {
                            g.kind() == "attribute" && ["read", "read_text"].contains(&attr_name(g, src))
                        })
                });
            }
            if method == "to_dict" {
                return call_args(e).0.first().is_some_and(|a| is_str_literal(*a, src, "records"));
            }
            if called.as_deref() == Some("pandas.read_csv") {
                return call_args(e).1.iter()
                    .any(|k| field(*k, "name").is_some_and(|n| txt(n, src) == "chunksize"));
            }
            STREAM_METHODS.contains(&method)
        }
        _ => false,
    }
}

/// `cur.fetchone()` / `f.readline()`, awaited or not, on an object that the program holds.
fn reads_a_row(e: Node, src: &[u8]) -> bool {
    let mut e = unwrap(e);
    if e.kind() == "named_expression" {
        let Some(value) = field(e, "value") else { return false };
        e = value;
    }
    if e.kind() == "await" {
        let Some(inner) = e.named_child(0) else { return false };
        e = unwrap(inner);
    }
    e.kind() == "call" && callee(e).is_some_and(|f| {
        f.kind() == "attribute" && ROW_READS.contains(&attr_name(f, src))
            && field(f, "object").and_then(|o| dotted(o, src)).is_some()
    })
}

/// A `while` that reads one row or batch on each pass: in its condition, or assigned in its body.
fn row_loop(l: Node, src: &[u8]) -> bool {
    let mut found = false;
    if let Some(condition) = field(l, "condition") {
        for_each_node(condition, |x| found |= reads_a_row(x, src));
    }
    found || field(l, "body").is_some_and(|body| {
        named_children(body).into_iter()
            .filter(|s| s.kind() == "expression_statement")
            .filter_map(|s| s.named_child(0).map(unwrap))
            .any(|a| a.kind() == "assignment" && assign_targets(a).1.is_some_and(|v| reads_a_row(v, src)))
    })
}

/// What the rules ask about a whole scope or loop at each of their findings, worked out one time for
/// each: scanning it every time is slow in a long function (= `once` in rules/syntax.py). The keys are
/// node ids.
#[derive(Default)]
pub(crate) struct Cache<'t> {
    pub(crate) bound: HashMap<usize, HashSet<String>>,
    pub(crate) nested: HashMap<usize, (HashSet<String>, HashSet<String>)>,
    pub(crate) short_lists: HashMap<usize, HashSet<String>>,
    pub(crate) kept: HashMap<usize, HashSet<String>>,
    pub(crate) queries: crate::sql::Queries<'t>,
    restarted: HashMap<usize, HashSet<String>>,
    row_loops: HashMap<usize, bool>,
    streams: HashMap<usize, HashSet<String>>,
}

/// The lists that are new or emptied inside `loop`, so they do not grow with its items (= rules/syntax.py
/// `_restarted`).
fn restarted(l: Node, src: &[u8]) -> HashSet<String> {
    let mut found = HashSet::new();
    let Some(body) = field(l, "body") else { return found };
    // A name assigned in a nested function or class is another variable.
    for x in scope_nodes(l).into_iter().filter(|x| x.start_byte() >= body.start_byte() && x.end_byte() <= body.end_byte()) {
        match x.kind() {
            "expression_statement" => {
                let (mut names, value) = new_names(x, src);
                if let Some(value) = value.filter(|_| !names.is_empty()) {
                    for_each_node(value, |v| {
                        if let Some(read) = dotted(v, src).filter(|read| names.contains(read) && is_named(v, read, src)) {
                            names.remove(&read);
                        }
                    });
                }
                found.extend(names);
            }
            "call" => {
                let list = callee(x).filter(|f| f.kind() == "attribute" && attr_name(*f, src) == "clear")
                    .and_then(|f| field(f, "object")).and_then(|o| dotted(o, src));
                found.extend(list);
            }
            _ => {}
        }
    }
    found
}

/// Whether the list `target` is new or emptied inside `loop`.
fn starts_again(l: Node, target: Node, src: &[u8], cache: &mut Cache) -> bool {
    let mut base = target;
    while let Some(inner) = match base.kind() {
        "attribute" => field(base, "object"),
        "subscript" => field(base, "value"),
        _ => None,
    } {
        base = inner;
    }
    let mut found = false;
    if let Some(left) = field(l, "left").filter(|_| l.kind() == "for_statement" && base.kind() == "identifier") {
        for_each_node(left, |t| {
            found |= t.kind() == "identifier" && is_variable(t) && txt(t, src) == txt(base, src);
        });
    }
    found || dotted(target, src).is_some_and(|name| {
        cache.restarted.entry(l.id()).or_insert_with(|| restarted(l, src)).contains(&name)
    })
}

/// The names used in the functions and lambdas nested in the function `scope`, and in any scope nested
/// in it (= rules/syntax.py `nested_names`).
pub(crate) fn nested_names(scope: Node, src: &[u8]) -> (HashSet<String>, HashSet<String>) {
    fn walk(n: Node, function: bool, nested: bool, src: &[u8], out: &mut (HashSet<String>, HashSet<String>)) {
        if n.kind() == "identifier" && nested && is_variable(n) && is_name_node(n) {
            let name = txt(n, src).to_string();
            if function { out.0.insert(name.clone()); }
            out.1.insert(name);
        }
        let function = function || matches!(n.kind(), "function_definition" | "lambda");
        let nested = nested || function || n.kind() == "class_definition" || COMPREHENSIONS.contains(&n.kind());
        for c in named_children(n) { walk(c, function, nested, src, out); }
    }
    let mut out = (HashSet::new(), HashSet::new());
    if let Some(body) = field(scope, "body") { walk(body, false, false, src, &mut out); }
    out
}

/// Whether CPython's ast has a `Name` for this variable that loads or stores: not the name of a
/// definition, parameter, import, `global`, `except ... as` or `del`.
pub(crate) fn is_name_node(n: Node) -> bool {
    let Some(p) = outer(n) else { return true };
    match p.kind() {
        "function_definition" | "class_definition" => !same(field(p, "name"), n),
        "parameters" | "lambda_parameters" | "global_statement" | "nonlocal_statement" | "dotted_name"
        | "aliased_import" | "import_statement" | "import_from_statement" | "delete_statement" => false,
        "default_parameter" | "typed_default_parameter" => !same(field(p, "name"), n),
        "typed_parameter" => same(field(p, "type"), n),
        // `*args` of a definition, not the `*rest` of an unpacking.
        "list_splat_pattern" | "dictionary_splat_pattern" => !outer(p).is_some_and(|o| {
            matches!(o.kind(), "parameters" | "lambda_parameters" | "typed_parameter")
        }),
        "as_pattern_target" => !outer(p).and_then(outer).is_some_and(|c| c.kind() == "except_clause"),
        "expression_list" | "tuple" | "list" => {
            let mut cur = p;
            while let Some(o) = outer(cur).filter(|_| matches!(cur.kind(), "expression_list" | "tuple" | "list")) {
                cur = o;
            }
            cur.kind() != "delete_statement"
        }
        _ => true,
    }
}

/// The names that `scope` binds to a stream (= rules/syntax.py `_stream_names`).
fn stream_names(scope: Node, src: &[u8], imports: &HashMap<String, String>) -> HashSet<String> {
    let mut names = HashSet::new();
    for n in scope_nodes(scope) {
        let (target, bound) = match n.kind() {
            "assignment" if !outer(n).is_some_and(|p| p.kind() == "assignment") => {
                (field(n, "left"), field(n, "right"))
            }
            "as_pattern" if outer(n).is_some_and(|p| p.kind() == "with_item") => {
                (field(n, "alias").and_then(|a| a.named_child(0)), n.named_child(0))
            }
            _ => continue,
        };
        let (Some(target), Some(bound)) = (target.map(unwrap_target), bound) else { continue };
        if target.kind() == "identifier" && is_stream(bound, &names, src, imports) {
            names.insert(txt(target, src).to_string());
        }
    }
    names
}

/// Whether the list `target` of the `append` call `node` grows with a stream (= rules/syntax.py
/// `in_stream_loop`).
pub(crate) fn in_stream_loop(
    node: Node, target: Node, src: &[u8], imports: &HashMap<String, String>, cache: &mut Cache,
) -> bool {
    let mut loops = Vec::new();
    let mut child = node;
    let mut scope = node;
    while let Some(p) = outer(child) {
        scope = p;
        if p.kind() == "decorator" { return false; }
        if ["function_definition", "lambda"].contains(&p.kind()) { break; }
        if ["for_statement", "while_statement"].contains(&p.kind()) && same(field(p, "body"), child) {
            loops.push(p);
        }
        child = p;
    }
    loops.retain(|l| !starts_again(*l, target, src, cache));
    if loops.is_empty() { return false; }
    if loops.iter().any(|l| l.kind() == "while_statement"
        && *cache.row_loops.entry(l.id()).or_insert_with(|| row_loop(*l, src)))
    {
        return true;
    }
    let names = cache.streams.entry(scope.id()).or_insert_with(|| stream_names(scope, src, imports));
    loops.iter().any(|l| {
        l.kind() == "for_statement" && field(*l, "right").is_some_and(|r| is_stream(r, names, src, imports))
    })
}
