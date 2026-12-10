"""memory-swell.module-growth, the counterpart of src/rust/src/module_growth.rs.

A module-level name bound once to an empty list, dict, set, OrderedDict, deque or defaultdict, that a
function adds to (append, add, update, extend, setdefault, insert, or `name[key] = value`) while
nothing in the file takes from it (pop, popitem, clear, remove, discard, `del name[key]`, or a
function that declares it `global` and rebinds it). In a long-running process such a container keeps
every item for the life of the process. The finding sits on the empty container, and its related
location is the first place a function adds to it.
"""
from __future__ import annotations

import ast

from lsprotocol import types as lsp

from .index import bound_names
from .syntax import qualname, scope_nodes
from .tables import EMPTY_CONTAINER_CALLS, GROW_METHODS, SHRINK_METHODS
from .visitor import Finding

I = lsp.DiagnosticSeverity.Information


def _empty_container(value: ast.AST, imports: dict[str, str]) -> bool:
    if isinstance(value, ast.List):
        return not value.elts
    if isinstance(value, ast.Dict):
        return not value.keys
    if not isinstance(value, ast.Call) or value.keywords or any(isinstance(a, ast.Starred) for a in value.args):
        return False
    name = qualname(value.func, imports)
    if name == "collections.defaultdict":
        return len(value.args) <= 1      # the factory only; initial items would be a second argument
    return name in EMPTY_CONTAINER_CALLS and not value.args


def _module_bindings(tree: ast.Module) -> tuple[dict[str, ast.AST], set[str]]:
    """The empty containers bound at module level, and the names bound there more than once."""
    seen: dict[str, int] = {}
    containers: dict[str, ast.AST] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name, value = stmt.targets[0].id, stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
            name, value = stmt.target.id, stmt.value
        else:
            continue
        seen[name] = seen.get(name, 0) + 1
        containers.setdefault(name, value)
    return containers, {name for name, count in seen.items() if count > 1}


def _stored_subscript(n: ast.AST, parent: ast.AST | None) -> bool:
    return isinstance(n, ast.Subscript) and (
        (isinstance(parent, ast.Assign) and n in parent.targets)
        or (isinstance(parent, (ast.AugAssign, ast.AnnAssign)) and parent.target is n))


def _module_growth(tree: ast.Module, imports: dict[str, str], parents: dict) -> list[Finding]:
    containers, rebound = _module_bindings(tree)
    names = {name: value for name, value in containers.items()
             if name not in rebound and _empty_container(value, imports)}
    if not names:
        return []

    shrunk: set[str] = set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in SHRINK_METHODS
                and isinstance(n.func.value, ast.Name)):
            shrunk.add(n.func.value.id)
        elif isinstance(n, ast.Delete):
            shrunk.update(t.value.id for t in n.targets
                          if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name))

    grown: dict[str, tuple[ast.AST, str]] = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        local = bound_names(fn)
        body = list(scope_nodes(fn))
        declared = {name for n in body if isinstance(n, ast.Global) for name in n.names}
        for n in body:     # a function that rebinds the global (`global X; X = []`) can empty it
            targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            shrunk.update(t.id for t in targets if isinstance(t, ast.Name) and t.id in declared)
        for n in body:
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in GROW_METHODS \
                    and isinstance(n.func.value, ast.Name):
                name, site = n.func.value.id, n
            elif _stored_subscript(n, parents.get(n)) and isinstance(n.value, ast.Name):
                name, site = n.value.id, n
            else:
                continue
            if name not in names or name in local:
                continue
            first = grown.get(name)
            if first is None or (site.lineno, site.col_offset) < (first[0].lineno, first[0].col_offset):
                grown[name] = (site, fn.name)

    out = []
    for name, (site, func) in grown.items():
        if name in shrunk:
            continue
        out.append(Finding(names[name], "memory-swell.module-growth", I, {"name": name}, subject=name,
                           related=[(site, f"`{name}` grows here, in {func}()")]))
    return out
