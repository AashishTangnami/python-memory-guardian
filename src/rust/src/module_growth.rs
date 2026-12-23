//! memory-swell.module-growth, the counterpart of src/python/rules/module_growth.py.
//!
//! A module-level name bound once to an empty list, dict, set, OrderedDict, deque or defaultdict, that a
//! function adds to while nothing in the file takes from it. The finding sits on the empty container, and
//! its related location is the first place (by position) where a function adds to it.
use std::collections::{HashMap, HashSet};

use tree_sitter::Node;

use crate::index::bound_names;
use crate::positions::*;
use crate::syntax::*;
use crate::tables::*;
use crate::visitor::*;

fn empty_container(v: Node, src: &[u8], imports: &HashMap<String, String>) -> bool {
    let v = unwrap(v);
    match v.kind() {
        "list" | "dictionary" => named_children(v).is_empty(),
        "call" => {
            let (args, kws) = call_args(v);
            if !kws.is_empty() || args.iter().any(|a| matches!(a.kind(), "list_splat" | "dictionary_splat")) {
                return false;
            }
            let name = callee(v).and_then(|f| qualname(f, src, imports)).unwrap_or_default();
            if name == "collections.defaultdict" {
                return args.len() <= 1; // the factory only; initial items would be a second argument
            }
            EMPTY_CONTAINER_CALLS.contains(&name.as_str()) && args.is_empty()
        }
        _ => false,
    }
}

/// `name = value` or `name: T = value` directly in the module body (= `ast.Assign` with one target, or an
/// `ast.AnnAssign` with a value).
fn module_binding<'t>(stmt: Node<'t>, src: &[u8]) -> Option<(String, Node<'t>)> {
    if stmt.kind() != "expression_statement" {
        return None;
    }
    let assign = named_children(stmt).into_iter().next().filter(|a| a.kind() == "assignment")?;
    let right = field(assign, "right")?;
    if right.kind() == "assignment" {
        return None; // a chained assignment has several targets
    }
    let left = unwrap_target(field(assign, "left")?);
    (left.kind() == "identifier").then(|| (txt(left, src).to_string(), right))
}

/// The name grown by `n`, a node of a function body: `name.append(...)` and the other GROW_METHODS, or
/// `name[key] = value`.
fn grown_name<'a>(n: Node, src: &'a [u8]) -> Option<&'a str> {
    match n.kind() {
        "call" => {
            let f = callee(n).filter(|f| f.kind() == "attribute")?;
            let o = field(f, "object").filter(|o| o.kind() == "identifier")?;
            GROW_METHODS.contains(&attr_name(f, src)).then(|| txt(o, src))
        }
        "subscript" if stored(n) => field(n, "value").filter(|v| v.kind() == "identifier").map(|v| txt(v, src)),
        _ => None,
    }
}

pub(crate) fn module_growth(root: Node, src: &[u8], imports: &HashMap<String, String>) -> Vec<Finding> {
    let mut seen: HashMap<String, usize> = HashMap::new();
    let mut containers: Vec<(String, Node)> = Vec::new();
    for stmt in named_children(root) {
        if let Some((name, value)) = module_binding(stmt, src) {
            *seen.entry(name.clone()).or_default() += 1;
            if !containers.iter().any(|(n, _)| *n == name) {
                containers.push((name, value));
            }
        }
    }
    let names: HashMap<String, Node> = containers.into_iter()
        .filter(|(name, value)| seen[name] == 1 && empty_container(*value, src, imports))
        .collect();
    if names.is_empty() {
        return vec![];
    }

    let mut shrunk: HashSet<String> = HashSet::new();
    let mut functions = Vec::new();
    for_each_node(root, |n| match n.kind() {
        "call" => {
            if let Some(f) = callee(n).filter(|f| f.kind() == "attribute") {
                if let Some(o) = field(f, "object").filter(|o| o.kind() == "identifier") {
                    if SHRINK_METHODS.contains(&attr_name(f, src)) {
                        shrunk.insert(txt(o, src).to_string());
                    }
                }
            }
        }
        "delete_statement" => {
            for target in named_children(n) {
                let parts = if target.kind() == "expression_list" { named_children(target) } else { vec![target] };
                for t in parts.into_iter().map(unwrap).filter(|t| t.kind() == "subscript") {
                    if let Some(v) = field(t, "value").filter(|v| v.kind() == "identifier") {
                        shrunk.insert(txt(v, src).to_string());
                    }
                }
            }
        }
        "function_definition" => functions.push(n),
        _ => {}
    });

    // name -> (first site, function name)
    let mut grown: HashMap<String, (Node, String)> = HashMap::new();
    for def in functions {
        let local = bound_names(def, src);
        let body = scope_nodes(def);
        let mut declared = HashSet::new();
        for n in &body {
            if n.kind() == "global_statement" {
                for c in named_children(*n).into_iter().filter(|c| c.kind() == "identifier") {
                    declared.insert(txt(c, src).to_string());
                }
            }
        }
        for n in &body { // a function that rebinds the global (`global X; X = []`) can empty it
            if n.kind() == "assignment" {
                if let Some(left) = field(*n, "left").map(unwrap_target).filter(|l| l.kind() == "identifier") {
                    if declared.contains(txt(left, src)) {
                        shrunk.insert(txt(left, src).to_string());
                    }
                }
            }
        }
        let func = field(def, "name").map(|x| txt(x, src).to_string()).unwrap_or_default();
        for &n in &body {
            let Some(name) = grown_name(n, src) else { continue };
            if !names.contains_key(name) || local.contains(name) {
                continue;
            }
            let earlier = grown.get(name).is_some_and(|(first, _)| {
                (first.start_position().row, first.start_position().column)
                    <= (n.start_position().row, n.start_position().column)
            });
            if !earlier {
                grown.insert(name.to_string(), (n, func.clone()));
            }
        }
    }

    grown.into_iter()
        .filter(|(name, _)| !shrunk.contains(name))
        .map(|(name, (site, func))| {
            let value = unwrap(names[&name]);
            Finding {
                start: value.start_position(), end: value.end_position(), key: "memory-swell.module-growth".into(),
                sev: I, local: vec![("name", name.clone())],
                related: vec![(site.start_position(), site.end_position(), format!("`{name}` grows here, in {func}()"))],
                scope: scope_label(value, src), subject: Some(name), text: None, once: None
            }
        })
        .collect()
}
