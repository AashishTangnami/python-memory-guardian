"""Whether the text of a query shows that its result is small, the counterpart of src/rust/src/sql.rs.

Only the text is read. A query that cannot be read, for example one that comes in as a parameter,
is not taken to be bounded."""
from __future__ import annotations

import ast

from .syntax import _occurrences, dotted, once, scope_nodes

CATALOGS = ("sqlite_master", "sqlite_schema", "information_schema", "pg_catalog")
AGGREGATES = ("count", "min", "max", "sum", "avg", "total")
ONE_ROW = ("select sqlite_version()", "select version()")
SAME_TEXT = {"format", "strip", "lstrip", "rstrip"}     # methods that keep the literal text
WRAPPERS = {"text", "dedent", "textwrap.dedent", "sqlalchemy.text"}
EXECUTES = {"execute", "executemany"}
OTHER_RESULTS = {"callproc", "nextset", "executescript"}   # they change what fetchall() returns


def _is_value(word: str) -> bool:
    """What may follow LIMIT: a number or a parameter."""
    return word.isdigit() or word in ("?", "%s", "{}") or word[:1] in (":", "$")


def bounded_query(text: str) -> bool:
    lines = [line.split("--")[0] for line in text.lower().split("\n")]
    query = " ".join(" ".join(lines).split()).rstrip("; ")
    if query.startswith("pragma ") or query in ONE_ROW or _from_catalog(query):
        return True
    _, limit, rest = query.rpartition(" limit ")
    if limit:
        words = rest.replace(",", " , ").split()
        if (len(words) == 1 or len(words) == 3 and words[1] in (",", "offset")) \
                and _is_value(words[0]) and _is_value(words[-1]):
            return True
    return _one_row(query)


def _from_catalog(query: str) -> bool:
    """Whether the table of the query itself, not of a filter in it, is a schema table."""
    if not query.startswith("select ") or " union " in query:
        return False
    depth, words = 0, query.split(" ")
    for i, word in enumerate(words[:-1]):
        if word == "from" and depth == 0:
            table = words[i + 1].strip("();,").split(".")
            return any(part.strip('"`[]') in CATALOGS for part in table)
        depth += word.count("(") - word.count(")")
    return False


def _one_row(query: str) -> bool:
    """`select count(*), max(a) from t`: aggregates only, so one row."""
    if not query.startswith("select ") or any(
            word in query for word in (" group by ", " union ", " over ", " over(")):
        return False
    selected = query[len("select "):].partition(" from ")[0]
    while selected:
        name, paren, rest = selected.partition("(")
        argument, close, rest = rest.partition(")")
        if not (paren and close and name.strip() in AGGREGATES) or "," in argument or "(" in argument:
            return False
        rest = rest.strip()
        if rest.startswith("as "):
            _, comma, after = rest.partition(",")
            rest = comma + after
        if not rest:
            return True
        if not rest.startswith(","):
            return False
        selected = rest[1:].strip()
    return False


def _text(e: ast.AST, scopes: list, imports: dict[str, str], seen: set[str], cache: dict) -> str | None:
    """The literal text of a query, with `{}` for each part that is not known. None without any."""
    if isinstance(e, ast.Constant):
        return e.value if isinstance(e.value, str) else None
    if isinstance(e, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in e.values)
    if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Mod)):
        left = _text(e.left, scopes, imports, seen, cache)
        if isinstance(e.op, ast.Mod):
            return left
        right = _text(e.right, scopes, imports, seen, cache)
        if left is None and right is None:
            return None
        return ("{}" if left is None else left) + ("{}" if right is None else right)
    if isinstance(e, ast.Call):
        f = e.func
        if isinstance(f, ast.Attribute) and f.attr in SAME_TEXT:
            return _text(f.value, scopes, imports, seen, cache)
        name = dotted(f)
        if name and ".".join([imports.get(name.split(".")[0], name.split(".")[0])] + name.split(".")[1:]) \
                in WRAPPERS and e.args:
            return _text(e.args[0], scopes, imports, seen, cache)
        return None
    if isinstance(e, ast.Name) and e.id not in seen:
        # Only a name with one value: a second one, or `+=`, may change what the query returns.
        for scope in scopes:
            key = (_assigned, scope, e.id)
            if key not in cache:
                cache[key] = _assigned(scope, e.id)
            binds, values = cache[key]
            if not binds:
                continue
            if binds != 1 or len(values) != 1:
                return None
            return _text(values[0], scopes, imports, seen | {e.id}, cache)
    return None


def _assigned(scope, name: str) -> tuple[int, list]:
    """How often `scope` binds `name`, and the values of its plain assignments."""
    binds = _occurrences(scope, name)[1]
    return binds, [n.value for n in scope_nodes(scope)
                   if isinstance(n, ast.Assign) and len(n.targets) == 1
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name] if binds else []


def _executed(call: ast.AST) -> ast.expr | None:
    """The query of `x.execute(query)`."""
    if isinstance(call, ast.Await):
        call = call.value
    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr in EXECUTES and call.args):
        return call.args[0]
    return None


def bounded_fetch(node: ast.Call, parents: dict, imports: dict[str, str], cache: dict) -> bool:
    """Whether every query that `node` (`x.fetchall()`) can return the rows of is bounded: the
    query of `execute(..).fetchall()`, or of every earlier `execute` on the same object, or of any in a
    loop around both. False when something else may have given the object its rows."""
    scope = node
    here = loop_end = (node.lineno, node.col_offset)
    while scope in parents and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope = parents[scope]
        if isinstance(scope, (ast.For, ast.AsyncFor, ast.While)):
            loop_end = max(loop_end, (scope.end_lineno, scope.end_col_offset))
    scopes = [scope]
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        module = scope
        while module in parents:
            module = parents[module]
        scopes.append(module)

    def bounded(query) -> bool:
        if (_text, query) not in cache:
            text = _text(query, scopes, imports, set(), cache)
            cache[_text, query] = text is not None and bounded_query(text)
        return cache[_text, query]

    direct = _executed(node.func.value)
    if direct is not None:
        return bounded(direct)
    last, handed, found = (0, 0), [], False
    for at, given, query in once(cache, _events, scope, parents).get(dotted(node.func.value), ()):
        if at >= loop_end:
            continue
        if given:
            handed.append(at)
        elif query is None or not bounded(query):
            return False
        else:
            last, found = max(last, at), True
    return found and not any(last < at < here for at in handed)


def _events(scope, parents: dict) -> dict[str, list]:
    """What happens in `scope` to each object that may hold rows: (position, handed on, query). An
    object that is handed to a call may come back with other rows. A query of None is one that cannot
    be read, or a value that the object gets from somewhere else."""
    events: dict[str, list] = {}

    def event(obj: ast.AST, at: tuple, given: bool, query=None) -> None:
        name = dotted(obj)
        if name is not None:
            events.setdefault(name, []).append((at, given, query))

    for n in scope_nodes(scope):
        if isinstance(n, ast.Call):
            at = (n.lineno, n.col_offset)
            if isinstance(n.func, ast.Attribute):
                if n.func.attr in EXECUTES:
                    event(n.func.value, at, False, n.args[0] if n.args else None)
                elif n.func.attr in OTHER_RESULTS:
                    event(n.func.value, at, True)
            for a in [*n.args, *(k.value for k in n.keywords)]:
                event(a, at, True)
        elif isinstance(n, (ast.Name, ast.Attribute)) and not isinstance(n.ctx, ast.Load):
            owner, value = parents[n], None
            if isinstance(owner, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                value = owner.value
            elif isinstance(owner, ast.withitem):
                value = owner.context_expr
            if isinstance(value, ast.Await):
                value = value.value
            if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                    and value.func.attr == "cursor"):       # a new cursor has no rows yet
                event(n, (n.lineno, n.col_offset), False, _executed(value))
    return events
