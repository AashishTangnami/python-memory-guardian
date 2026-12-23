"""Memory swell: a list used once, the counterpart of src/rust/src/list_once.rs."""
from __future__ import annotations

import ast
from bisect import bisect_left

from .model import Finding, Severity
from .syntax import _occurrences, dotted, once, scope_nodes
from .tables import AGGREGATORS, GROW_METHODS, SHRINK_METHODS


ITERATING_CALLS = AGGREGATORS | {"iter", "enumerate", "zip"}
CHANGING_METHODS = GROW_METHODS | SHRINK_METHODS | {
    "sort", "reverse", "close", "execute", "executemany", "difference_update", "intersection_update",
    "symmetric_difference_update"}
# A comprehension that calls one of these starts all its work at once; a generator would start one at a time.
STARTS_WORK = {"submit", "create_task", "ensure_future", "start", "apply_async", "run_coroutine_threadsafe",
               "Thread", "Process"}
# Calls that change nothing that a list could be built from.
READ_ONLY_CALLS = AGGREGATORS | {"print", "len", "str", "repr", "int", "float", "bool", "iter", "enumerate",
                                 "zip", "isinstance", "format", "sorted", "set", "frozenset", "tuple"}
# Calls whose result is read from where nothing else in the program writes.
OWN_SOURCES = {"range", "open", "io.open", "csv.reader", "csv.DictReader"}
OPENERS = {"open", "io.open"}


def _direct_iteration(n: ast.AST, parents: dict) -> str | None:
    """How a load only iterates its value once: a for loop, a comprehension, or an iterating builtin."""
    p = parents.get(n)
    if isinstance(p, (ast.For, ast.AsyncFor)) and p.iter is n:
        return "a for loop"
    if isinstance(p, ast.comprehension) and p.iter is n:
        return "a comprehension"
    if (isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id in ITERATING_CALLS
            and any(x is n for x in p.args)):
        return f"{p.func.id}()"
    return None


def _read_again(load: ast.AST, start: ast.AST | None, parents: dict) -> bool:
    """Whether `load` can run more than once for one run of `start` (the assignment that builds the
    list; None for a parameter): it sits in a loop, or in a part of a comprehension that runs for
    each item, and `start` is not inside that same loop. A generator would be empty the second time."""
    around = set()
    while start is not None:
        around.add(start)
        start = parents.get(start)
    child, p = load, parents.get(load)
    while p is not None and p not in around:
        if isinstance(p, (ast.For, ast.AsyncFor)) and child in p.body:
            return True
        if isinstance(p, ast.While) and (child is p.test or child in p.body):
            return True
        if isinstance(p, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and child is not p.generators[0]:
            return True
        if isinstance(p, ast.comprehension):
            # Only the first iterable of a comprehension is evaluated once.
            if child is not p.iter or p is not parents[p].generators[0]:
                return True
        child, p = p, parents.get(p)
    return False


def _in_order(scope) -> tuple[list[tuple[int, int]], list[ast.AST]]:
    """The nodes of `scope` that have a position, sorted by it, and those positions."""
    nodes = sorted((x for x in scope_nodes(scope) if hasattr(x, "lineno")),
                   key=lambda x: (x.lineno, x.col_offset))
    return [(x.lineno, x.col_offset) for x in nodes], nodes


def _source_changes(scope, node: ast.Assign, load: ast.AST, parents: dict, independent: bool,
                    cache: dict) -> bool:
    """Whether something between the assignment and the end of the statement that reads the list may
    change what the list is built from. A generator builds each item later, so it would see that."""
    own = {t.id for c in ast.walk(node.value) if isinstance(c, ast.comprehension)
           for t in ast.walk(c.target) if isinstance(t, ast.Name)}
    sources = {dotted(x) for x in ast.walk(node.value)
               if isinstance(x, (ast.Name, ast.Attribute)) and isinstance(x.ctx, ast.Load)} - own - {None}
    stmt = load
    while not isinstance(stmt, ast.stmt):
        stmt = parents[stmt]
    first = (node.end_lineno, node.end_col_offset)
    last = (stmt.end_lineno, stmt.end_col_offset)
    positions, nodes = once(cache, _in_order, scope)
    for x in nodes[bisect_left(positions, first):bisect_left(positions, last)]:
        changed = None
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in CHANGING_METHODS:
            changed = x.func.value
        elif isinstance(x, ast.Subscript) and not isinstance(x.ctx, ast.Load):
            changed = x.value
        elif isinstance(x, (ast.Name, ast.Attribute)) and not isinstance(x.ctx, ast.Load):
            changed = x
        if changed is not None and dotted(changed) in sources:
            return True
        if independent:
            if isinstance(x, ast.Call) and dotted(x.func) in OPENERS:
                return True     # the file may be written again
        elif isinstance(x, (ast.Await, ast.Yield, ast.YieldFrom)) or (
                isinstance(x, ast.Call) and not (isinstance(x.func, ast.Name) and x.func.id in READ_ONLY_CALLS)):
            return True         # other code runs, and it may change the source
    return False


def _calls_something(value: ast.AST) -> bool:
    return any(isinstance(x, ast.Call) and not (isinstance(x.func, ast.Name) and x.func.id in READ_ONLY_CALLS)
               for x in ast.walk(value))


def _own_source(e: ast.AST, generators: set[str], names: set[str]) -> bool:
    """`range(..)`, a file, a CSV reader or a generator function of this file, or a name bound to one."""
    if isinstance(e, ast.Name):
        return e.id in names
    return isinstance(e, ast.Call) and (dotted(e.func) in OWN_SOURCES or dotted(e.func) in generators)


def _own_names(scope, generators: set[str]) -> set[str]:
    """The names that `scope` binds to such a source."""
    names = set()
    for n in scope_nodes(scope):
        if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and _own_source(n.value, generators, names)):
            names.add(n.targets[0].id)
        elif (isinstance(n, ast.withitem) and isinstance(n.optional_vars, ast.Name)
                and _own_source(n.context_expr, generators, names)):
            names.add(n.optional_vars.id)
    return names


def _independent(value: ast.expr, generators: set[str], names: set[str]) -> bool:
    """A list that gets the same items whether it is built at once or item by item, whatever the
    code around it does: it reads its own source and its element and filters call nothing."""
    if isinstance(value, ast.Call):
        value = value.args[0]
    if isinstance(value, (ast.ListComp, ast.GeneratorExp)):
        g = value.generators[0]
        return (len(value.generators) == 1 and _own_source(g.iter, generators, names)
                and not any(_calls_something(x) for x in [value.elt, *g.ifs]))
    return _own_source(value, generators, names)


def _eager_only(value: ast.expr) -> bool:
    """A list that a generator cannot stand in for: it awaits, or it starts work."""
    for x in ast.walk(value):
        if isinstance(x, ast.Await) or (isinstance(x, ast.comprehension) and x.is_async):
            return True
        if isinstance(x, ast.Call):
            f = x.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)) in STARTS_WORK:
                return True
    return False


def _read_in_same_block(node: ast.Assign, load: ast.AST, parents: dict) -> bool:
    """Whether the load is in the block of the assignment, or in a block inside it. A list built in
    `with`, `try` or a branch and read after it needs what that block gives."""
    block = next((b for _, b in ast.iter_fields(parents[node]) if isinstance(b, list) and node in b), [])
    while load is not None:
        if load in block:
            return True
        load = parents.get(load)
    return False


def _single_use(n: ast.Name, parents: dict, funcs: dict) -> str | None:
    """A direct iteration, or a positional argument to a module-level function of this file whose
    parameter is itself only iterated once."""
    use = _direct_iteration(n, parents)
    if use:
        return use
    p = parents.get(n)
    if not (isinstance(p, ast.Call) and isinstance(p.func, ast.Name) and p.func.id in funcs):
        return None
    if any(isinstance(x, ast.Starred) for x in p.args):
        return None
    i = next((k for k, x in enumerate(p.args) if x is n), None)
    fn = funcs[p.func.id]
    params = fn.args.posonlyargs + fn.args.args
    if i is None or i >= len(params):
        return None
    loads, binds = _occurrences(fn, params[i].arg)
    if (binds == 0 and len(loads) == 1 and _direct_iteration(loads[0], parents)
            and not _read_again(loads[0], None, parents)):
        return f"{p.func.id}(), which only iterates it"
    return None


def _list_once(tree: ast.Module, parents: dict) -> list[Finding]:
    """`name = list(x)` or `name = [comprehension]`, then `name` used exactly once, only to iterate it.
    The whole list is built and held although each item is needed once: pass a generator instead.
    Not reported when the list is used again, indexed, sliced, measured with len(), or rebound."""
    funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    scopes = [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    generators = {name for name, fn in funcs.items()
                  if any(isinstance(x, (ast.Yield, ast.YieldFrom)) for x in scope_nodes(fn))}
    out = []
    cache = {}
    for scope in scopes:
        nodes = list(scope_nodes(scope))
        here = set(nodes)
        for node in nodes:
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                continue
            v = node.value
            if isinstance(v, ast.ListComp):
                call = "a list comprehension"
            elif (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "list"
                  and len(v.args) == 1 and not v.keywords and not isinstance(v.args[0], ast.Starred)):
                call = "list(...)"
            else:
                continue
            name = node.targets[0].id
            loads, binds = _occurrences(scope, name)
            if binds != 1 or len(loads) != 1:
                continue
            load = loads[0]
            if (load.lineno, load.col_offset) <= (node.lineno, node.col_offset):
                continue
            if load not in here:
                continue        # used inside a nested function, which may run many times
            if _eager_only(v) or not _read_in_same_block(node, load, parents):
                continue
            reader = parents.get(load)
            if (isinstance(reader, ast.Call) and dotted(reader.func) in ("all", "any")
                    and _calls_something(v)):
                continue        # they stop early, so a generator would not make every call
            if _read_again(load, node, parents) or _source_changes(
                    scope, node, load, parents,
                    _independent(v, generators, once(cache, _own_names, scope, generators)), cache):
                continue
            use = _single_use(load, parents, funcs)
            if use:
                out.append(Finding(v, "memory-swell.list-once", Severity.Information,
                                   {"name": name, "call": call, "use": use}, subject=name))
    return out
