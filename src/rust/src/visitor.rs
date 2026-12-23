//! Pass 2: the visitor, the counterpart of src/python/rules/visitor.py.
use std::borrow::Cow;
use std::collections::HashSet;

use tower_lsp::lsp_types::DiagnosticSeverity;
use tree_sitter::{Node, Point};

use crate::index::*;
use crate::messages::*;
use crate::policy::{Declared, Level, Policy};
use crate::positions::*;
use crate::sql::bounded_fetch;
use crate::syntax::*;
use crate::tables::*;
use crate::threads::*;

pub(crate) const W: DiagnosticSeverity = DiagnosticSeverity::WARNING;
pub(crate) const I: DiagnosticSeverity = DiagnosticSeverity::INFORMATION;

/// `lru_cache(None)` / `lru_cache(maxsize=None)` (= rules/visitor.py `_maxsize_none`).
fn maxsize_none(args: &[Node], kws: &[Node], src: &[u8]) -> bool {
    args.first().is_some_and(|a| a.kind() == "none")
        || kwarg(kws, "maxsize", src).is_some_and(|v| v.kind() == "none")
}

/// `Queue()` / `Queue(0)` / `Queue(maxsize=0)` (= rules/visitor.py `_maxsize_zero`).
fn maxsize_zero(args: &[Node], kws: &[Node], src: &[u8]) -> bool {
    if args.iter().any(|a| matches!(a.kind(), "list_splat" | "dictionary_splat")) {
        return false;
    }
    match args.first().copied().or_else(|| kwarg(kws, "maxsize", src)) {
        Some(size) => is_zero_literal(size, src),
        None => true,
    }
}

/// `set_start_method("fork")` / `get_context(method="fork")` (= rules/visitor.py `_names_fork`).
fn names_fork(args: &[Node], kws: &[Node], src: &[u8]) -> bool {
    args.first().copied().or_else(|| kwarg(kws, "method", src)).is_some_and(|m| is_str_literal(m, src, "fork"))
}

// ---------------------------------------------------------------- pass 2: visitor
pub(crate) struct Finding {
    pub(crate) start: Point,
    pub(crate) end: Point,
    /// A built-in code, or `policy.<id>` for a rule the project policy declares.
    pub(crate) key: Cow<'static, str>,
    pub(crate) sev: DiagnosticSeverity,
    pub(crate) local: Vec<(&'static str, String)>,
    pub(crate) related: Vec<(Point, Point, String)>,
    pub(crate) scope: Option<String>,
    pub(crate) subject: Option<String>,
    /// The message of a declared rule; built-in codes render theirs from messages.json.
    pub(crate) text: Option<String>,
    /// Findings of one code with the same value are reported one time.
    pub(crate) once: Option<String>,
}

#[derive(Clone)]
pub(crate) struct ScopeState<'t> {
    pub(crate) idx: Index<'t>,
    pub(crate) strings: HashSet<String>,
    pub(crate) lists: HashSet<String>,
    pub(crate) executors: HashSet<String>,
    pub(crate) loop_depth: usize,
    pub(crate) class_parent: Option<Box<ScopeState<'t>>>,
}

pub(crate) struct Visitor<'t, 's> {
    pub(crate) src: &'s [u8],
    pub(crate) idx: Index<'t>,
    pub(crate) facts: &'s Facts,
    pub(crate) policy: &'s Policy,
    pub(crate) out: Vec<Finding>,
    pub(crate) loop_depth: usize,
    pub(crate) async_stack: Vec<bool>,
    pub(crate) reported_cycles: HashSet<String>,
    pub(crate) cache: Cache<'t>,
    pub(crate) str_names: HashSet<String>,
    pub(crate) list_names: HashSet<String>,
    pub(crate) executors: HashSet<String>,
    pub(crate) class_parent: Option<Box<ScopeState<'t>>>,
}

impl<'t, 's> Visitor<'t, 's> {
    fn state(&self) -> ScopeState<'t> {
        ScopeState { idx: self.idx.clone(), strings: self.str_names.clone(),
            lists: self.list_names.clone(), executors: self.executors.clone(),
            loop_depth: self.loop_depth, class_parent: self.class_parent.clone() }
    }

    fn restore(&mut self, s: ScopeState<'t>) {
        self.idx = s.idx;
        self.str_names = s.strings;
        self.list_names = s.lists;
        self.executors = s.executors;
        self.loop_depth = s.loop_depth;
        self.class_parent = s.class_parent;
    }

    fn enter_scope(&mut self, n: Node<'t>, base: ScopeState<'t>) {
        self.restore(base);
        let bound = bound_names(n, self.src);
        self.idx = scoped_index(n, self.src, &self.idx);
        for name in &bound {
            self.str_names.remove(name);
            self.list_names.remove(name);
            self.executors.remove(name);
        }
        self.loop_depth = 0;
        self.class_parent = None;
    }

    fn add(&mut self, n: Node, key: &'static str, sev: DiagnosticSeverity, local: Vec<(&'static str, String)>) {
        self.add_s(n, key, sev, local, None);
    }

    fn add_s(&mut self, n: Node, key: &'static str, sev: DiagnosticSeverity,
             local: Vec<(&'static str, String)>, subject: Option<String>) {
        let scope = scope_label(n, self.src);
        self.out.push(Finding { start: n.start_position(), end: n.end_position(), key: key.into(), sev, local,
            related: vec![], scope, subject, text: None, once: None });
    }

    /// A finding of a rule that the project policy declares, on the callee expression `f`. `default` is
    /// the `_policy` text used when the rule has no message; `arguments` fills its `{arguments}`.
    fn add_declared(&mut self, f: Node, rule: &Declared, default: &str, arguments: &str) {
        let key = format!("policy.{}", rule.id);
        let level = self.policy.level(&key).or(rule.level).unwrap_or(Level::Warning);
        let Some(sev) = level.severity() else { return }; // off
        let body = rule.message.clone().unwrap_or_else(|| {
            policy_text(default).replace("{call}", &rule.call).replace("{arguments}", arguments)
        });
        self.out.push(Finding { start: f.start_position(), end: f.end_position(), key: key.into(), sev,
            local: vec![], related: vec![], scope: scope_label(f, self.src), subject: None,
            text: Some(policy_text("head").replace("{id}", &rule.id) + &body), once: None });
    }

    /// Rules declared by the project policy (= rules/visitor.py `_check_declared`): calls that are not
    /// allowed, then calls that must pass named arguments. Only keyword arguments count, and a call with
    /// a `**mapping` argument may pass any of them.
    fn check_declared(&mut self, f: Node, q: &str, args: &[Node], kws: &[Node]) {
        let policy = self.policy;
        for rule in policy.disallowed.iter().filter(|r| r.call == q) {
            self.add_declared(f, rule, "disallowed-call", "");
        }
        for rule in policy.required.iter().filter(|r| r.call == q) {
            if args.iter().any(|a| a.kind() == "dictionary_splat") {
                continue;
            }
            let missing: Vec<String> = rule.arguments.iter()
                .filter(|name| !kws.iter().any(|k| field(*k, "name").is_some_and(|n| txt(n, self.src) == name.as_str())))
                .map(|name| format!("`{name}=`"))
                .collect();
            if !missing.is_empty() {
                self.add_declared(f, rule, "required-arguments", &missing.join(", "));
            }
        }
    }

    fn q(&self, n: Node) -> String {
        qualname(n, self.src, &self.idx.imports).unwrap_or_default()
    }

    fn children(&mut self, n: Node<'t>) {
        for c in named_children(n) {
            self.visit(c);
        }
    }

    pub(crate) fn visit(&mut self, n: Node<'t>) {
        let src = self.src;
        match n.kind() {
            "function_definition" => {
                self.check_cache_decorators(n);
                self.check_mutable_defaults(n);
                if let Some(params) = field(n, "parameters") { self.visit(params); }
                let saved = self.state();
                let base = self.class_parent.as_deref().cloned().unwrap_or_else(|| saved.clone());
                self.enter_scope(n, base);
                self.async_stack.push(is_async(n));
                if let Some(body) = field(n, "body") { self.visit(body); }
                self.async_stack.pop();
                self.restore(saved);
            }
            "lambda" => {
                if let Some(params) = field(n, "parameters") { self.visit(params); }
                let saved = self.state();
                let base = self.class_parent.as_deref().cloned().unwrap_or_else(|| saved.clone());
                self.enter_scope(n, base);
                self.async_stack.push(false);
                if let Some(body) = field(n, "body") { self.visit(body); }
                self.async_stack.pop();
                self.restore(saved);
            }
            "class_definition" => {
                let finalizer = field(n, "body").is_some_and(|body| named_children(body).into_iter().any(|stmt| {
                    let def = if stmt.kind() == "decorated_definition" {
                        named_children(stmt).into_iter().find(|c| c.kind() == "function_definition")
                    } else { Some(stmt) };
                    def.is_some_and(|d| d.kind() == "function_definition"
                        && field(d, "name").is_some_and(|name| txt(name, src) == "__del__"))
                }));
                if finalizer && cycle_edge(n, src).is_some() {
                    let name = field(n, "name").map(|x| txt(x, src).to_string());
                    self.add_s(n, "gc-cycle-risk", I, vec![], name);
                    if let (Some(name), Some(last)) = (field(n, "name"), self.out.last_mut()) {
                        let name = txt(name, src);
                        last.scope = Some(last.scope.as_ref()
                            .map(|parent| format!("{parent}.{name}"))
                            .unwrap_or_else(|| name.to_string()));
                    }
                }
                if let Some(bases) = field(n, "superclasses") { self.visit(bases); }
                let saved = self.state();
                self.enter_scope(n, saved.clone());
                self.loop_depth = saved.loop_depth; // Class bodies execute immediately.
                self.class_parent = Some(saved.class_parent.clone().unwrap_or_else(|| Box::new(saved.clone())));
                if let Some(body) = field(n, "body") { self.visit(body); }
                self.restore(saved);
            }
            "for_statement" => {
                if let Some(it) = field(n, "right") {
                    let it = unwrap(it);
                    let loop_var = field(n, "left").and_then(|l| dotted(l, src));
                    let list_call = it.kind() == "call"
                        && callee(it).is_some_and(|f| f.kind() == "identifier" && txt(f, src) == "list")
                        && !call_args(it).0.is_empty();
                    if list_call && !self.needs_copy(n, call_args(it).0[0]) {
                        self.add_s(it, "memory-swell.list-copy", W, vec![("call", "list(...)".into())], loop_var);
                    } else if it.kind() == "list_comprehension" {
                        self.add_s(it, "memory-swell.list-copy", W, vec![("call", "a list comprehension".into())], loop_var);
                    }
                }
                for f in ["left", "right"] {
                    if let Some(c) = field(n, f) {
                        self.visit(c);
                    }
                }
                if let Some(left) = field(n, "left") { self.forget_lists(left); }
                self.loop_body(n);
            }
            "while_statement" => {
                if let Some(c) = field(n, "condition") {
                    self.visit(c);
                }
                self.loop_body(n);
            }
            k if COMPREHENSIONS.contains(&k) => {
                self.loop_depth += 1;
                let outside = self.list_names.clone();
                for clause in named_children(n).into_iter().filter(|c| c.kind() == "for_in_clause") {
                    if let Some(left) = field(clause, "left") { self.forget_lists(left); }
                }
                self.children(n);
                self.list_names = outside;
                self.loop_depth -= 1;
            }
            "assignment" if field(n, "type").is_some() => {
                // An annotated assignment (= ast.AnnAssign, which rules/visitor.py visits generically):
                // target, annotation, then value. The annotation is an expression that runs, so a call in
                // it is checked like any other; `x: T` with no value has no `right`.
                for f in ["left", "type", "right"] {
                    if let Some(c) = field(n, f) { self.visit(c); }
                }
                if let Some(left) = field(n, "left").filter(|_| field(n, "right").is_some_and(|r| !is_listish(r, src))) {
                    self.forget_lists(left);
                }
            }
            "assignment" => {
                // `a = b = value` nests to the right in this tree; ast has one Assign with the targets
                // `a` and `b`. The value runs once, then each target takes it, from the left.
                let (mut targets, mut value) = (Vec::new(), Some(n));
                while let Some(a) = value.filter(|v| v.kind() == "assignment") {
                    targets.extend(field(a, "left"));
                    value = field(a, "right");
                }
                if let Some(r) = value { self.visit(r); }
                for l in targets {
                    if let Some(r) = value.filter(|_| l.kind() == "identifier") {
                        let name = txt(l, src).to_string();
                        if is_strish(r, src) { self.str_names.insert(name.clone()); } else { self.str_names.remove(&name); }
                        if is_listish(r, src) { self.list_names.insert(name.clone()); } else { self.list_names.remove(&name); }
                        let r = unwrap(r);
                        if r.kind() == "call"
                            && callee(r).is_some_and(|f| EXECUTOR_CTORS.contains(&self.q(f).as_str()))
                        {
                            self.executors.insert(name.clone());
                        } else {
                            self.executors.remove(&name);
                        }
                        self.idx.imports.insert(name.clone(), "<local>".into());
                        self.idx.functions.remove(&name);
                        self.idx.classes.remove(&name);
                    } else {
                        self.forget_lists(l);
                    }
                    self.visit(l);
                }
            }
            "named_expression" => {
                self.children(n);
                if let Some(name) = field(n, "name").filter(|_| field(n, "value").is_some_and(|v| !is_listish(v, src))) {
                    self.list_names.remove(txt(name, src));
                }
            }
            "with_item" => {
                if let Some(v) = field(n, "value").filter(|v| v.kind() == "as_pattern") {
                    let call = v.named_child(0).map(unwrap).filter(|c| c.kind() == "call");
                    let alias = field(v, "alias").and_then(|a| a.named_child(0)).filter(|a| a.kind() == "identifier");
                    if let (Some(call), Some(alias)) = (call, alias) {
                        if callee(call).is_some_and(|f| EXECUTOR_CTORS.contains(&self.q(f).as_str())) {
                            self.executors.insert(txt(alias, src).to_string());
                        }
                    }
                }
                self.children(n);
                if let Some(value) = field(n, "value").filter(|v| v.kind() == "as_pattern") {
                    if let Some(alias) = field(value, "alias") { self.forget_lists(alias); }
                }
            }
            "except_clause" => {
                self.check_stored_exception(n);
                self.children(n);
            }
            "augmented_assignment" => {
                let plus = field(n, "operator").is_some_and(|o| txt(o, src) == "+=");
                if self.loop_depth > 0 && plus {
                    let l = field(n, "left");
                    let named_str = l.is_some_and(|l| l.kind() == "identifier" && self.str_names.contains(txt(l, src)));
                    if (named_str || field(n, "right").is_some_and(|r| is_strish(r, src))) && !fresh_each_pass(n, src) {
                        let subj = l.and_then(|l| dotted(l, src));
                        let group = accumulation(n, src);
                        let (level, local) = if appends_in_place(n, src, &mut self.cache) {
                            (I, vec![("variant", "local".to_string())])
                        } else {
                            (W, vec![])
                        };
                        self.add_s(n, "text-inflation.concat", level, local, subj);
                        if let Some(finding) = self.out.last_mut() { finding.once = group; }
                    }
                }
                self.children(n);
            }
            "comparison_operator" => {
                if self.loop_depth > 0 {
                    let kids: Vec<Node> = (0..n.child_count()).filter_map(|i| n.child(i)).collect();
                    for (i, k) in kids.iter().enumerate() {
                        if k.kind() == "in" || k.kind() == "not in" {
                            if let Some(r) = kids[i + 1..].iter().find(|x| x.is_named() && x.kind() != "comment") {
                                let r = unwrap(*r);
                                if r.kind() == "identifier" && self.list_names.contains(txt(r, src))
                                    && !self.short_constant_list(n, txt(r, src))
                                {
                                    let name = txt(r, src).to_string();
                                    self.add_s(n, "single-thread-stall.list-membership", W,
                                               vec![("name", name.clone())], Some(name));
                                }
                            }
                        }
                    }
                }
                self.children(n);
            }
            "import_statement" | "import_from_statement" => {}
            "call" => {
                self.visit_call(n);
                self.children(n);
            }
            _ => self.children(n),
        }
    }

    /// (= rules/visitor.py `_short_constant_list`)
    fn short_constant_list(&mut self, used: Node<'t>, name: &str) -> bool {
        let src = self.src;
        let mut scope = used;
        while let Some(up) = outer(scope) {
            scope = up;
            if scope.kind() == "function_definition"
                && self.cache.bound.entry(scope.id()).or_insert_with(|| bound_names(scope, src)).contains(name)
            {
                break;
            }
        }
        // One walk for each scope, whatever is asked of it.
        self.cache.short_lists.entry(scope.id()).or_insert_with(|| short_lists(scope, src)).contains(name)
    }

    /// A loop, `with` or unpacking that binds a name again: it need not be a list any more.
    fn forget_lists(&mut self, target: Node) {
        let src = self.src;
        for_each_node(target, |n| {
            if n.kind() == "identifier" && is_binding(n) {
                self.list_names.remove(txt(n, src));
            }
        });
    }

    fn loop_body(&mut self, n: Node<'t>) {
        self.loop_depth += 1;
        if let Some(b) = field(n, "body") {
            self.visit(b);
        }
        self.loop_depth -= 1;
        if let Some(a) = field(n, "alternative") {
            self.visit(a);
        }
    }

    /// `self.err = e` / `d[k] = e` / `errors.append(e)` inside `except ... as e` (= rules/visitor.py
    /// `_check_stored_exception`). A nested `except ... as` block is left to its own check, so every node
    /// is searched once.
    fn check_stored_exception(&mut self, clause: Node<'t>) {
        let src = self.src;
        let body = named_children(clause).into_iter().find(|c| c.kind() == "block");
        let (Some(alias), Some(body)) = (caught_alias(clause), body) else { return };
        let name = txt(alias, src).to_string();
        let (loads, binds) = occurrences(body, &name, src, true);
        if binds > 0 {
            return; // rebound inside the handler: the name may no longer be the exception
        }
        for load in loads {
            if let Some(place) = stored_into(load, src).filter(|_| !in_nested_scope(load, body)) {
                self.add_s(load, "frame-retention.stored-exception", I, vec![("name", name.clone())],
                           dotted(place, src));
            }
        }
    }

    /// `df = pandas.concat([df, part])` / `arr = numpy.append(arr, x)` (= rules/visitor.py `_check_concat_loop`).
    fn check_concat_loop(&mut self, n: Node<'t>, q: &str, args: &[Node<'t>]) {
        let src = self.src;
        let (Some(assign), Some(first)) = (sole_assignment(n), args.first().map(|a| unwrap(*a))) else { return };
        let Some(name) = field(assign, "left").and_then(|l| dotted(unwrap_target(l), src)) else { return };
        let inputs = if CONCAT_FIRST_ARG_CALLS.contains(&q) {
            vec![first]
        } else if matches!(first.kind(), "list" | "tuple") {
            named_children(first)
        } else {
            vec![]
        };
        if inputs.into_iter().any(|x| dotted(x, src).as_deref() == Some(name.as_str())) {
            self.add_s(n, "memory-swell.concat-loop", W, vec![("call", format!("{q}()")), ("name", name.clone())],
                       Some(name));
        }
    }

    fn check_cache_decorators(&mut self, def: Node<'t>) {
        let src = self.src;
        for d in decorators(def) {
            if d.kind() != "call" && self.q(d) == SPARK_UDF {
                self.add(d, "cpu-bound.spark-python-udf", W, vec![]); // bare @udf; @udf(...) is a call
            }
            let unbounded = self.q(d) == "functools.cache"
                || (d.kind() == "call"
                    && callee(d).is_some_and(|f| self.q(f) == "functools.lru_cache")
                    && {
                        let (args, kws) = call_args(d);
                        maxsize_none(&args, &kws, src)
                    });
            if !unbounded {
                continue;
            }
            let first_self = param_names(def, src).first().is_some_and(|p| p == "self");
            let fname = field(def, "name").map(|x| txt(x, src).to_string());
            if is_method(def) && first_self {
                self.add_s(d, "memory-swell.method-cache", W, vec![], fname);
            } else {
                self.add_s(d, "memory-swell.unbounded-cache", I, vec![], fname);
            }
        }
    }

    /// `functools.cache(g)` / `lru_cache(maxsize=None)(g)` (= rules/visitor.py `_check_cache_call`).
    fn check_cache_call(&mut self, n: Node<'t>, q: &str, args: &[Node<'t>], kws: &[Node<'t>]) {
        let src = self.src;
        let parent = outer(n);
        if parent.is_some_and(|p| p.kind() == "decorator") {
            return; // reported by check_cache_decorators
        }
        let subject = if q == "functools.cache" {
            if args.len() != 1 {
                return;
            }
            dotted(args[0], src)
        } else if q == "functools.lru_cache" && maxsize_none(args, kws, src) {
            match parent {
                Some(p) if p.kind() == "call" && callee(p) == Some(n) => {
                    call_args(p).0.first().and_then(|a| dotted(*a, src))
                }
                Some(p) if p.kind() == "assignment" && field(p, "right") == Some(n) => {
                    field(p, "left").and_then(|l| dotted(l, src))
                }
                _ => None,
            }
        } else {
            return;
        };
        self.add_s(n, "memory-swell.unbounded-cache", I, vec![], subject);
    }

    /// Whether `for ... in list(source)` needs its copy (= rules/visitor.py `_needs_copy`).
    fn needs_copy(&mut self, lp: Node, source: Node) -> bool {
        let src = self.src;
        let (mut source, mut indirect, mut subscripted) = (unwrap(source), false, false);
        loop {
            let call = (source.kind() == "call").then(|| callee(source)).flatten().map(unwrap);
            let next = match (source.kind(), call) {
                ("subscript", _) => {
                    subscripted = true;
                    field(source, "value")
                }
                (_, Some(f)) if f.kind() == "attribute" => {
                    indirect |= !VIEW_METHODS.contains(&attr_name(f, src));
                    field(f, "object")
                }
                (_, Some(f)) if f.kind() == "identifier" => {
                    let (name, args) = (txt(f, src), call_args(source).0);
                    if NAMESPACE_CALLS.contains(&name) {
                        return true;
                    }
                    if ITERATOR_WRAPPERS.contains(&name) {
                        args.first().copied()
                    } else if name == "filter" && args.len() == 2 {
                        args.get(1).copied()
                    } else {
                        None
                    }
                }
                _ => None,
            };
            let Some(next) = next else { break };
            source = unwrap(next);
        }
        // Not a collection that exists already, such as `list(read_rows())`.
        let Some(name) = dotted(source, src) else { return false };
        if indirect && self.idx.imports.get(&name).is_some_and(|q| q != "<local>") {
            return false;
        }
        let is_it = |n: Node| dotted(n, src).as_ref() == Some(&name);
        // For `list(graph[n])`, a change of `graph[n]` counts too.
        let changed = |mut target: Node| {
            while subscripted && unwrap(target).kind() == "subscript" {
                let Some(value) = field(unwrap(target), "value") else { break };
                target = value;
            }
            is_it(target)
        };
        let (mut needed, mut calls) = (false, false);
        let Some(body) = field(lp, "body") else { return false };
        for_each_node(body, |n| match n.kind() {
            "await" | "yield" => needed |= !indirect,
            "for_statement" | "with_statement" if n.child(0).is_some_and(|c| c.kind() == "async") => {
                needed |= !indirect;
            }
            "call" => {
                let f = callee(n).map(unwrap);
                if let Some(f) = f.filter(|f| f.kind() == "attribute") {
                    let method = attr_name(f, src);
                    needed |= field(f, "object").is_some_and(changed)
                        && (SNAPSHOT_MUTATORS.contains(&method)
                            || MUTATOR_PREFIXES.iter().any(|p| method.starts_with(p)));
                }
                let pure = f.is_some_and(|f| f.kind() == "identifier" && PURE_BUILTINS.contains(&txt(f, src)));
                if !indirect && !pure {
                    calls = true;
                    let (args, kws) = call_args(n);
                    needed |= args.into_iter().any(is_it)
                        || kws.into_iter().filter_map(|k| field(k, "value")).any(is_it);
                }
            }
            "assignment" | "augmented_assignment" | "delete_statement" => {
                let targets = match n.kind() {
                    "delete_statement" => named_children(n),
                    _ => field(n, "left").into_iter().collect(),
                };
                needed |= n.kind() == "augmented_assignment" && targets.iter().any(|t| is_it(*t));
                for target in targets {
                    for_each_node(target, |t| {
                        needed |= t.kind() == "subscript" && field(t, "value").is_some_and(changed);
                    });
                }
            }
            _ => {}
        });
        if needed || !calls {
            return needed;
        }
        let mut scope = outer(lp);
        while let Some(s) = scope.filter(|s| s.kind() != "function_definition") {
            scope = outer(s);
        }
        let Some(scope) = scope.filter(|s| source.kind() == "identifier"
            && self.cache.bound.entry(s.id()).or_insert_with(|| bound_names(*s, src)).contains(&name))
        else {
            return true;
        };
        self.cache.nested.entry(scope.id()).or_insert_with(|| nested_names(scope, src)).0.contains(&name)
    }

    fn visit_call(&mut self, n: Node<'t>) {
        let src = self.src;
        let Some(f) = callee(n) else { return };
        let q = self.q(f);
        let (args, kws) = call_args(n);
        self.check_declared(f, &q, &args, &kws);
        self.check_cache_call(n, &q, &args, &kws);
        let queue = QUEUE_CTORS.contains(&q.as_str()) || self.policy.unbounded_queues.contains(&q);
        if queue && maxsize_zero(&args, &kws, src) {
            self.add(n, "memory-swell.unbounded-queue", I, vec![("call", format!("{q}()"))]);
        }
        if START_METHOD_CALLS.contains(&q.as_str()) && names_fork(&args, &kws, src) {
            self.add(n, "memory-swell.fork-start-method", I, vec![("call", q.clone())]);
        }
        if self.loop_depth > 0 && (CONCAT_SEQUENCE_CALLS.contains(&q.as_str()) || CONCAT_FIRST_ARG_CALLS.contains(&q.as_str())) {
            self.check_concat_loop(n, &q, &args);
        }
        if self.loop_depth > 0 && q == "copy.deepcopy" {
            self.add(n, "memory-swell.deepcopy-loop", W, vec![]);
        }
        if self.loop_depth > 0 && q == "re.compile"
            && args.first().is_some_and(|a| matches!(unwrap(*a).kind(), "string" | "concatenated_string"))
        {
            self.add(n, "memory-swell.recompile-loop", I, vec![]);
        }
        if q == "asyncio.create_task" && outer(n).is_some_and(|p| p.kind() == "expression_statement") {
            self.add(n, "task-retention.asyncio-task", W, vec![]);
        }
        if file_open(n, f, &q, src, &self.idx.imports) && unmanaged_open(n, src) {
            self.add(n, "resource-leak.file-handle", W, vec![]);
        }
        if f.kind() == "attribute" {
            let a = attr_name(f, src);
            if a == "setdefault" && self.loop_depth > 0 && args.len() >= 2
                && args[1].kind() == "list" && named_children(args[1]).is_empty()
                && outer(n).is_some_and(|p| p.kind() == "expression_statement")
            {
                let subj = field(f, "object").and_then(|o| dotted(o, src));
                self.add_s(n, "memory-swell.setdefault-loop", I, vec![], subj);
            }
            if a == "extend" && self.loop_depth > 0
                && args.first().is_some_and(|arg| arg.kind() == "list_comprehension")
            {
                let subj = field(f, "object").and_then(|o| dotted(o, src));
                self.add_s(args[0], "memory-swell.list-extend-loop", I, vec![], subj);
            }
            if let Some(an) = field(f, "attribute") {
                let recv = field(f, "object").and_then(|o| dotted(o, src));
                if a == "fetchall" && !bounded_fetch(n, src, &self.idx.imports, &mut self.cache.queries) {
                    self.add_s(an, "heap-inflation", W, vec![], recv.clone());
                }
                if a == "readlines" && args.is_empty() {
                    self.add_s(an, "text-inflation.whole-file", W, vec![("call", "readlines()".into())], recv.clone());
                }
                if ["split", "splitlines", "rsplit"].contains(&a) {
                    let inner = field(f, "object").map(unwrap).filter(|o| o.kind() == "call");
                    let is_read = inner.is_some_and(|c| {
                        callee(c).is_some_and(|cf| attr_name(cf, src) == "read")
                            && call_args(c).0.is_empty()
                    });
                    if is_read {
                        let subj = inner.and_then(|c| callee(c))
                            .and_then(|cf| field(cf, "object")).and_then(|o| dotted(o, src));
                        self.add_s(an, "text-inflation.whole-file", W, vec![("call", format!("read().{a}()"))], subj);
                    }
                }
            }
            if a == "append" && self.loop_depth > 0 && args.len() == 1 {
                let arg = unwrap(args[0]);
                let container = matches!(arg.kind(), "dictionary" | "tuple" | "list")
                    || (arg.kind() == "call"
                        && callee(arg).is_some_and(|x| x.kind() == "identifier" && txt(x, src) == "dict"));
                if container
                    && field(f, "object").is_some_and(|o| in_stream_loop(n, o, src, &self.idx.imports, &mut self.cache))
                {
                    let subj = field(f, "object").and_then(|o| dotted(o, src));
                    self.add_s(arg, "ram-fragmentation.append", W, vec![], subj);
                }
            }
            if EXECUTOR_METHODS.contains(&a) && !args.is_empty() {
                let obj = field(f, "object").map(unwrap);
                let is_exec = obj.is_some_and(|o| {
                    (o.kind() == "identifier" && self.executors.contains(txt(o, src)))
                        || (o.kind() == "call"
                            && callee(o).is_some_and(|of| EXECUTOR_CTORS.contains(&self.q(of).as_str())))
                });
                if is_exec {
                    self.check_thread_target(args[0]);
                }
            }
        }
        let pandas_call = q.rsplit('.').next().unwrap_or("");
        if q.starts_with("pandas.")
            && (PANDAS_LOADERS.contains(&pandas_call) || ["DataFrame", "Series"].contains(&pandas_call))
            && kwarg(&kws, "dtype", src).is_some_and(|v| object_dtype(v, src, &self.idx.imports))
        {
            let at = if f.kind() == "attribute" { field(f, "attribute").unwrap_or(f) } else { f };
            self.add_s(at, "pointer-chasing", W, vec![], dotted(f, src));
        }
        let blocking = BLOCKING_CALLS.contains(&q.as_str()) || self.policy.blocking_calls.contains(&q);
        if *self.async_stack.last().unwrap_or(&false) && blocking {
            self.add(f, "single-thread-stall.async-blocking", W, vec![("call", format!("{q}()"))]);
        }
        self.check_performance(f, &q, &args, &kws);
        if THREAD_CTORS.contains(&q.as_str()) {
            if let Some(t) = kwarg(&kws, "target", src) {
                self.check_thread_target(t);
            }
        }
        if f.kind() == "identifier" {
            let name = txt(f, src).to_string();
            if AGGREGATORS.contains(&name.as_str()) && args.len() == 1 && args[0].kind() == "list_comprehension" {
                self.add(args[0], "memory-swell.list-arg", W, vec![("call", name.clone())]);
            }
            if let Some(info) = self.idx.classes.get(&name).copied() {
                if self.loop_depth > 0 {
                    if info.needs_slots {
                        self.add_s(f, "ram-fragmentation.no-slots", I, vec![("name", name.clone())], Some(name.clone()));
                        if let Some(finding) = self.out.last_mut() {
                            finding.once = Some(info.row.to_string());
                        }
                    }
                    if let Some(edge) = info.cycle_edge {
                        let (es, ee) = (edge.start_position(), edge.end_position());
                        self.out.push(Finding {
                            start: f.start_position(), end: f.end_position(), key: "cyclic-reference".into(), sev: I,
                            local: vec![], related: vec![(es, ee, format!("Cycle edge created here in class {name}"))],
                            scope: scope_label(f, src), subject: Some(name.clone()), text: None, once: None,
                        });
                        if self.reported_cycles.insert(name.clone()) {
                            self.out.push(Finding {
                                start: es, end: ee, key: "cyclic-reference".into(), sev: I, local: vec![],
                                related: vec![(f.start_position(), f.end_position(),
                                    format!("{name} is instantiated inside a loop here"))],
                                scope: scope_label(edge, src), subject: Some(name.clone()), text: None, once: None,
                            });
                        }
                    }
                }
            }
        }
    }

    /// A mutable default that the function grows (= rules/visitor.py `_check_mutable_defaults`). Quiet
    /// when the function rebinds the parameter or only reads it.
    fn check_mutable_defaults(&mut self, def: Node<'t>) {
        let src = self.src;
        let Some(params) = field(def, "parameters") else { return };
        let body = scope_nodes(def);
        for p in named_children(params) {
            if !matches!(p.kind(), "default_parameter" | "typed_default_parameter") {
                continue;
            }
            let (Some(name_node), Some(value)) = (field(p, "name"), field(p, "value")) else { continue };
            if name_node.kind() != "identifier" || !mutable_literal(value, src) {
                continue;
            }
            let name = txt(name_node, src);
            let names = |n: Option<Node>| n.is_some_and(|x| x.kind() == "identifier" && txt(x, src) == name);
            let (mut grown, mut rebound) = (false, false);
            for &n in &body {
                match n.kind() {
                    "call" => {
                        if callee(n).is_some_and(|cf| cf.kind() == "attribute"
                            && GROW_METHODS.contains(&attr_name(cf, src)) && names(field(cf, "object")))
                        {
                            grown = true;
                        }
                    }
                    // `acc[key] = value`
                    "subscript" if names(field(n, "value")) && stored(n) => grown = true,
                    "import_statement" | "import_from_statement" => {
                        if import_bindings(n, src).iter().any(|b| b == name) { rebound = true; }
                    }
                    "identifier" if txt(n, src) == name && is_variable(n) && !in_import(n) && is_binding(n) => {
                        if outer(n).is_some_and(|o| o.kind() == "augmented_assignment" && same(field(o, "left"), n)) {
                            grown = true; // `acc += rows` extends a list in place
                        } else {
                            rebound = true;
                        }
                    }
                    _ => {}
                }
            }
            if grown && !rebound {
                self.add_s(value, "memory-swell.mutable-default", W, vec![("name", name.into())], Some(name.into()));
            }
        }
    }

    /// cpu-bound.*, io-wait.* and the data-engineering memory rules (= rules/visitor.py
    /// `_check_performance`). A call by name sits on the callee; a method sits on its name.
    fn check_performance(&mut self, f: Node<'t>, q: &str, args: &[Node<'t>], kws: &[Node<'t>]) {
        let src = self.src;
        let splat = args.iter().any(|a| a.kind() == "dictionary_splat"); // a **mapping may pass anything
        if HTTP_CALLS.contains(&q) && kwarg(kws, "timeout", src).is_none() && !splat {
            self.add(f, "io-wait.http-no-timeout", W, vec![("call", format!("{q}()"))]);
        }
        if self.loop_depth > 0 && CLIENT_CTORS.contains(&q) {
            self.add(f, "io-wait.client-in-loop", W, vec![("call", format!("{q}()"))]);
        }
        if q == SPARK_UDF {
            self.add(f, "cpu-bound.spark-python-udf", W, vec![]);
        }
        if self.loop_depth > 0 && q == STRPTIME {
            self.add(f, "cpu-bound.strptime-loop", I, vec![]);
        }
        if f.kind() != "attribute" {
            return;
        }
        let Some(an) = field(f, "attribute") else { return };
        let a = attr_name(f, src);
        let obj = field(f, "object");
        let recv = obj.and_then(|o| dotted(o, src));
        let no_args = args.is_empty() && kws.is_empty();
        if a == "iterrows" && no_args {
            self.add_s(an, "cpu-bound.pandas-iterrows", W, vec![], recv.clone());
        }
        if a == "apply" && kwarg(kws, "axis", src).is_some_and(|v| is_int_literal(v, src, 1) || is_str_literal(v, src, "columns")) {
            self.add_s(an, "cpu-bound.pandas-apply-rows", W, vec![], recv.clone());
        }
        if a == "map_elements" {
            self.add_s(an, "cpu-bound.polars-map-elements", W, vec![], recv.clone());
        }
        let limited = obj.is_some_and(|o| o.kind() == "call"
            && callee(o).is_some_and(|cf| cf.kind() == "attribute" && attr_name(cf, src) == "limit"));
        if a == "toPandas" && !limited { // `.limit(n).toPandas()` is bounded
            self.add_s(an, "memory-swell.spark-to-pandas", W, vec![], recv.clone());
        }
        if a == "to_dict" && (args.first().is_some_and(|x| is_str_literal(*x, src, "records"))
            || kwarg(kws, "orient", src).is_some_and(|v| is_str_literal(v, src, "records")))
        {
            self.add_s(an, "memory-swell.to-dict-records", I, vec![], recv.clone());
        }
        if a == "readall" && no_args && !is_self(obj, src) {
            self.add_s(an, "text-inflation.whole-object", I, vec![("call", "readall()".into())], recv.clone());
        }
        if a == "read" && no_args {
            if let Some(o) = obj.filter(|o| o.kind() == "subscript") {
                let mut cursor = o.walk();
                let index: Vec<Node> = o.children_by_field_name("subscript", &mut cursor).collect();
                if index.len() == 1 && is_str_literal(index[0], src, "Body") {
                    let subj = field(o, "value").and_then(|v| dotted(v, src));
                    self.add_s(an, "text-inflation.whole-object", I, vec![("call", "[\"Body\"].read()".into())], subj);
                }
            }
        }
    }

    fn check_thread_target(&mut self, target: Node<'t>) {
        if self.facts.get("gil_state").map(String::as_str) == Some("disabled") {
            return; // free-threaded runtime: threads do run Python code in parallel
        }
        let target = unwrap(target);
        if target.kind() != "identifier" {
            return; // unknown callable: we don't guess what it does
        }
        let name = txt(target, self.src).to_string();
        let Some(fn_node) = self.idx.functions.get(&name).copied() else { return };
        let prof = classify(fn_node, &self.idx, self.src, &mut HashSet::new());
        if let (Some(lp), false, false) = (prof.data_loop, prof.io, prof.native) {
            self.out.push(Finding {
                start: target.start_position(), end: target.end_position(),
                key: "single-thread-stall.cpu-thread".into(), sev: I, local: vec![("func", name.clone())],
                related: vec![(lp.start_position(), lp.end_position(),
                    format!("{name}() iterates its input in Python here"))],
                scope: scope_label(target, self.src), subject: Some(name.clone()), text: None, once: None,
            });
        }
    }
}

/// The names that are assigned a short list of constants in `scope` and used for nothing but reading:
/// any other use might add to the list, or hand it to something that does (= rules/visitor.py
/// `_find_short_lists`).
fn short_lists(scope: Node, src: &[u8]) -> HashSet<String> {
    let (mut assigned, mut others) = (HashSet::new(), HashSet::new());
    for_each_node(scope, |n| {
        if n.kind() != "identifier" || !is_variable(n) || !is_name_node(n) {
            return;
        }
        let name = txt(n, src).to_string();
        if is_written(n) {
            let value = outer(n)
                .filter(|p| p.kind() == "assignment" && same(field(*p, "left"), n))
                .filter(|p| !outer(*p).is_some_and(|o| o.kind() == "assignment"))
                .and_then(|p| field(p, "right"));
            if value.is_some_and(|v| is_short_list(v, src)) {
                assigned.insert(name);
            } else {
                others.insert(name);
            }
        } else if !only_read(n, src) {
            others.insert(name);
        }
    });
    assigned.retain(|name| !others.contains(name));
    assigned
}

/// Whether `n` is assigned to or deleted here, also as part of an unpacking.
fn is_written(n: Node) -> bool {
    let mut cur = n;
    while let Some(p) = outer(cur) {
        match p.kind() {
            "pattern_list" | "tuple_pattern" | "list_pattern" | "list_splat_pattern" | "tuple" | "list"
            | "expression_list" => cur = p,
            "delete_statement" => return true,
            "assignment" | "augmented_assignment" | "for_statement" | "for_in_clause" => {
                return same(field(p, "left"), cur);
            }
            "named_expression" => return same(field(p, "name"), cur),
            "as_pattern_target" => return true,
            _ => return false,
        }
    }
    false
}

fn only_read(n: Node, src: &[u8]) -> bool {
    let Some(p) = outer(n) else { return false };
    match p.kind() {
        "comparison_operator" => {
            // The operator before this operand.
            let mut cursor = p.walk();
            let mut operator = "";
            for child in p.children(&mut cursor).filter(|c| c.kind() != "comment") {
                if same(Some(unwrap(child)), n) {
                    break;
                }
                if !child.is_named() {
                    operator = child.kind();
                }
            }
            matches!(operator, "in" | "not in")
        }
        "for_statement" | "for_in_clause" => same(field(p, "right"), n),
        "subscript" => same(field(p, "value"), n) && !is_written(p),
        "argument_list" => outer(p).filter(|c| c.kind() == "call").and_then(callee).map(unwrap)
            .is_some_and(|f| f.kind() == "identifier"
                && (PURE_BUILTINS.contains(&txt(f, src)) || ITERATOR_WRAPPERS.contains(&txt(f, src)))),
        _ => false,
    }
}

/// A list display of one to `SHORT_LIST` constants, as `ast.Constant` sees them (no f-string).
fn is_short_list(value: Node, src: &[u8]) -> bool {
    let value = unwrap(value);
    let constant = |n: Node| match n.kind() {
        "integer" | "float" | "true" | "false" | "none" | "ellipsis" => true,
        "string" | "concatenated_string" => {
            let mut formatted = false;
            for_each_node(n, |x| {
                formatted |= x.kind() == "string_start" && txt(x, src).contains(['f', 'F', 't', 'T']);
            });
            !formatted
        }
        _ => false,
    };
    let items: Vec<Node> = named_children(value).into_iter().filter(|c| c.kind() != "comment").map(unwrap).collect();
    value.kind() == "list" && !items.is_empty() && items.len() <= SHORT_LIST && items.into_iter().all(constant)
}

/// The string that `n` adds to and the outermost loop around it (= rules/visitor.py `_accumulation`).
fn accumulation(n: Node, src: &[u8]) -> Option<String> {
    let name = field(n, "left").and_then(|l| dotted(l, src))?;
    let (mut loop_node, mut parent) = (None, outer(n));
    while let Some(p) = parent.filter(|p| !matches!(p.kind(), "function_definition" | "class_definition")) {
        if matches!(p.kind(), "for_statement" | "while_statement") {
            loop_node = Some(p);
        }
        parent = outer(p);
    }
    let start = loop_node?.start_position();
    Some(format!("{}:{}:{name}", start.row, start.column))
}

/// (= rules/visitor.py `_appends_in_place`)
fn appends_in_place(n: Node, src: &[u8], cache: &mut Cache) -> bool {
    let Some(target) = field(n, "left").filter(|l| l.kind() == "identifier") else { return false };
    let name = txt(target, src);
    let (mut loop_node, mut scope) = (None, outer(n));
    while let Some(s) = scope.filter(|s| !matches!(s.kind(), "function_definition" | "class_definition" | "module")) {
        if matches!(s.kind(), "for_statement" | "while_statement") {
            loop_node = Some(s);
        }
        scope = outer(s);
    }
    let (Some(loop_node), Some(scope)) = (loop_node, scope) else { return false };
    if scope.kind() != "function_definition"
        || !cache.bound.entry(scope.id()).or_insert_with(|| bound_names(scope, src)).contains(name)
    {
        return false;
    }
    !cache.nested.entry(scope.id()).or_insert_with(|| nested_names(scope, src)).1.contains(name)
        && !cache.kept.entry(loop_node.id()).or_insert_with(|| kept_names(loop_node, src)).contains(name)
}

/// The names whose value something in `loop` may keep a reference to (= rules/visitor.py `_kept_names`).
fn kept_names(l: Node, src: &[u8]) -> HashSet<String> {
    let mut kept = HashSet::new();
    for_each_node(l, |x| {
        if x.kind() == "identifier" && is_variable(x) && is_name_node(x) && !is_written(x) && !looked_at(x, src) {
            kept.insert(txt(x, src).to_string());
        }
    });
    kept
}

/// A use of a string that keeps no reference to it (= rules/visitor.py `_looked_at`).
fn looked_at(n: Node, src: &[u8]) -> bool {
    let Some(mut p) = outer(n) else { return false };
    // `s += s` reads the string that it extends.
    if p.kind() == "augmented_assignment" && field(p, "left").is_some_and(|l| txt(l, src) == txt(n, src)) {
        return false;
    }
    match p.kind() {
        "comparison_operator" | "binary_operator" | "augmented_assignment" | "return_statement" | "interpolation"
        | "attribute" | "not_operator" => return true,
        "subscript" => return same(field(p, "value"), n),
        "argument_list" => {
            return outer(p).filter(|c| c.kind() == "call").and_then(callee).map(unwrap)
                .is_some_and(|f| f.kind() == "identifier" && PURE_BUILTINS.contains(&txt(f, src)));
        }
        _ => {}
    }
    let mut node = n;
    while p.kind() == "boolean_operator" {
        node = p;
        let Some(up) = outer(p) else { return false };
        p = up;
    }
    matches!(p.kind(), "if_statement" | "elif_clause" | "while_statement") && same(field(p, "condition"), node)
}
