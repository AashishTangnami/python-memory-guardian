//! One analysis run, the counterpart of src/python/rules/analyze.py.
use std::borrow::Cow;
use std::collections::{HashMap, HashSet};

use tower_lsp::lsp_types::*;
use tree_sitter::{Node, Parser};

use crate::fstring::plain_format_specs;
use crate::index::*;
use crate::list_once::*;
use crate::messages::*;
use crate::module_growth::module_growth;
use crate::policy::{parse_suppression, Policy};
use crate::positions::*;
use crate::syntax::Cache;
use crate::tables::{DEFAULT_TRAITS, RULE_TRAITS};
use crate::visitor::*;

const SOURCE: &str = "Python Memory Guardian";

/// The deepest syntax tree that is analysed. The visitor and its helpers recurse once per level, and a
/// generated file can chain thousands of operators or calls in one expression; without a limit that
/// overflows the stack, which ends the process. The Python server stops near the same depth, at its
/// interpreter's recursion limit. main.rs gives every thread a stack that holds this depth many times.
pub(crate) const MAX_DEPTH: usize = 400;

/// Whether a node of the tree lies deeper than `limit` levels below `root`. No recursion.
fn deeper_than(root: Node, limit: usize) -> bool {
    let (mut cursor, mut depth) = (root.walk(), 0usize);
    loop {
        if cursor.goto_first_child() {
            depth += 1;
            if depth > limit {
                return true;
            }
            continue;
        }
        while !cursor.goto_next_sibling() {
            if !cursor.goto_parent() {
                return false;
            }
            depth -= 1;
        }
    }
}

/// `text` with each carriage return that is not part of a CR LF pair written as a line feed. CPython and
/// the LSP position rules end a line there; tree-sitter does not, and reads the two lines as one. The
/// replacement has the same length, so every column stays where it was.
fn line_ends(text: &str) -> Cow<'_, str> {
    if !text.contains('\r') {
        return Cow::Borrowed(text);
    }
    let mut out = String::with_capacity(text.len());
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        out.push(if c == '\r' && chars.peek() != Some(&'\n') { '\n' } else { c });
    }
    Cow::Owned(out)
}

/// Diagnostics for `text` under `policy`, or `None` if it does not parse or nests deeper than MAX_DEPTH.
pub(crate) fn analyze(text: &str, uri: &Url, facts: &Facts, policy: &Policy) -> Option<Vec<Diagnostic>> {
    let text = line_ends(text);
    let text: &str = &text;
    let mut parser = Parser::new();
    parser.set_language(&tree_sitter_python::LANGUAGE.into()).ok()?;
    let tree = parser.parse(plain_format_specs(text).as_ref(), None)?;
    let root = tree.root_node();
    if root.has_error() || deeper_than(root, MAX_DEPTH) {
        return None; // mid-typing, or too deep to walk: keep last good diagnostics
    }
    let src = text.as_bytes();
    let lines: Vec<&str> = text.lines().collect();
    let mut v = Visitor {
        src, idx: index(root, src), facts, policy, out: vec![], loop_depth: 0, async_stack: vec![false],
        reported_cycles: HashSet::new(), cache: Cache::default(), str_names: HashSet::new(), list_names: HashSet::new(),
        executors: HashSet::new(), class_parent: None,
    };
    v.visit(root);
    v.out.extend(list_once(root, src));
    v.out.extend(module_growth(root, src, &v.idx.imports));

    let mut seen = HashSet::new();
    let mut diags = Vec::new(); // (diagnostic, what it is reported once for)
    for fd in v.out {
        let range = lsp_range(&lines, fd.start, fd.end);
        let line = lines.get(range.start.line as usize).copied().unwrap_or("");
        // The project policy: the level of the rule, then whether a suppression comment is accepted.
        let level = policy.level(&fd.key);
        let Some(sev) = level.map_or(Some(fd.sev), |l| l.severity()) else { continue }; // off
        let level_source = if level.is_some() || fd.text.is_some() { "policy" } else { "default" };
        let mut rejected = "";
        if let Some(comment) = parse_suppression(line).filter(|c| c.matches(&fd.key)) {
            if policy.forbids(&fd.key) {
                rejected = policy_text("suppression-forbidden");
            } else if policy.require_reason && !comment.reason {
                rejected = policy_text("suppression-needs-reason");
            } else {
                continue;
            }
        }
        if !seen.insert((range.start.line, range.start.character, fd.key.clone())) {
            continue;
        }
        let key: &str = &fd.key;
        let related: Vec<DiagnosticRelatedInformation> = fd.related.into_iter()
            .map(|(s, e, m)| DiagnosticRelatedInformation {
                location: Location::new(uri.clone(), lsp_range(&lines, s, e)), message: m })
            .collect();
        let (strength, fix_safety) = RULE_TRAITS.iter().find(|row| row.0 == key)
            .map_or(DEFAULT_TRAITS, |row| (row.1, row.2));
        let once = fd.once.map(|group| (key.to_string(), group));
        diags.push((Diagnostic {
            range,
            severity: Some(sev),
            code: Some(NumberOrString::String(key.into())),
            source: Some(SOURCE.into()),
            message: prefix(&fd.scope, &fd.subject)
                + &fd.text.clone().unwrap_or_else(|| render(key, facts, &fd.local)) + rejected,
            related_information: if related.is_empty() { None } else { Some(related) },
            data: Some(serde_json::json!({
                "schema_version": 3, "analysis": "static", "category": key,
                "severity": sev, "level_source": level_source, "status": "potential", "confidence": "static",
                "fix_safety": fix_safety,
                "workload": null, "impact": null, "trace_artifact": null,
                "availability": {"workload": "unavailable", "impact": "unavailable",
                                 "trace_artifact": "unavailable"},
                "evidence": {"kind": "syntax", "strength": strength, "measured": false,
                    "source": {"uri": uri, "line": range.start.line + 1,
                               "column": range.start.character,
                               "end_line": range.end.line + 1,
                               "end_column": range.end.character},
                    "scope": fd.scope, "subject": fd.subject},
                "reproduction": {"source_uri": uri,
                    "steps": ["Analyze the same source document with the saved interpreter probe facts."]}
            })),
            ..Default::default()
        }, once));
    }
    // By position, and then the first of each group that is reported once. It carries where the others
    // are, so that the editor can show it at the one a profile measured as hot.
    diags.sort_by_key(|(d, _)| (d.range.start.line, d.range.start.character));
    let mut reported = HashMap::new(); // group -> index in `kept`
    let mut kept: Vec<Diagnostic> = Vec::new();
    for (diag, once) in diags {
        if let Some(group) = once {
            if let Some(&first) = reported.get(&group) {
                let first: &mut Diagnostic = &mut kept[first];
                if let Some(data) = first.data.as_mut() {
                    let sites = &mut data["other_sites"];
                    if sites.is_null() {
                        *sites = serde_json::json!([]);
                    }
                    if let Some(sites) = sites.as_array_mut() {
                        let Range { start, end } = diag.range;
                        sites.push(serde_json::json!({"line": start.line, "character": start.character,
                            "end_line": end.line, "end_character": end.character}));
                    }
                }
                continue;
            }
            reported.insert(group, kept.len());
        }
        kept.push(diag);
    }
    Some(kept)
}
