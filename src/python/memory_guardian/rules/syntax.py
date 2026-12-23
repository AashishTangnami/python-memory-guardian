"""AST helpers, the counterpart of src/rust/src/syntax.rs."""
from __future__ import annotations

import ast

from .tables import (
    ITEM_WRAPPERS, ROW_READS, STORE_METHODS, STREAM_CALLS, STREAM_METHODS, WEAKREF_CALLS,
)


def qualname(node: ast.AST, imports: dict[str, str]) -> str | None:
    """Resolve `pd.read_csv` -> 'pandas.read_csv' using the file's imports."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([imports.get(node.id, node.id)] + parts[::-1])


def _is_self(n: ast.AST) -> bool:
    return isinstance(n, ast.Name) and n.id == "self"


def _is_weakref_wrapped(v: ast.AST) -> bool:
    if isinstance(v, ast.Call):
        f = v.func
        return (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)) in WEAKREF_CALLS
    return False


def _is_strish(v: ast.AST) -> bool:
    if isinstance(v, ast.Constant):
        return isinstance(v.value, str)
    if isinstance(v, ast.JoinedStr):
        return True
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "str":
        return True
    if isinstance(v, ast.BinOp) and isinstance(v.op, ast.Add):
        return _is_strish(v.left) or _is_strish(v.right)
    return False


def _is_listish(v: ast.AST) -> bool:
    return isinstance(v, (ast.List, ast.ListComp)) or (
        isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "list"
    )


def _object_dtype(v: ast.AST, imports: dict[str, str]) -> bool:
    """Only explicit object dtype is evidence; inferred input types are unknown."""
    if isinstance(v, ast.Constant):
        return v.value == "object"
    if isinstance(v, (ast.Name, ast.Attribute)):
        return qualname(v, imports) in {"object", "builtins.object"}
    if isinstance(v, ast.Dict):
        return any(_object_dtype(value, imports) for value in v.values)
    return False


def _base_name(b: ast.AST) -> str:
    return b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "")


def scope_nodes(tree):
    """Walk one lexical body, yielding nested definitions but not their bodies."""
    pending = list(reversed(tree.body if isinstance(tree.body, list) else [tree.body]))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def dotted(n: ast.AST) -> str | None:
    """`self.buf` / `cur` / `pd.read_csv` as written; None for anything else."""
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        base = dotted(n.value)
        return f"{base}.{n.attr}" if base else None
    return None


def _occurrences(scope, name: str, skip_handlers: bool = False) -> tuple[list[ast.Name], int]:
    """Loads of `name` anywhere in `scope` (nested scopes included, so closures count), and how many
    times it is bound or rebound there: assignment targets, deletes, parameters, def/class names,
    import aliases, except-as names and global/nonlocal declarations. With `skip_handlers`, a nested
    `except ... as` block is not searched; only its own name is counted."""
    loads, binds = [], 0
    pending = list(scope.body)
    while pending:
        n = pending.pop()
        if isinstance(n, ast.Name) and n.id == name:
            if isinstance(n.ctx, ast.Load):
                loads.append(n)
            else:
                binds += 1
        elif isinstance(n, ast.arg) and n.arg == name:
            binds += 1
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name:
            binds += 1
        elif isinstance(n, ast.alias) and (name == n.asname or name in n.name.split(".")):
            binds += 1      # any name in an import counts, as in the Rust server
        elif isinstance(n, ast.ImportFrom) and name in (n.module or "").split("."):
            binds += 1
        elif isinstance(n, ast.ExceptHandler) and n.name == name:
            binds += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            binds += 1
        if not (skip_handlers and isinstance(n, ast.ExceptHandler) and n.name):
            pending.extend(ast.iter_child_nodes(n))
    return loads, binds


def in_nested_scope(n: ast.AST, root: ast.AST, parents: dict) -> bool:
    """Whether `n` sits in a function, lambda or class nested inside `root`."""
    p = parents.get(n)
    while p is not None and p is not root:
        if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            return True
        p = parents.get(p)
    return False


def _rebinds(stmt: ast.AST, name: str) -> bool:
    """Whether `stmt` always gives `name` a new value that does not come from its old one."""
    if isinstance(stmt, ast.If):
        return _settles(stmt.body, name) and _settles(stmt.orelse, name)
    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        return any(_rebinds(s, name) for s in stmt.body)
    return name in _targets(stmt) and not any(dotted(x) == name for x in ast.walk(stmt.value))


def _targets(stmt: ast.AST) -> set[str]:
    """The names and attributes that an assignment statement gives a value, also by unpacking."""
    if isinstance(stmt, ast.Assign):
        targets = list(stmt.targets)
    elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        targets = [stmt.target]
    else:
        return set()
    names = set()
    while targets:
        t = targets.pop()
        if isinstance(t, (ast.Tuple, ast.List)):
            targets.extend(t.elts)
        elif name := dotted(t.value if isinstance(t, ast.Starred) else t):
            names.add(name)
    return names


def _settles(block: list, name: str) -> bool:
    """A branch after which `name` is new: it assigns it, or it does not reach the code below."""
    return any(isinstance(s, (ast.Return, ast.Raise, ast.Continue, ast.Break)) or _rebinds(s, name)
               for s in block)


def fresh_each_pass(node: ast.AugAssign, parents: dict) -> bool:
    """Whether the target of `node` gets a new value on every pass of the innermost loop: it is the
    loop variable or a part of it, or an earlier statement on the way to `node` assigns it. It then
    cannot grow from one pass to the next. An assignment in only one branch does not count."""
    name = dotted(node.target)
    base = node.target
    while isinstance(base, (ast.Attribute, ast.Subscript)):
        base = base.value
    child, p = node, parents.get(node)
    while p is not None:
        for _, block in ast.iter_fields(p):
            if name and isinstance(block, list) and child in block:
                if any(_rebinds(s, name) for s in block[:block.index(child)]):
                    return True
        if isinstance(p, (ast.For, ast.AsyncFor)) and child in p.body:
            return isinstance(base, ast.Name) and any(
                isinstance(t, ast.Name) and t.id == base.id for t in ast.walk(p.target))
        if isinstance(p, ast.While) and child in p.body:
            return False
        if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            return False
        child, p = p, parents.get(p)
    return False


def _is_wrapper(call: ast.Call) -> bool:
    """A call by a class name (`TextIOWrapper(f)`, `_Reader(f)`) or `closing(f)`: the result holds
    the handle. A function such as `json.load(f)` only reads it."""
    f = call.func
    last = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    return last in ("closing", "cls") or last.lstrip("_")[:1].isupper()


def handed_on(scope, names: set[str], parents: dict) -> bool:
    """Whether a handle bound to one of `names` is closed in `scope`, or leaves the code that opened
    it: returned, yielded, stored in an object or container, or entered by `with`. A wrapper that
    holds the handle is followed in the same way."""
    nodes = list(scope_nodes(scope))
    held, pending = set(names), list(names)
    while pending:
        name = pending.pop()
        for n in nodes:
            if isinstance(n, ast.Attribute) and n.attr == "close" and dotted(n.value) == name:
                return True     # `f.close()`, or `f.close` given to a cleanup hook
            if not (isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load)):
                continue
            value, p = n, parents.get(n)
            while True:
                if isinstance(p, ast.Call) and value is not p.func and _is_wrapper(p):
                    pass
                elif isinstance(p, ast.keyword) or isinstance(p, (ast.Tuple, ast.List, ast.Set, ast.Dict, ast.IfExp, ast.BoolOp)):
                    pass
                else:
                    break
                value, p = p, parents.get(p)
            if stored_into(n, parents) is not None or stored_into(value, parents) is not None:
                return True
            if isinstance(p, (ast.Return, ast.Yield, ast.YieldFrom, ast.withitem)):
                return True
            if isinstance(p, (ast.Assign, ast.AnnAssign)) and p.value is value:
                targets = p.targets if isinstance(p, ast.Assign) else [p.target]
                if any(isinstance(t, (ast.Attribute, ast.Subscript)) for t in targets):
                    return True
                for t in targets:
                    if isinstance(t, ast.Name) and t.id not in held:
                        held.add(t.id)
                        pending.append(t.id)
    return False


def stored_into(n: ast.AST, parents: dict) -> ast.AST | None:
    """Where the value `n` is kept: `obj.attr` for `obj.attr = n`, `obj` for `obj[key] = n` and for
    `obj.append(n)` (STORE_METHODS). `n` may be one element of a tuple or list display. None for
    any other use, and for a chained or annotated assignment."""
    value, p = n, parents.get(n)
    if isinstance(p, (ast.Tuple, ast.List)) and isinstance(p.ctx, ast.Load):
        value, p = p, parents.get(p)
    if isinstance(p, ast.Assign) and p.value is value and len(p.targets) == 1:
        target = p.targets[0]
        if isinstance(target, ast.Attribute):
            return target
        if isinstance(target, ast.Subscript):
            return target.value
    if (isinstance(p, ast.Call) and isinstance(p.func, ast.Attribute) and p.func.attr in STORE_METHODS
            and not p.keywords and len(p.args) == 1 and p.args[0] is value):
        return p.func.value
    return None


def _is_stream(e: ast.AST, names: set[str], imports: dict[str, str]) -> bool:
    """A file, CSV reader, query result or the rows of a frame, or a name bound to one. A name such
    as `cursor` or `reader` counts too, because it often comes in as a parameter."""
    if isinstance(e, ast.Await):
        e = e.value
    if isinstance(e, ast.BoolOp):
        return any(_is_stream(v, names, imports) for v in e.values)
    if isinstance(e, (ast.ListComp, ast.GeneratorExp)):
        return _is_stream(e.generators[0].iter, names, imports)
    if isinstance(e, (ast.Name, ast.Attribute)):
        last = e.id if isinstance(e, ast.Name) else e.attr
        return (dotted(e) in names or qualname(e, imports) == "sys.stdin"
                or last.split("_")[-1] in ("cursor", "cur", "reader"))
    if not isinstance(e, ast.Call):
        return False
    called = qualname(e.func, imports)
    if called in STREAM_CALLS:
        return True
    if called in ITEM_WRAPPERS:
        return any(_is_stream(a, names, imports) for a in e.args)
    f = e.func
    if not isinstance(f, ast.Attribute):
        return False
    if f.attr in ("split", "splitlines"):
        v = f.value
        return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
                and v.func.attr in ("read", "read_text"))
    if f.attr == "to_dict":
        return bool(e.args) and isinstance(e.args[0], ast.Constant) and e.args[0].value == "records"
    if called == "pandas.read_csv":
        return any(k.arg == "chunksize" for k in e.keywords)
    return f.attr in STREAM_METHODS


def _reads_a_row(e: ast.AST) -> bool:
    """`cur.fetchone()` / `f.readline()`, awaited or not, on an object that the program holds."""
    if isinstance(e, ast.NamedExpr):
        e = e.value
    if isinstance(e, ast.Await):
        e = e.value
    return (isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in ROW_READS
            and dotted(e.func.value) is not None)


def _row_loop(loop: ast.While) -> bool:
    """A `while` that reads one row or batch on each pass: in its condition, or assigned in its body."""
    return any(_reads_a_row(x) for x in ast.walk(loop.test)) or any(
        isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None and _reads_a_row(s.value)
        for s in loop.body)


def _restarted(loop: ast.AST) -> set[str]:
    """The lists that are new or emptied inside `loop`, so they do not grow with its items."""
    names, pending = set(), list(loop.body)
    while pending:
        x = pending.pop()
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue        # a name assigned in there is another variable
        if fresh := _targets(x):
            names |= fresh - {dotted(v) for v in ast.walk(x.value)}
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "clear":
            names.add(dotted(x.func.value))
        pending.extend(ast.iter_child_nodes(x))
    return names


def _starts_again(loop: ast.AST, target: ast.AST, cache: dict) -> bool:
    """Whether the list `target` is new or emptied inside `loop`."""
    base = target
    while isinstance(base, (ast.Attribute, ast.Subscript)):
        base = base.value
    if (isinstance(loop, (ast.For, ast.AsyncFor)) and isinstance(base, ast.Name)
            and any(isinstance(t, ast.Name) and t.id == base.id for t in ast.walk(loop.target))):
        return True
    name = dotted(target)
    return name is not None and name in once(cache, _restarted, loop)


def once(cache: dict, compute, node: ast.AST, *rest):
    """`compute(node, *rest)`, worked out one time for each node: a rule asks the same about a whole
    scope or loop at each of its findings, and scanning it every time is slow in a long function."""
    key = (compute, node)
    if key not in cache:
        cache[key] = compute(node, *rest)
    return cache[key]


def nested_names(scope) -> tuple[set[str], set[str]]:
    """The names used in the functions and lambdas nested in the function `scope`, and in any scope
    nested in it, which adds classes and comprehensions. A decorator belongs to the scope around it."""
    in_functions, in_any = set(), set()
    pending = [(n, False, False) for n in scope.body]
    while pending:
        n, function, nested = pending.pop()
        if isinstance(n, ast.Name):
            if function:
                in_functions.add(n.id)
            if nested:
                in_any.add(n.id)
        decorators = getattr(n, "decorator_list", [])
        pending.extend((d, function, nested) for d in decorators)
        function = function or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        nested = nested or function or isinstance(
            n, (ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
        pending.extend((c, function, nested) for c in ast.iter_child_nodes(n) if c not in decorators)
    return in_functions, in_any


def _stream_names(scope, imports: dict[str, str]) -> set[str]:
    """The names that `scope` binds to a stream."""
    names: set[str] = set()
    for n in scope_nodes(scope):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if len(targets) == 1 and isinstance(targets[0], ast.Name) and _is_stream(n.value, names, imports):
                names.add(targets[0].id)
        elif isinstance(n, ast.withitem) and isinstance(n.optional_vars, ast.Name):
            if _is_stream(n.context_expr, names, imports):
                names.add(n.optional_vars.id)
    return names


def in_stream_loop(node: ast.Call, parents: dict, imports: dict[str, str], cache: dict) -> bool:
    """Whether the list of the `append` call `node` grows with a stream: a loop around it, in the
    same function, takes its items from one, and the list is not started again inside that loop."""
    loops, child, p = [], node, parents.get(node)
    while p is not None and not isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        if isinstance(p, (ast.For, ast.AsyncFor, ast.While)) and child in p.body:
            loops.append(p)
        child, p = p, parents.get(p)
    loops = [loop for loop in loops if not _starts_again(loop, node.func.value, cache)]
    if not loops:
        return False
    if any(isinstance(loop, ast.While) and once(cache, _row_loop, loop) for loop in loops):
        return True
    names = once(cache, _stream_names, p if p is not None else child, imports)
    return any(_is_stream(loop.iter, names, imports) for loop in loops if not isinstance(loop, ast.While))
