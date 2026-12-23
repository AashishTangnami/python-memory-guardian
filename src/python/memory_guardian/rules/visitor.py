"""Pass 2: the visitor, the counterpart of src/rust/src/visitor.rs."""
from __future__ import annotations

import ast

from .index import FileIndex, _cycle_edge, bound_names, scoped_index
from .model import Finding, Severity
from .policy import EMPTY, Policy
from .sql import bounded_fetch
from .syntax import (
    _is_listish, _is_strish, _object_dtype, _occurrences, dotted, fresh_each_pass, handed_on, in_nested_scope,
    in_stream_loop, nested_names, once, qualname, scope_nodes, stored_into,
)
from .tables import (
    AGGREGATORS, BLOCKING_CALLS, CLIENT_CTORS, CONCAT_FIRST_ARG_CALLS, CONCAT_SEQUENCE_CALLS,
    EXECUTOR_CTORS, EXECUTOR_METHODS, GROW_METHODS, HTTP_CALLS, ITERATOR_WRAPPERS, MUTATOR_PREFIXES,
    NAMESPACE_CALLS, PANDAS_LOADERS, PURE_BUILTINS, QUEUE_CTORS, SHORT_LIST, SNAPSHOT_MUTATORS, SPARK_UDF,
    START_METHOD_CALLS, VIEW_METHODS, STRPTIME, THREAD_CTORS,
)
from .threads import classify

W, I = Severity.Warning, Severity.Information


def _file_open(node: ast.Call, q: str, idx: FileIndex) -> bool:
    if q in {"open", "builtins.open", "io.open"}:
        return True
    f = node.func
    return (isinstance(f, ast.Attribute) and f.attr == "open"
            and isinstance(f.value, ast.Call)
            and qualname(f.value.func, idx.imports) == "pathlib.Path")


def _maxsize_none(call: ast.Call) -> bool:
    """`lru_cache(None)` / `lru_cache(maxsize=None)`: a cache that never evicts."""
    return bool((call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value is None)
                or any(k.arg == "maxsize" and isinstance(k.value, ast.Constant)
                       and k.value.value is None for k in call.keywords))


def _maxsize_zero(call: ast.Call) -> bool:
    """`Queue()` / `Queue(0)` / `Queue(maxsize=0)`: a queue that never fills. A size that is not
    an integer literal, or that `*args` / `**kwargs` may supply, is unknown and counts as bounded."""
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return False
    size = call.args[0] if call.args else next(
        (k.value for k in call.keywords if k.arg == "maxsize"), None)
    return size is None or (isinstance(size, ast.Constant) and type(size.value) is int
                            and size.value == 0)


def _names_fork(call: ast.Call) -> bool:
    """`set_start_method("fork")` / `get_context(method="fork")`: the method given as a literal."""
    method = call.args[0] if call.args else next(
        (k.value for k in call.keywords if k.arg == "method"), None)
    return isinstance(method, ast.Constant) and method.value == "fork"


def _is_int(node, value: int) -> bool:
    """An int literal equal to `value`; `True` is a bool, not the int 1."""
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == value


def _is_text(node, value: str) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value == value


def _mutable_literal(node) -> bool:
    """A list, dict or set display, or `list()` / `dict()` / `set()` with no argument."""
    return isinstance(node, (ast.List, ast.Dict, ast.Set)) or (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id in {"list", "dict", "set"} and not node.args and not node.keywords)


class Visitor(ast.NodeVisitor):
    def __init__(self, idx: FileIndex, facts: dict, tree: ast.Module, policy: Policy = EMPTY):
        self.idx, self.facts, self.policy = idx, facts, policy
        self.parents = {child: parent for parent in ast.walk(tree)
                        for child in ast.iter_child_nodes(parent)}
        self.out: list[Finding] = []
        self.loop_depth = 0
        self.async_stack: list[bool] = [False]
        self.reported_cycles: set[str] = set()
        self.str_names: set[str] = set()
        self.list_names: set[str] = set()
        self._cache: dict = {}      # what `once` worked out about a scope or loop
        self.executors: set[str] = set()
        self.class_parent = None

    def add(self, *a, **k):
        self.out.append(Finding(*a, **k))

    def q(self, node):
        return qualname(node, self.idx.imports)

    def _unmanaged_open(self, node: ast.Call) -> bool:
        cur = node
        consumed = False    # past `.read()` or `[0]`: the value is no longer the handle
        while cur in self.parents:
            parent = self.parents[cur]
            if isinstance(parent, ast.withitem):
                return False
            if isinstance(parent, ast.Call) and (cur in parent.args or
                    any(k.value is cur for k in parent.keywords)):
                return False  # the callee may take ownership
            if isinstance(parent, ast.keyword):
                # A child process gets its own copy of a standard stream; this one stays open.
                return parent.arg in ("stdin", "stdout", "stderr")
            if isinstance(parent, (ast.Return, ast.Yield, ast.YieldFrom)):
                return False  # ownership may be passed to the caller
            if isinstance(parent, (ast.Assign, ast.AnnAssign)) and parent.value is cur:
                targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
                if not consumed and any(isinstance(t, (ast.Attribute, ast.Subscript)) for t in targets):
                    return False  # stored: the object or container that holds it owns it
                names = {t.id for t in targets if isinstance(t, ast.Name)}
                if names:
                    scope = parent
                    while scope in self.parents and not isinstance(scope, (ast.Module, ast.FunctionDef,
                                                                           ast.AsyncFunctionDef, ast.Lambda)):
                        scope = self.parents[scope]
                    if consumed:
                        if any(isinstance(n, ast.Attribute) and n.attr == "close" and dotted(n.value) in names
                               for n in scope_nodes(scope)):
                            return False
                    elif handed_on(scope, names, self.parents):
                        return False
                break
            if isinstance(parent, (ast.Expr, ast.Call, ast.Attribute, ast.Await, ast.Subscript,
                                   ast.IfExp, ast.BoolOp, ast.NamedExpr)):
                consumed = consumed or isinstance(parent, (ast.Attribute, ast.Subscript))
                cur = parent
                continue
            break
        return True

    # ---- scopes
    def _state(self):
        return self.idx, self.str_names, self.list_names, self.executors, self.loop_depth, self.class_parent

    def _restore(self, state):
        self.idx, self.str_names, self.list_names, self.executors, self.loop_depth, self.class_parent = state

    def _enter_scope(self, node, base):
        idx, strings, lists, executors, _, _ = base
        bound = bound_names(node)
        self.idx = scoped_index(node, idx)
        self.str_names, self.list_names = strings - bound, lists - bound
        self.executors = executors - bound
        self.loop_depth = 0
        self.class_parent = None

    def _visit_func(self, node, is_async: bool):
        # Decorators, parameter annotations and defaults belong to the enclosing scope. The
        # decorators come before the cache check, as in the Rust server, so two findings that
        # start at the same decorator are published in the same order by both.
        for expr in node.decorator_list:
            self.visit(expr)
        self._check_cache_decorators(node)
        self._check_mutable_defaults(node)
        a = node.args
        params = a.posonlyargs + a.args + [a.vararg] + a.kwonlyargs + [a.kwarg]
        for expr in [p.annotation for p in params if p and p.annotation] + a.defaults + [
                x for x in a.kw_defaults if x]:
            self.visit(expr)
        saved = self._state()
        self._enter_scope(node, self.class_parent or saved)
        self.async_stack.append(is_async)
        for stmt in node.body:
            self.visit(stmt)
        self.async_stack.pop()
        self._restore(saved)

    def visit_FunctionDef(self, node):
        self._visit_func(node, False)

    def visit_AsyncFunctionDef(self, node):
        self._visit_func(node, True)

    def visit_Lambda(self, node):
        for expr in node.args.defaults + [x for x in node.args.kw_defaults if x]:
            self.visit(expr)
        saved = self._state()
        self._enter_scope(node, self.class_parent or saved)
        self.async_stack.append(False)
        self.visit(node.body)
        self.async_stack.pop()
        self._restore(saved)

    def visit_ClassDef(self, node):
        if (_cycle_edge(node) is not None and any(
                isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == "__del__"
                for stmt in node.body)):
            self.add(node, "gc-cycle-risk", I, subject=node.name)
        for expr in node.decorator_list + node.bases + [k.value for k in node.keywords]:
            self.visit(expr)
        saved = self._state()
        self._enter_scope(node, saved)
        self.loop_depth = saved[4]  # Class bodies execute immediately in the surrounding loop.
        self.class_parent = saved[-1] or saved
        for stmt in node.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stmt._pmg_method = True  # noqa: SLF001 - marker for cache rule
            self.visit(stmt)
        self._restore(saved)

    def _needs_copy(self, loop, source: ast.expr) -> bool:
        """Whether `for ... in list(source)` needs its copy: `source` reads a collection that may
        change while the loop runs. The loop changes it, hands it to a call or lets other code run, or it
        is shared (an attribute, or a name that is not this function's own or that a nested function
        uses) and the loop calls something. For another method's result, such as `graph.nodes()`, only a
        change of the object counts."""
        indirect = subscripted = False
        while True:
            func = source.func if isinstance(source, ast.Call) else None
            if isinstance(source, ast.Subscript):
                source, subscripted = source.value, True
            elif isinstance(func, ast.Attribute):
                indirect = indirect or func.attr not in VIEW_METHODS
                source = func.value
            elif isinstance(func, ast.Name) and func.id in ITERATOR_WRAPPERS and source.args:
                source = source.args[0]
            elif isinstance(func, ast.Name) and func.id == "filter" and len(source.args) == 2:
                source = source.args[1]
            elif isinstance(func, ast.Name) and func.id in NAMESPACE_CALLS:
                return True
            else:
                break
        name = dotted(source)
        if name is None or (indirect and self.idx.imports.get(name, "<local>") != "<local>"):
            return False    # not a collection that exists already, such as `list(read_rows())`

        def changed(target):    # for `list(graph[n])`, a change of `graph[n]` counts too
            while subscripted and isinstance(target, ast.Subscript):
                target = target.value
            return dotted(target) == name

        calls = False
        for statement in loop.body:
            for node in ast.walk(statement):
                if isinstance(node, (ast.Await, ast.Yield, ast.YieldFrom, ast.AsyncFor, ast.AsyncWith)):
                    if not indirect:
                        return True
                if isinstance(node, ast.Call):
                    if (isinstance(node.func, ast.Attribute) and changed(node.func.value)
                            and (node.func.attr in SNAPSHOT_MUTATORS
                                 or node.func.attr.startswith(MUTATOR_PREFIXES))):
                        return True
                    if indirect or (isinstance(node.func, ast.Name) and node.func.id in PURE_BUILTINS):
                        continue
                    calls = True
                    if any(dotted(a) == name for a in node.args + [k.value for k in node.keywords if k.arg]):
                        return True
                targets = (node.targets if isinstance(node, (ast.Assign, ast.Delete))
                           else [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
                if isinstance(node, ast.AugAssign) and dotted(node.target) == name:
                    return True
                if any(isinstance(t, ast.Subscript) and changed(t.value)
                       for target in targets for t in ast.walk(target)):
                    return True
        if not calls:
            return False
        scope = self.parents.get(loop)
        while scope is not None and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = self.parents.get(scope)
        if not (isinstance(source, ast.Name) and scope is not None
                and name in once(self._cache, bound_names, scope)):
            return True
        return name in once(self._cache, nested_names, scope)[0]

    def _short_constant_list(self, use: ast.AST, name: str) -> bool:
        """Whether `name` is only ever a short list of constants written in the code, which is only
        read. Looking through such a list costs the same however much data there is."""
        scope = self.parents.get(use)
        while scope is not None and not isinstance(scope, ast.Module):
            if (isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and name in once(self._cache, bound_names, scope)):
                break
            scope = self.parents.get(scope)
        return scope is not None and name in once(self._cache, self._find_short_lists, scope)

    def _find_short_lists(self, scope: ast.AST) -> set[str]:
        """The names that are assigned a short list of constants in `scope` and used for nothing but
        reading: any other use might add to the list, or hand it to something that does."""
        assigned, others = set(), set()
        for node in ast.walk(scope):
            if not isinstance(node, ast.Name) or isinstance(node.ctx, ast.Del):
                continue
            parent = self.parents.get(node)
            if isinstance(node.ctx, ast.Store):
                value = (parent.value if isinstance(parent, ast.AnnAssign)
                         or (isinstance(parent, ast.Assign) and len(parent.targets) == 1
                             and parent.targets[0] is node) else None)
                if (isinstance(value, ast.List) and 0 < len(value.elts) <= SHORT_LIST
                        and all(isinstance(e, ast.Constant) for e in value.elts)):
                    assigned.add(node.id)
                else:
                    others.add(node.id)
            elif not self._only_read(node, parent):
                others.add(node.id)
        return assigned - others

    def _only_read(self, node: ast.Name, parent: ast.AST) -> bool:
        if isinstance(parent, ast.Compare):
            return any(c is node and isinstance(op, (ast.In, ast.NotIn))
                       for op, c in zip(parent.ops, parent.comparators))
        if isinstance(parent, (ast.For, ast.AsyncFor, ast.comprehension)):
            return parent.iter is node
        if isinstance(parent, ast.Subscript):
            return parent.value is node and isinstance(parent.ctx, ast.Load)
        return (isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name)
                and (parent.func.id in PURE_BUILTINS or parent.func.id in ITERATOR_WRAPPERS)
                and node in parent.args)

    def _forget_lists(self, *targets) -> None:
        """A loop, `with` or unpacking that binds a name again: it need not be a list any more."""
        bound = {n.id for t in targets if t is not None for n in ast.walk(t)
                 if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        self.list_names = self.list_names - bound

    # ---- loops
    def _visit_loop(self, node):
        if isinstance(node, (ast.For, ast.AsyncFor)):
            it = node.iter
            if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "list" \
                    and it.args:
                if not self._needs_copy(node, it.args[0]):
                    self.add(it, "memory-swell.list-copy", W, {"call": "list(...)"},
                             subject=dotted(node.target))
            elif isinstance(it, ast.ListComp):
                self.add(it, "memory-swell.list-copy", W, {"call": "a list comprehension"},
                         subject=dotted(node.target))
            self.visit(node.target)
            self.visit(node.iter)
            self._forget_lists(node.target)
        else:
            self.visit(node.test)
        self.loop_depth += 1
        for s in node.body:
            self.visit(s)
        self.loop_depth -= 1
        for s in node.orelse:
            self.visit(s)

    visit_For = visit_AsyncFor = visit_While = _visit_loop

    def _visit_comp(self, node):
        self.loop_depth += 1
        outside = self.list_names
        self._forget_lists(*[g.target for g in node.generators])
        self.generic_visit(node)
        self.list_names = outside
        self.loop_depth -= 1

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = _visit_comp

    # ---- name tracking (str / list variables, executors)
    def visit_Assign(self, node):
        self.visit(node.value)
        for t in node.targets:
            if isinstance(t, ast.Name):
                (self.str_names.add if _is_strish(node.value) else self.str_names.discard)(t.id)
                (self.list_names.add if _is_listish(node.value) else self.list_names.discard)(t.id)
                if isinstance(node.value, ast.Call) and self.q(node.value.func) in EXECUTOR_CTORS:
                    self.executors.add(t.id)
                else:
                    self.executors.discard(t.id)
                self.idx.imports[t.id] = '<local>'
                self.idx.functions.pop(t.id, None)
                self.idx.classes.pop(t.id, None)
            else:
                self._forget_lists(t)
            self.visit(t)

    def visit_With(self, node):
        for item in node.items:
            ce = item.context_expr
            if isinstance(ce, ast.Call) and self.q(ce.func) in EXECUTOR_CTORS \
                    and isinstance(item.optional_vars, ast.Name):
                self.executors.add(item.optional_vars.id)
        for item in node.items:     # in order: a later item's expression may use an earlier name
            self.visit(item)
            self._forget_lists(item.optional_vars)
        for statement in node.body:
            self.visit(statement)

    visit_AsyncWith = visit_With

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        if node.value is not None and not _is_listish(node.value):
            self._forget_lists(node.target)

    def visit_NamedExpr(self, node):
        self.generic_visit(node)
        if not _is_listish(node.value):
            self._forget_lists(node.target)

    # ---- frame retention: an `except ... as` name stored beyond its handler
    def visit_ExceptHandler(self, node):
        if node.name:
            self._check_stored_exception(node)
        self.generic_visit(node)

    def _check_stored_exception(self, handler: ast.ExceptHandler) -> None:
        """`self.err = e` / `d[k] = e` / `errors.append(e)` inside `except ... as e`. A nested
        `except ... as` block is left to its own check, so every node is searched once."""
        loads, binds = _occurrences(handler, handler.name, skip_handlers=True)
        if binds:
            return  # rebound inside the handler: the name may no longer be the exception
        for load in loads:
            place = stored_into(load, self.parents)
            if place is not None and not in_nested_scope(load, handler, self.parents):
                self.add(load, "frame-retention.stored-exception", I, {"name": handler.name},
                         subject=dotted(place))

    # ---- text inflation: str += in loops
    def visit_AugAssign(self, node):
        if self.loop_depth and isinstance(node.op, ast.Add):
            t = node.target
            grows = (isinstance(t, ast.Name) and t.id in self.str_names) or _is_strish(node.value)
            if grows and not fresh_each_pass(node, self.parents):
                local = self._appends_in_place(node)
                self.add(node, "text-inflation.concat", I if local else W, {"variant": "local"} if local else {},
                         subject=dotted(t), once=self._accumulation(node))
        self.generic_visit(node)

    def _accumulation(self, node: ast.AugAssign):
        """The string that `node` adds to and the outermost loop around it, to report them once: one
        change (collect the pieces, then join them) removes every `+=` on it there. None for a target
        that is not a plain name."""
        name, loop, parent = dotted(node.target), None, self.parents.get(node)
        while parent is not None and not isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if isinstance(parent, (ast.For, ast.AsyncFor, ast.While)):
                loop = parent
            parent = self.parents.get(parent)
        return None if name is None or loop is None else (loop.lineno, loop.col_offset, name)

    def _appends_in_place(self, node: ast.AugAssign) -> bool:
        """Whether CPython can usually extend the string where it is: the target is a function's own
        local that no nested scope uses, and nothing in the loop keeps a second reference to it. Module
        and class level names, globals and closures are copied on each `+=` by most versions."""
        if not isinstance(node.target, ast.Name):
            return False
        name, loop, scope = node.target.id, None, self.parents.get(node)
        while scope is not None and not isinstance(
                scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if isinstance(scope, (ast.For, ast.AsyncFor, ast.While)):
                loop = scope
            scope = self.parents.get(scope)
        if (loop is None or not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef))
                or name not in once(self._cache, bound_names, scope)):
            return False
        return (name not in once(self._cache, nested_names, scope)[1]
                and name not in once(self._cache, self._kept_names, loop))

    def _kept_names(self, loop: ast.AST) -> set[str]:
        """The names whose value something in `loop` may keep a reference to."""
        return {n.id for n in ast.walk(loop)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and not self._looked_at(n)}

    def _looked_at(self, node: ast.Name) -> bool:
        """A use of a string that keeps no reference to it."""
        parent = self.parents.get(node)
        if isinstance(parent, ast.AugAssign) and dotted(parent.target) == node.id:
            return False    # `s += s` reads the string that it extends
        if isinstance(parent, (ast.Compare, ast.BinOp, ast.AugAssign, ast.Return, ast.FormattedValue,
                               ast.Attribute, ast.Subscript)):
            return not isinstance(parent, ast.Subscript) or parent.value is node
        if isinstance(parent, ast.UnaryOp):
            return isinstance(parent.op, ast.Not)
        if isinstance(parent, ast.Call):
            return isinstance(parent.func, ast.Name) and parent.func.id in PURE_BUILTINS and node in parent.args
        while isinstance(parent, ast.BoolOp):
            node, parent = parent, self.parents.get(parent)
        return isinstance(parent, (ast.If, ast.While)) and parent.test is node

    # ---- single-thread stall: `x in some_list` in loops
    def visit_Compare(self, node):
        if self.loop_depth:
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, ast.Name) \
                        and right.id in self.list_names and not self._short_constant_list(node, right.id):
                    self.add(node, "single-thread-stall.list-membership", W, {"name": right.id},
                             subject=right.id)
        self.generic_visit(node)

    # ---- imports alone do not establish any data layout
    def visit_Import(self, node):
        pass

    def visit_ImportFrom(self, node):
        pass

    # ---- memory swell: unbounded caches
    def _check_mutable_defaults(self, fn):
        """A mutable default that the function grows: every call that uses the default shares it.
        Quiet when the function rebinds the parameter (`acc = list(acc)`) or only reads it."""
        a = fn.args
        positional = a.posonlyargs + a.args
        pairs = list(zip(positional[len(positional) - len(a.defaults):], a.defaults)) + [
            (arg, d) for arg, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
        for arg, default in pairs:
            if not _mutable_literal(default):
                continue
            name, grown, rebound = arg.arg, False, False
            for n in scope_nodes(fn):
                parent = self.parents.get(n)
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in GROW_METHODS
                        and isinstance(n.func.value, ast.Name) and n.func.value.id == name):
                    grown = True
                elif isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == name and (
                        (isinstance(parent, ast.Assign) and n in parent.targets)
                        or (isinstance(parent, (ast.AugAssign, ast.AnnAssign)) and parent.target is n)):
                    grown = True        # `acc[key] = value`
                elif isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)):
                    if isinstance(parent, ast.AugAssign) and parent.target is n:
                        grown = True    # `acc += rows` extends a list in place
                    else:
                        rebound = True
                elif (isinstance(n, ast.ExceptHandler) and n.name == name) or (
                        isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) == name):
                    rebound = True
            if grown and not rebound:
                self.add(default, "memory-swell.mutable-default", W, {"name": name}, subject=name)

    def _check_cache_decorators(self, fn):
        for d in fn.decorator_list:
            if not isinstance(d, ast.Call) and self.q(d) == SPARK_UDF:
                self.add(d, "cpu-bound.spark-python-udf", W)   # bare @udf; @udf(...) is a call
            unbounded = self.q(d) == "functools.cache" or (
                isinstance(d, ast.Call) and self.q(d.func) == "functools.lru_cache"
                and _maxsize_none(d))
            if not unbounded:
                continue
            a = fn.args.posonlyargs + fn.args.args
            is_method = getattr(fn, "_pmg_method", False) and a and a[0].arg == "self"
            if is_method:
                self.add(d, "memory-swell.method-cache", W, subject=fn.name)
            else:
                self.add(d, "memory-swell.unbounded-cache", I, subject=fn.name)

    def _check_cache_call(self, node: ast.Call, q: str) -> None:
        """`functools.cache(g)` / `lru_cache(maxsize=None)(g)`: the decorator rule's call form."""
        parent = self.parents.get(node)
        if (isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node in parent.decorator_list):
            return  # reported by _check_cache_decorators
        if q == "functools.cache":
            if len(node.args) != 1:
                return
            subject = dotted(node.args[0])
        elif q == "functools.lru_cache" and _maxsize_none(node):
            subject = None
            if isinstance(parent, ast.Call) and parent.func is node and parent.args:
                subject = dotted(parent.args[0])
            elif isinstance(parent, ast.Assign) and parent.value is node:
                subject = dotted(parent.targets[-1])
            elif isinstance(parent, ast.AnnAssign) and parent.value is node:
                subject = dotted(parent.target)
        else:
            return
        self.add(node, "memory-swell.unbounded-cache", I, subject=subject)

    # ---- memory swell: a result rebuilt from itself in a loop
    def _check_concat_loop(self, node: ast.Call, q: str) -> None:
        """`df = pandas.concat([df, part])` / `arr = numpy.append(arr, x)`: the assigned name is
        also an input, so each call copies everything accumulated so far."""
        parent = self.parents.get(node)
        if not (isinstance(parent, ast.Assign) and parent.value is node
                and len(parent.targets) == 1 and node.args):
            return
        name, first = dotted(parent.targets[0]), node.args[0]
        if q in CONCAT_FIRST_ARG_CALLS:
            inputs = [first]
        else:
            inputs = first.elts if isinstance(first, (ast.List, ast.Tuple)) else []
        if name and any(dotted(x) == name for x in inputs):
            self.add(node, "memory-swell.concat-loop", W, {"call": f"{q}()", "name": name},
                     subject=name)

    # ---- project policy: calls the project does not allow, and arguments it requires
    def _check_declared(self, node: ast.Call, q: str) -> None:
        """Declared rules whose `call` is this callee, in policy order (disallowed, then required).
        Only keyword arguments count as passed; a `**mapping` may pass any of them."""
        for rule in self.policy.by_call.get(q, ()):
            if not rule.arguments:
                self.add(node.func, rule.code, W, text=rule.text())
            elif all(k.arg is not None for k in node.keywords):
                given = {k.arg for k in node.keywords}
                missing = [name for name in rule.arguments if name not in given]
                if missing:
                    self.add(node.func, rule.code, W, text=rule.text(missing))

    # ---- calls
    def visit_Call(self, node):
        f = node.func
        q = self.q(f) or ""
        policy = self.policy
        if policy.by_call:
            self._check_declared(node, q)
        self._check_cache_call(node, q)
        if (q in QUEUE_CTORS or q in policy.unbounded_queues) and _maxsize_zero(node):
            self.add(node, "memory-swell.unbounded-queue", I, {"call": f"{q}()"})
        if q in START_METHOD_CALLS and _names_fork(node):
            self.add(node, "memory-swell.fork-start-method", I, {"call": q})
        if self.loop_depth and (q in CONCAT_SEQUENCE_CALLS or q in CONCAT_FIRST_ARG_CALLS):
            self._check_concat_loop(node, q)
        if self.loop_depth and q == "copy.deepcopy":
            self.add(node, "memory-swell.deepcopy-loop", W)
        if (self.loop_depth and q == "re.compile" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, (str, bytes))):
            self.add(node, "memory-swell.recompile-loop", I)
        if q == "asyncio.create_task" and isinstance(self.parents.get(node), ast.Expr):
            self.add(node, "task-retention.asyncio-task", W)
        if _file_open(node, q, self.idx) and self._unmanaged_open(node):
            self.add(node, "resource-leak.file-handle", W)
        if isinstance(f, ast.Attribute):
            span = (f.end_lineno, f.end_col_offset - len(f.attr), f.end_col_offset)
            if (f.attr == "setdefault" and self.loop_depth and len(node.args) >= 2
                    and isinstance(node.args[1], ast.List) and not node.args[1].elts
                    and isinstance(self.parents.get(node), ast.Expr)):
                self.add(node, "memory-swell.setdefault-loop", I, subject=dotted(f.value))
            if (f.attr == "extend" and self.loop_depth and node.args
                    and isinstance(node.args[0], ast.ListComp)):
                self.add(node.args[0], "memory-swell.list-extend-loop", I,
                         subject=dotted(f.value))
            # heap inflation
            if f.attr == "fetchall" and not bounded_fetch(node, self.parents, self.idx.imports, self._cache):
                self.add(node, "heap-inflation", W, span=span, subject=dotted(f.value))
            # text inflation: whole-file reads
            if f.attr == "readlines" and not node.args:
                self.add(node, "text-inflation.whole-file", W, {"call": "readlines()"}, span=span,
                         subject=dotted(f.value))
            if f.attr in {"split", "splitlines", "rsplit"} and isinstance(f.value, ast.Call) \
                    and isinstance(f.value.func, ast.Attribute) and f.value.func.attr == "read" \
                    and not f.value.args:
                self.add(node, "text-inflation.whole-file", W, {"call": f"read().{f.attr}()"},
                         span=span, subject=dotted(f.value.func.value))
            # ram fragmentation: per-row container appends
            if f.attr == "append" and self.loop_depth and len(node.args) == 1:
                arg = node.args[0]
                if isinstance(arg, (ast.Dict, ast.Tuple, ast.List)) or (
                        isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name)
                        and arg.func.id == "dict"):
                    if in_stream_loop(node, self.parents, self.idx.imports, self._cache):
                        self.add(arg, "ram-fragmentation.append", W, subject=dotted(f.value))
            # threads: executor.submit(fn, ...) / ThreadPoolExecutor().map(fn, ...)
            if f.attr in EXECUTOR_METHODS and node.args and (
                    (isinstance(f.value, ast.Name) and f.value.id in self.executors)
                    or (isinstance(f.value, ast.Call) and self.q(f.value.func) in EXECUTOR_CTORS)):
                self._check_thread_target(node.args[0])
        # Unknown/numeric pandas inputs can use compact arrays. Require dtype evidence.
        if (q.startswith("pandas.") and q.split(".")[-1] in
                PANDAS_LOADERS | {"DataFrame", "Series"} and any(
                    k.arg == "dtype" and _object_dtype(k.value, self.idx.imports)
                    for k in node.keywords)):
            span = None
            if isinstance(f, ast.Attribute):
                span = (f.end_lineno, f.end_col_offset - len(f.attr), f.end_col_offset)
            self.add(f, "pointer-chasing", W, span=span, subject=dotted(f))
        # stall: blocking call in async def
        if self.async_stack[-1] and (q in BLOCKING_CALLS or q in policy.blocking_calls):
            self.add(f, "single-thread-stall.async-blocking", W, {"call": f"{q}()"})
        self._check_performance(node, f, q)
        # threads: threading.Thread(target=fn)
        if q in THREAD_CTORS:
            for k in node.keywords:
                if k.arg == "target":
                    self._check_thread_target(k.value)
        if isinstance(f, ast.Name):
            # memory swell: sum([...]) etc.
            if f.id in AGGREGATORS and len(node.args) == 1 and isinstance(node.args[0], ast.ListComp):
                self.add(node.args[0], "memory-swell.list-arg", W, {"call": f.id})
            info = self.idx.classes.get(f.id)
            if info and self.loop_depth:
                if info.needs_slots:
                    self.add(f, "ram-fragmentation.no-slots", I, {"name": f.id}, subject=f.id, once=info.line)
                if info.cycle_edge is not None:
                    self.add(f, "cyclic-reference", I, subject=f.id,
                             related=[(info.cycle_edge, f"Cycle edge created here in class {f.id}")])
                    if f.id not in self.reported_cycles:
                        self.reported_cycles.add(f.id)
                        self.add(info.cycle_edge, "cyclic-reference", I, subject=f.id,
                                 related=[(f, f"{f.id} is instantiated inside a loop here")])
        self.generic_visit(node)

    def _check_performance(self, node: ast.Call, f: ast.AST, q: str) -> None:
        """cpu-bound.*, io-wait.* and the data-engineering memory rules (= visitor.rs
        `check_performance`). A call by name sits on the callee; a method sits on its name."""
        kw = {k.arg: k.value for k in node.keywords}
        if q in HTTP_CALLS and "timeout" not in kw and None not in kw:     # None: a **mapping may pass it
            self.add(f, "io-wait.http-no-timeout", W, {"call": f"{q}()"})
        if self.loop_depth and q in CLIENT_CTORS:
            self.add(f, "io-wait.client-in-loop", W, {"call": f"{q}()"})
        if q == SPARK_UDF:
            self.add(f, "cpu-bound.spark-python-udf", W)
        if self.loop_depth and q == STRPTIME:
            self.add(f, "cpu-bound.strptime-loop", I)
        if not isinstance(f, ast.Attribute):
            return
        span = (f.end_lineno, f.end_col_offset - len(f.attr), f.end_col_offset)
        recv = dotted(f.value)
        if f.attr == "iterrows" and not node.args and not node.keywords:
            self.add(node, "cpu-bound.pandas-iterrows", W, span=span, subject=recv)
        if f.attr == "apply" and "axis" in kw and (_is_int(kw["axis"], 1) or _is_text(kw["axis"], "columns")):
            self.add(node, "cpu-bound.pandas-apply-rows", W, span=span, subject=recv)
        if f.attr == "map_elements":
            self.add(node, "cpu-bound.polars-map-elements", W, span=span, subject=recv)
        if f.attr == "toPandas" and not (isinstance(f.value, ast.Call) and isinstance(f.value.func, ast.Attribute)
                                         and f.value.func.attr == "limit"):     # `.limit(n).toPandas()` is bounded
            self.add(node, "memory-swell.spark-to-pandas", W, span=span, subject=recv)
        if f.attr == "to_dict" and ((node.args and _is_text(node.args[0], "records"))
                                    or ("orient" in kw and _is_text(kw["orient"], "records"))):
            self.add(node, "memory-swell.to-dict-records", I, span=span, subject=recv)
        if f.attr == "readall" and not node.args and not node.keywords \
                and not (isinstance(f.value, ast.Name) and f.value.id == "self"):
            self.add(node, "text-inflation.whole-object", I, {"call": "readall()"}, span=span, subject=recv)
        if f.attr == "read" and not node.args and not node.keywords and isinstance(f.value, ast.Subscript) \
                and _is_text(f.value.slice, "Body"):
            self.add(node, "text-inflation.whole-object", I, {"call": '["Body"].read()'}, span=span,
                     subject=dotted(f.value.value))

    def _check_thread_target(self, target: ast.AST):
        if self.facts.get("gil_state") == "disabled":
            return  # free-threaded runtime: threads do run Python code in parallel
        if not isinstance(target, ast.Name) or target.id not in self.idx.functions:
            return  # unknown callable: we don't guess what it does
        prof = classify(self.idx.functions[target.id], self.idx)
        if prof.data_loop is not None and not prof.io and not prof.native:
            self.add(target, "single-thread-stall.cpu-thread", I, {"func": target.id}, subject=target.id,
                     related=[(prof.data_loop, f"{target.id}() iterates its input in Python here")])
