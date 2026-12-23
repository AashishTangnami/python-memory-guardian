//! Project policy (`.memory-guardian.json`), the counterpart of src/python/rules/policy.py.
//!
//! A policy sets the level of rules, restricts suppression comments, adds project names to two rule
//! tables and declares rules of its own. An entry with a problem is dropped; the rest still applies.
use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use serde_json::{Map, Value};
use tower_lsp::lsp_types::{DiagnosticSeverity, Url};

use crate::messages::rule_codes;

pub(crate) const SUPPRESS: &str = "memory-guardian: ignore";
const LEVEL_PROBLEM: &str = "level must be one of off, hint, info, warning, error";
const NAME_PROBLEM: &str = "must be a dotted name such as `package.function`";
const NOTICE_HEAD: &str = "Python Memory Guardian policy ";

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Level {
    Off,
    Hint,
    Info,
    Warning,
    Error,
}

impl Level {
    fn parse(v: &Value) -> Option<Level> {
        Some(match v.as_str()? {
            "off" => Level::Off,
            "hint" => Level::Hint,
            "info" => Level::Info,
            "warning" => Level::Warning,
            "error" => Level::Error,
            _ => return None,
        })
    }

    /// The LSP severity; `None` for `off`, which removes the finding.
    pub(crate) fn severity(self) -> Option<DiagnosticSeverity> {
        match self {
            Level::Off => None,
            Level::Hint => Some(DiagnosticSeverity::HINT),
            Level::Info => Some(DiagnosticSeverity::INFORMATION),
            Level::Warning => Some(DiagnosticSeverity::WARNING),
            Level::Error => Some(DiagnosticSeverity::ERROR),
        }
    }
}

/// An accepted item of `disallowed_calls` or `required_arguments`; its code is `policy.<id>`.
pub(crate) struct Declared {
    pub(crate) id: String,
    pub(crate) call: String,
    pub(crate) arguments: Vec<String>,
    pub(crate) message: Option<String>,
    pub(crate) level: Option<Level>,
}

#[derive(Default)]
pub(crate) struct Policy {
    pub(crate) levels: HashMap<String, Level>,
    pub(crate) require_reason: bool,
    pub(crate) forbid: HashSet<String>,
    pub(crate) blocking_calls: HashSet<String>,
    pub(crate) unbounded_queues: HashSet<String>,
    pub(crate) disallowed: Vec<Declared>,
    pub(crate) required: Vec<Declared>,
}

/// The text before the first `.`; a code with no `.` is its own group.
pub(crate) fn group(code: &str) -> &str {
    code.split('.').next().unwrap_or(code)
}

impl Policy {
    /// The level `rules` gives a code: its own entry, else the entry of its group.
    pub(crate) fn level(&self, code: &str) -> Option<Level> {
        if self.levels.is_empty() {
            return None;
        }
        self.levels.get(code).or_else(|| self.levels.get(group(code))).copied()
    }

    /// `suppression.forbid` names the code or its group.
    pub(crate) fn forbids(&self, code: &str) -> bool {
        !self.forbid.is_empty() && (self.forbid.contains(code) || self.forbid.contains(group(code)))
    }
}

// ---------------------------------------------------------------- suppression comments
/// A `memory-guardian: ignore` comment: the selectors in brackets (`None` = no brackets, every code)
/// and whether a reason follows.
pub(crate) struct Suppression<'a> {
    selectors: Option<Vec<&'a str>>,
    pub(crate) reason: bool,
}

fn trim(s: &str) -> &str {
    s.trim_matches(|c| c == ' ' || c == '\t')
}

pub(crate) fn parse_suppression(line: &str) -> Option<Suppression<'_>> {
    let rest = &line[line.find(SUPPRESS)? + SUPPRESS.len()..];
    let (selectors, reason_text) = match rest.strip_prefix('[') {
        Some(after) => {
            let (inside, reason_text) = after.split_once(']').unwrap_or((after, ""));
            (Some(inside.split(',').map(trim).filter(|s| !s.is_empty()).collect()), reason_text)
        }
        None => (None, rest),
    };
    Some(Suppression { selectors, reason: !trim(reason_text).is_empty() })
}

impl Suppression<'_> {
    pub(crate) fn matches(&self, code: &str) -> bool {
        match &self.selectors {
            None => true,
            Some(selectors) => selectors.iter().any(|s| *s == code || *s == group(code)),
        }
    }
}

// ---------------------------------------------------------------- loading and validation
fn is_identifier(s: &str) -> bool {
    let mut chars = s.chars();
    chars.next().is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
        && chars.all(|c| c.is_ascii_alphanumeric() || c == '_')
}

fn is_dotted(s: &str) -> bool {
    s.split('.').all(is_identifier)
}

fn is_id(s: &str) -> bool {
    !s.is_empty() && !s.starts_with('-')
        && s.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-')
}

/// Keys of `map` that are not in `known`, by code point.
fn unknown_keys<'a>(map: &'a Map<String, Value>, known: &[&str]) -> Vec<&'a str> {
    let mut keys: Vec<&str> = map.keys().map(String::as_str).filter(|k| !known.contains(k)).collect();
    keys.sort_unstable();
    keys
}

/// The accepted items of `disallowed_calls` (`with_arguments` false) or `required_arguments`.
fn declared(top: &Map<String, Value>, list: &str, with_arguments: bool, ids: &mut HashSet<String>,
            problems: &mut Vec<String>) -> Vec<Declared> {
    let mut out = Vec::new();
    let Some(value) = top.get(list) else { return out };
    let Some(items) = value.as_array() else {
        problems.push(format!("`{list}` must be a list"));
        return out;
    };
    let known: &[&str] = if with_arguments { &["id", "call", "arguments", "message", "level"] }
        else { &["id", "call", "message", "level"] };
    for (i, item) in items.iter().enumerate() {
        let Some(item) = item.as_object() else {
            problems.push(format!("`{list}[{i}]` must be an object"));
            continue;
        };
        let before = problems.len();
        let id = item.get("id").and_then(Value::as_str).filter(|s| is_id(s));
        match id {
            None => problems.push(format!("`{list}[{i}].id` must be lowercase letters, digits and hyphens")),
            Some(id) if ids.contains(id) => problems.push(format!("`{list}[{i}].id`: `{id}` is already used")),
            Some(_) => {}
        }
        let call = item.get("call").and_then(Value::as_str).filter(|s| is_dotted(s));
        if call.is_none() {
            problems.push(format!("`{list}[{i}].call` {NAME_PROBLEM}"));
        }
        let mut arguments = Vec::new();
        if with_arguments {
            let names = item.get("arguments").and_then(Value::as_array).filter(|a| !a.is_empty())
                .and_then(|a| a.iter().map(|x| x.as_str().filter(|s| is_identifier(s))).collect::<Option<Vec<_>>>());
            match names {
                Some(names) => arguments = names.into_iter().map(str::to_string).collect(),
                None => problems.push(format!("`{list}[{i}].arguments` must be a non-empty list of argument names")),
            }
        }
        let message = item.get("message").map(|m| m.as_str().filter(|s| !s.is_empty()));
        if message == Some(None) {
            problems.push(format!("`{list}[{i}].message` must be a non-empty string"));
        }
        let level = item.get("level").map(Level::parse);
        if level == Some(None) {
            problems.push(format!("`{list}[{i}].level`: {LEVEL_PROBLEM}"));
        }
        for key in unknown_keys(item, known) {
            problems.push(format!("`{list}[{i}]`: unknown key `{key}`"));
        }
        if let (true, Some(id), Some(call)) = (problems.len() == before, id, call) {
            ids.insert(id.to_string());
            out.push(Declared { id: id.to_string(), call: call.to_string(), arguments,
                message: message.flatten().map(str::to_string), level: level.flatten() });
        }
    }
    out
}

/// The dotted names of `names.<key>`; an item that is not one is reported and left out.
fn names(map: &Map<String, Value>, key: &str, problems: &mut Vec<String>) -> HashSet<String> {
    let mut out = HashSet::new();
    let Some(value) = map.get(key) else { return out };
    let Some(items) = value.as_array() else {
        problems.push(format!("`names.{key}` must be a list of dotted names"));
        return out;
    };
    for (i, item) in items.iter().enumerate() {
        match item.as_str().filter(|s| is_dotted(s)) {
            Some(name) => { out.insert(name.to_string()); }
            None => problems.push(format!("`names.{key}[{i}]` {NAME_PROBLEM}")),
        }
    }
    out
}

/// The policy in `text` and the problems found in it, in a fixed order (= rules.policy.load).
pub(crate) fn load(text: &str) -> (Policy, Vec<String>) {
    let mut policy = Policy::default();
    let mut problems = Vec::new();
    let Ok(value) = serde_json::from_str::<Value>(text) else {
        return (policy, vec!["the file is not valid JSON".into()]);
    };
    let Some(top) = value.as_object() else {
        return (policy, vec!["the top level must be an object".into()]);
    };
    if let Some(version) = top.get("version") {
        if version.is_f64() || version.as_i64() != Some(1) {
            problems.push("`version` must be 1".into());
        }
    }

    let mut ids = HashSet::new();
    policy.disallowed = declared(top, "disallowed_calls", false, &mut ids, &mut problems);
    policy.required = declared(top, "required_arguments", true, &mut ids, &mut problems);

    if let Some(value) = top.get("names") {
        match value.as_object() {
            None => problems.push("`names` must be an object".into()),
            Some(map) => {
                policy.blocking_calls = names(map, "blocking_calls", &mut problems);
                policy.unbounded_queues = names(map, "unbounded_queues", &mut problems);
                for key in unknown_keys(map, &["blocking_calls", "unbounded_queues"]) {
                    problems.push(format!("`names`: unknown key `{key}`"));
                }
            }
        }
    }

    // Known selectors: every built-in code and group, `policy`, and `policy.<id>` of a declared rule.
    let mut selectors: HashSet<String> = HashSet::from(["policy".to_string()]);
    for code in rule_codes() {
        selectors.insert(code.to_string());
        selectors.insert(group(code).to_string());
    }
    selectors.extend(ids.iter().map(|id| format!("policy.{id}")));

    if let Some(value) = top.get("rules") {
        match value.as_object() {
            None => problems.push("`rules` must be an object".into()),
            Some(map) => {
                for selector in unknown_keys(map, &[]) {
                    if !selectors.contains(selector) {
                        problems.push(format!("`rules`: unknown rule or group `{selector}`"));
                    } else if let Some(level) = Level::parse(&map[selector]) {
                        policy.levels.insert(selector.to_string(), level);
                    } else {
                        problems.push(format!("`rules.{selector}`: {LEVEL_PROBLEM}"));
                    }
                }
            }
        }
    }

    if let Some(value) = top.get("suppression") {
        match value.as_object() {
            None => problems.push("`suppression` must be an object".into()),
            Some(map) => {
                match map.get("require_reason") {
                    None => {}
                    Some(Value::Bool(required)) => policy.require_reason = *required,
                    Some(_) => problems.push("`suppression.require_reason` must be true or false".into()),
                }
                match map.get("forbid") {
                    None => {}
                    Some(Value::Array(items)) => {
                        for (i, item) in items.iter().enumerate() {
                            match item.as_str() {
                                None => problems.push(format!("`suppression.forbid[{i}]` must be a rule code or group")),
                                Some(s) if selectors.contains(s) => { policy.forbid.insert(s.to_string()); }
                                Some(s) => problems.push(format!("`suppression.forbid`: unknown rule or group `{s}`")),
                            }
                        }
                    }
                    Some(_) => problems.push("`suppression.forbid` must be a list of rule codes or groups".into()),
                }
                for key in unknown_keys(map, &["require_reason", "forbid"]) {
                    problems.push(format!("`suppression`: unknown key `{key}`"));
                }
            }
        }
    }

    // `exclude`: files that pmg_check.py leaves out (= rules/policy.py). The server checks the patterns
    // and does not use them: the editor analyses the files you open.
    if let Some(value) = top.get("exclude") {
        match value.as_array() {
            None => problems.push("`exclude` must be a list of glob patterns".into()),
            Some(patterns) => {
                for (i, pattern) in patterns.iter().enumerate() {
                    if !matches!(pattern.as_str(), Some(p) if !p.is_empty()) {
                        problems.push(format!("`exclude[{i}]` must be a non-empty glob pattern"));
                    }
                }
            }
        }
    }

    // `$schema` is what editors add to name a JSON schema; it is accepted and not read.
    for key in unknown_keys(top, &["$schema", "version", "rules", "suppression", "names", "disallowed_calls",
                                   "required_arguments", "exclude"]) {
        problems.push(format!("unknown key `{key}`"));
    }
    (policy, problems)
}

// ---------------------------------------------------------------- the policies of a session
struct Entry {
    uri: String,
    path: String,
    policy: Arc<Policy>,
    problems: Vec<String>,
}

/// `initializationOptions.policies`: one policy per folder URI.
#[derive(Default)]
pub(crate) struct Policies {
    entries: Vec<Entry>,
    empty: Arc<Policy>,
}

impl Policies {
    /// Entries that are not objects with the string fields `uri`, `path` and `text` are skipped.
    pub(crate) fn from_options(options: Option<&Value>) -> Policies {
        let mut out = Policies::default();
        let Some(items) = options.and_then(|o| o.get("policies")).and_then(Value::as_array) else { return out };
        for item in items {
            let text_of = |key: &str| item.as_object().and_then(|m| m.get(key)).and_then(Value::as_str);
            let (Some(uri), Some(path), Some(text)) = (text_of("uri"), text_of("path"), text_of("text")) else {
                continue;
            };
            let uri = Url::parse(uri).map_or_else(|_| uri.to_string(), |u| u.as_str().to_string());
            let (policy, problems) = load(text);
            out.entries.push(Entry { uri: uri.trim_end_matches('/').to_string(), path: path.to_string(),
                policy: Arc::new(policy), problems });
        }
        out
    }

    /// The policy of the nearest folder that holds the document; the empty policy when none does.
    pub(crate) fn select(&self, document: &str) -> Arc<Policy> {
        let mut best: Option<&Entry> = None;
        for entry in &self.entries {
            let inside = document == entry.uri
                || document.strip_prefix(entry.uri.as_str()).is_some_and(|rest| rest.starts_with('/'));
            if inside && best.is_none_or(|b| entry.uri.len() > b.uri.len()) {
                best = Some(entry);
            }
        }
        best.map_or_else(|| self.empty.clone(), |entry| entry.policy.clone())
    }

    /// One message per policy file that has problems, in list order.
    pub(crate) fn notices(&self) -> Vec<String> {
        self.entries.iter().filter(|e| !e.problems.is_empty())
            .map(|e| format!("{NOTICE_HEAD}{}: {}", e.path, e.problems.join("; ")))
            .collect()
    }
}
