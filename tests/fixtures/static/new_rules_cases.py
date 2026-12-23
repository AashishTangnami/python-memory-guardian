"""Regression cases for high-confidence memory and resource diagnostics."""
import asyncio
import copy as cp
import io
import weakref
from pathlib import Path
import re as regex


def copies(rows):
    for row in rows:
        cp.deepcopy(row)  # expect: memory-swell.deepcopy-loop
    cp.deepcopy(rows)


def patterns(rows):
    for row in rows:
        regex.compile(r"\w+")  # expect: memory-swell.recompile-loop
        regex.match(r"\w+", row)  # cached by the re module
        regex.compile(row)  # dynamic pattern may need compilation here


async def tasks(rows):
    for row in rows:
        asyncio.create_task(work(row))  # expect: task-retention.asyncio-task
        task = asyncio.create_task(work(row))
        await task
    async with asyncio.TaskGroup() as group:
        group.create_task(work(1))


async def work(value):
    return value


def files():
    f = open("data.txt")  # expect: resource-leak.file-handle
    g = open("other.txt")
    g.close()
    with open("safe.txt") as h:
        h.read()
    Path("path.txt").open()  # expect: resource-leak.file-handle
    with Path("safe_path.txt").open() as h:
        h.read()
    io.open("legacy.txt")  # expect: resource-leak.file-handle
    open("read-once.txt").read()  # expect: resource-leak.file-handle


def transferred():
    return open("owned-by-caller.txt")


def handed_off(consumer):
    consumer(open("owned-by-consumer.txt"))


def ordinary_growth(rows):
    grouped = {}
    values = []
    for row in rows:
        grouped.setdefault(row, []).append(row)
        values.extend(row)


def avoidable_growth(rows):
    grouped = {}
    values = []
    for row in rows:
        grouped.setdefault(row, [])  # expect: memory-swell.setdefault-loop
        values.extend([item for item in row])  # expect: memory-swell.list-extend-loop


class Finalizer:
    def __del__(self):
        pass


class FinalizerWithBackPointer:  # expect: gc-cycle-risk
    def __init__(self, parent):
        self.parent = parent

    def __del__(self):
        pass


class WeakFinalizer:
    def __init__(self, parent):
        self.parent = weakref.ref(parent)

    def __del__(self):
        pass


# Unbounded functools caches created by a call rather than a decorator.
import functools
from functools import cache as memo, lru_cache


def _source(x):
    return x


called_cache = functools.cache(_source)  # expect: memory-swell.unbounded-cache
aliased_cache = memo(_source)  # expect: memory-swell.unbounded-cache
applied_keyword = lru_cache(maxsize=None)(_source)  # expect: memory-swell.unbounded-cache
applied_positional = functools.lru_cache(None)(_source)  # expect: memory-swell.unbounded-cache
unbounded_factory = functools.lru_cache(maxsize=None)  # expect: memory-swell.unbounded-cache
default_bound = lru_cache(_source)
explicit_bound = lru_cache(maxsize=128)(_source)
empty_bound = lru_cache()(_source)


class InstanceCache:
    def __init__(self):
        self.lookup = lru_cache(maxsize=None)(self._lookup)  # expect: memory-swell.unbounded-cache

    def _lookup(self, key):
        return key


@functools.lru_cache(maxsize=None)  # expect: memory-swell.unbounded-cache
def decorated(x):
    return x


def shadowed():
    def memo(f):
        return f
    return memo(_source)


# An exception stored beyond its handler keeps its traceback, frames and their locals alive.
import traceback


class Collector:
    def __init__(self):
        self.errors = []
        self.by_key = {}
        self.last_error = None

    def keep(self, key):
        try:
            work(key)
        except ValueError as exc:
            self.last_error = exc  # expect: frame-retention.stored-exception
            self.errors.append(exc)  # expect: frame-retention.stored-exception
            self.by_key[key] = exc  # expect: frame-retention.stored-exception
            self.errors.append((key, exc))  # expect: frame-retention.stored-exception
            self.last_error = key, (exc)  # expect: frame-retention.stored-exception
            (self.last_error) = exc  # expect: frame-retention.stored-exception
            self.errors.append(  # a comment between the call and its argument
                exc)  # expect: frame-retention.stored-exception
        except (KeyError, OSError) as exc:
            self.last_error = str(exc)
            self.errors.append(repr(exc))
            self.by_key[key] = traceback.format_exc()
            self.last_error = exc.with_traceback(None)
            last = exc
            raise RuntimeError(key) from last

    def outside_the_rule(self, key, pending, future):
        try:
            work(key)
        except ValueError as exc:
            self.last_error = self.first_error = exc
            self.typed: Exception = exc
            self.errors.extend([exc])
            self.errors.append(exc, *key)
            pending.put(exc)
            future.set_exception(exc)
            self.callbacks.append(lambda: self.errors.append(exc))  # noqa: F821  (Python unbinds `exc` after the handler)
        except Exception:
            self.errors.append(key)

    def rebound(self, key):
        try:
            work(key)
        except ValueError as exc:
            exc = str(exc)
            self.errors.append(exc)

    def nested_handlers(self, key):
        try:
            work(key)
        except ValueError as outer:
            try:
                work(key)
            except KeyError as inner:
                self.errors.append(outer)
                self.last_error = inner  # expect: frame-retention.stored-exception
            except OSError:
                self.errors.append(outer)  # expect: frame-retention.stored-exception
            self.last_error = outer  # expect: frame-retention.stored-exception
        except OSError as same:
            try:
                work(key)
            except KeyError as same:
                self.last_error = same  # expect: frame-retention.stored-exception
            self.errors.append(same)


FAILED = {}
try:
    work(0)
except RuntimeError as startup_error:
    FAILED["startup"] = startup_error  # expect: frame-retention.stored-exception


# Queues created without a size limit.
import multiprocessing
import queue
from queue import Queue, SimpleQueue

LIMIT = 100
OPTIONS = {"maxsize": LIMIT}

jobs = queue.Queue()  # expect: memory-swell.unbounded-queue
results = Queue(maxsize=0)  # expect: memory-swell.unbounded-queue
events = asyncio.Queue(0)  # expect: memory-swell.unbounded-queue
shared = multiprocessing.Queue()  # expect: memory-swell.unbounded-queue
ordered = queue.PriorityQueue(maxsize=0x0)  # expect: memory-swell.unbounded-queue
stacked: queue.LifoQueue = (queue.LifoQueue())  # expect: memory-swell.unbounded-queue
bounded = queue.Queue(maxsize=100)
bounded_positional = Queue(100)
sized_by_name = Queue(maxsize=LIMIT)
sized_by_options = Queue(**OPTIONS)
sized_by_args = Queue(*[LIMIT])
negative_size = Queue(-1)
unbounded_by_design = SimpleQueue()


def shadowed_queue():
    def Queue():
        return []
    return Queue()


# The fork start method chosen by name.
METHOD = "fork"

multiprocessing.set_start_method("fork")  # expect: memory-swell.fork-start-method
fork_context = multiprocessing.get_context(method='fork')  # expect: memory-swell.fork-start-method
multiprocessing.set_start_method("fork", force=True)  # expect: memory-swell.fork-start-method
multiprocessing.get_context("fo" "rk")  # expect: memory-swell.fork-start-method
multiprocessing.set_start_method("spawn")
multiprocessing.get_context("forkserver")
multiprocessing.get_context()
multiprocessing.get_context(METHOD)
multiprocessing.get_context(f"fork")
multiprocessing.get_context(b"fork")
multiprocessing.set_start_method(*["fork"])


# A DataFrame or array rebuilt from itself on every iteration.
import numpy as np
import pandas as pd


def grow_frame(chunks):
    frame = pd.DataFrame()
    for chunk in chunks:
        frame = pd.concat([frame, chunk], ignore_index=True)  # expect: memory-swell.concat-loop
    return frame


def grow_arrays(rows, state):
    values = np.empty(0)
    for row in rows:
        values = np.append(values, row)  # expect: memory-swell.concat-loop
        state.matrix = np.vstack((state.matrix, row))  # expect: memory-swell.concat-loop
        values = (np.concatenate([row, (values)]))  # expect: memory-swell.concat-loop
        (values) = np.hstack([values, row])  # expect: memory-swell.concat-loop
    return values


def build_once(chunks, stacked, joined):
    parts = []
    second = None
    for chunk in chunks:
        parts.append(chunk)
        pair = pd.concat([chunk, chunk])
        other = np.append(parts, chunk)
        np.concatenate([parts, chunk])
        first = second = np.hstack([second, chunk])
        stacked: np.ndarray = np.vstack([stacked, chunk])
        joined = np.concatenate(joined)
    whole = pd.concat(parts)
    whole = pd.concat([whole, whole])
    return whole, pair, other, first, joined


# A string that starts again on each pass of the loop does not grow with the loop.

def fresh_on_each_pass(columns):
    for column in columns:
        sql = column.name
        if column.desc:
            sql += " DESC"
        yield sql


def fresh_in_a_branch(settings, doc):
    for old in settings:
        if old:
            message = f"{old} was removed"
            if doc:
                message += f", see {doc}"
            print(message)


def loop_variable_as_target(lines):
    for line in lines:
        line += "\n"
        print(line)


def reset_only_sometimes(items):
    out = ""
    for item in items:
        if item is None:
            out = ""
        out += str(item)  # expect: text-inflation.concat
    return out


def carried_over(items):
    out = ""
    for item in items:
        out = out.strip()
        out += str(item)  # expect: text-inflation.concat
    return out


# A handle that is returned, stored, closed or given to a wrapper that lives on is not left open here.

def returned_later(path):
    f = open(path, "rb")
    return path, f, "text/plain"


class Sink:
    def devnull(self):
        if self._devnull is None:
            self._devnull = open("/dev/null", "w+")
        return self._devnull


def closed_in_finally(path, stdin):
    should_close = path != "-"
    fp = Path(path).open("rb") if should_close else stdin
    try:
        print(fp.read())
    finally:
        if should_close:
            fp.close()


def wrapped_and_returned(path):
    handle = io.open(path, "rb")
    reader = _Reader(handle, close_handle=True)
    reader = io.TextIOWrapper(reader)
    return reader


def stored_in_a_list(path, files):
    f = open(path)
    files.append(f)


def closed_by_with_later(path):
    f = open(path)
    with f:
        return f.read()


def close_registered(path):
    f = open(path)
    atexit.register(f.close)


def parsed_but_not_closed(path):
    f = open(path)  # expect: resource-leak.file-handle
    data = json.load(f)
    return data


def read_and_returned(path):
    f = open(path)  # expect: resource-leak.file-handle
    return f.read()


def text_stored_not_the_handle(path, cache, box):
    data = open(path).read()  # expect: resource-leak.file-handle
    cache["x"] = open(path).read()  # expect: resource-leak.file-handle
    box.text = open(path).read()  # expect: resource-leak.file-handle
    return data


def passed_by_keyword(path, quiet):
    Popen(stdout=open(path) if quiet else None)  # expect: resource-leak.file-handle
    Popen(stderr=quiet or open(path))  # expect: resource-leak.file-handle
    Reader(source=open(path))


def annotated_store(self, path):
    f = open(path)
    self.f: IO = f


def built_by_the_class(cls, path):
    f = open(path)
    return cls(f, path)


def set_in_every_branch(items):
    for item in items:
        if item:
            label = "a"
        else:
            label = "b"
        label += "c"
        print(label)


def part_of_the_loop_variable(rows):
    for row in rows:
        row.text += "\n"
        row["t"] += "\n"


def names_that_only_look_alike(rows):
    for row in rows:
        x = row.x
        x += "a"
        print(x)


def comment_in_parentheses(rows, rest):
    for row in rows:
        x = (  # joined
            x + rest)
        x += "a"  # expect: text-inflation.concat


def parenthesised_target(rows):
    for row in rows:
        x = ""
        (x) += "a"
        print(x)


# A container per item is reported when the items come from a stream, where their number has no limit.

def rows_of_a_file(path):
    out = []
    with open(path) as f:
        for line in f:
            out.append({"v": line})  # expect: ram-fragmentation.append
    return out


def parts_of_each_line(path):
    out = []
    for line in open(path):  # expect: resource-leak.file-handle
        for part in line.split():
            out.append((part, 1))  # expect: ram-fragmentation.append
    return out


def rows_of_csv(f):
    out = []
    for i, row in enumerate(csv.reader(f)):
        out.append([i, row])  # expect: ram-fragmentation.append
    return out


def rows_of_a_query(db):
    out = []
    result = db.execute("select a from t")
    for row in result:
        out.append({"a": row[0]})  # expect: ram-fragmentation.append
    return out


def rows_of_a_cursor(cursor):
    out = []
    for row in cursor:
        out.append((row[0], row[1]))  # expect: ram-fragmentation.append
    return out


def rows_read_one_by_one(cur):
    out = []
    while row := cur.fetchone():
        out.append(dict(row))  # expect: ram-fragmentation.append
    return out


def rows_of_a_frame(frame):
    out = []
    for row in frame.itertuples():
        out.append({"a": row.a})  # expect: ram-fragmentation.append
    return out


def lines_of_stdin():
    out = []
    for line in sys.stdin:
        out.append((line,))  # expect: ram-fragmentation.append
    return out


def items_already_in_memory(items, tree):
    out = []
    for item in items:
        out.append((item, 1))
    for platform, ids in tree.items():
        out.append((platform, ids))
    for i in range(1000):
        out.append({"i": i})
    while items:
        out.append([items.pop()])
    return out


def file_opened_but_not_the_loop(path, names):
    with open(path) as f:
        head = f.readline()
    out = []
    for name in names:
        out.append((name, head))
    return out


async def rows_awaited(cursor, db):
    out = []
    rows: list = await db.fetchall()  # expect: heap-inflation
    for row in rows:
        out.append((row, 1))  # expect: ram-fragmentation.append
    return out


def streams_behind_a_wrapper(cur, a, b, frame):
    out = []
    for row in list(cur):  # expect: memory-swell.list-copy
        out.append((row, 1))  # expect: ram-fragmentation.append
    for row in cur.fetchall() or []:  # expect: heap-inflation
        out.append((row, 2))  # expect: ram-fragmentation.append
    for line in (l.strip() for l in open(a)):  # expect: resource-leak.file-handle
        out.append((line, 3))  # expect: ram-fragmentation.append
    for record in frame.to_dict("records"):  # expect: memory-swell.to-dict-records
        out.append((record, 4))  # expect: ram-fragmentation.append
    for line in b.read_text().splitlines():
        out.append((line, 5))  # expect: ram-fragmentation.append
    return out


# The list does not grow with the stream when it starts again or is emptied inside the loop.

def new_list_for_each_line(path, save):
    with open(path) as f:
        for line in f:
            cells = []
            for c in line.split():
                cells.append((c, 1))
            save(cells)


def flushed_in_batches(cur, save):
    batch, other = [], []
    for row in cur:
        batch.append((row[0], 1))
        if len(batch) >= 1000:
            save(batch)
            batch = []
        other.append((row[0], 2))
        other.clear()


def rows_fetched_in_batches(cur, save):
    while rows := cur.fetchmany(1000):
        batch = []
        for r in rows:
            batch.append((r[0], 1))
        save(batch)


def a_query_inside_a_loop_is_not_a_row_loop(todo, cur, out):
    while todo():
        n = cur.execute("q").fetchone()
        out.append((n, 1))


def reset_for_each_file(paths, save):
    for path in paths:
        rows = []
        with open(path) as f:
            for line in f:
                rows.append((path, line))  # expect: ram-fragmentation.append
        save(rows)


# fetchall() is quiet when the text of the query shows that the result is small.

def schema_queries(db, name):
    db.execute("PRAGMA table_info(t)").fetchall()
    db.execute(f"PRAGMA index_info({name})").fetchall()
    db.execute("select name from sqlite_master where type = 'view'").fetchall()
    sql = "select name from sqlite_master where {}".format(name)
    db.execute(sql).fetchall()
    db.execute("select sqlite_version()").fetchall()
    db.execute("SELECT column_name FROM information_schema.columns").fetchall()


def limited_and_single_row(cur, n):
    cur.execute(f"select a, count(*) from t group by a order by 2 desc limit {n}").fetchall()
    cur.execute("select a from t limit ? offset ?", (1, 2)).fetchall()
    cur.execute("""
        select a
        from t  -- newest first
        LIMIT 10;
    """)
    cur.fetchall()
    cur.execute("select count(*) as n, max(a) from t").fetchall()


QUERY = "select a from t " "limit 5"


def named_query(conn):
    result = conn.execute(text(QUERY))
    return result.fetchall()


def rows_without_a_limit(cur, sql, wanted):
    cur.execute("select a from t where id = ?", (1,)).fetchall()  # expect: heap-inflation
    cur.execute("select a, count(*) from t group by a").fetchall()  # expect: heap-inflation
    cur.execute("select max(a, b) from t").fetchall()  # expect: heap-inflation
    cur.execute("select a from (select a from t limit 5) join u").fetchall()  # expect: heap-inflation
    cur.execute(sql).fetchall()  # expect: heap-inflation
    query = "select a from t"
    if wanted:
        query += " limit 5"
    cur.execute(query).fetchall()  # expect: heap-inflation


def one_of_two_queries_is_open(cur, wanted):
    if wanted:
        cur.execute("select a from t limit 1")
    else:
        cur.execute("select a from t")
    return cur.fetchall()  # expect: heap-inflation


# Which query the rows come from must be certain.

def cursor_bound_again(conn):
    cur = conn.execute("select count(*) from t")
    cur = load_all(conn)
    return cur.fetchall()  # expect: heap-inflation


def cursor_from_a_with(conn):
    cur = conn.execute("select count(*) from t")
    with conn.execute("select a from t") as cur:
        return cur.fetchall()  # expect: heap-inflation


def cursor_given_away(cur):
    cur.execute("select count(*) from t")
    run_report(cur)
    return cur.fetchall()  # expect: heap-inflation


def cursor_that_is_set_up_first(conn):
    cur = conn.cursor()
    prepare(cur)
    cur.execute("select count(*) from t")
    return cur.fetchall()


def executed_later_in_the_loop(cur, queries):
    cur.execute("select count(*) from t")
    for q in queries:
        cur.fetchall()  # expect: heap-inflation
        cur.execute(q)


def bound_by_the_execute(conn):
    cur: Cursor = conn.execute("select count(*) from t")
    cur.fetchall()
    other = spare = conn.execute("select count(*) from t")
    other.fetchall()
    with conn.execute("select a from t limit 5") as rows:
        rows.fetchall()


def catalog_only_in_a_filter(cur):
    cur.execute("select * from big where t in (select table_name from information_schema.tables)").fetchall()  # expect: heap-inflation
    cur.execute("select * from audit where source = 'pg_catalog'").fetchall()  # expect: heap-inflation
    cur.execute("select name from main.sqlite_master").fetchall()


def joined_text(cur):
    newline = "\n"
    cur.execute("select a" + newline + "from t" + newline + "limit 10").fetchall()
    cur.execute("""\
select count(*) \
from t""").fetchall()
    cur.execute(r"select a from t\nlimit 10").fetchall()  # expect: heap-inflation


# A class without __slots__ is reported once, at the first place in the file that no comment silences.

class Token:
    def __init__(self, text):
        self.text = text


def scan(parts):
    for part in parts:
        Token(part)  # memory-guardian: ignore[ram-fragmentation.no-slots]
    for part in parts:
        Token(part)  # expect: ram-fragmentation.no-slots
        Token(part)
    return [Token(part) for part in parts]


def scan_again(parts):
    for part in parts:
        Token(part)


def another_class_with_the_same_name(parts):
    class Token:
        def __init__(self, text):
            self.text = text

    for part in parts:
        Token(part)  # expect: ram-fragmentation.no-slots


def chained_strings(parts):
    first = second = ""
    for part in parts:
        first += part * 2  # expect: text-inflation.concat
        second += part * 2  # expect: text-inflation.concat


def chained_row_read(cursor):
    rows = []
    row = previous = cursor.fetchone()
    while row:
        rows.append((row,))  # expect: ram-fragmentation.append
        row = previous = cursor.fetchone()
    return rows, previous


class ChainedSlots:
    fields = __slots__ = ()


def chained_slots_loop(items):
    for item in items:
        ChainedSlots()


def format_specs_that_start_with_equals(values, width):
    text = ""
    for value in values:
        title = f"{value:=^{width}}" f"{value:=10}"
        text += f"{title}{value:=}"  # expect: text-inflation.concat
    return text


def copies_the_loop_needs(dirs, table, listeners):
    for name in list(dirs):
        dirs.remove(name)
    for key in list(table.keys()):
        del table[key]
    for key, value in list(table.items()):
        table[key.lower()] = value
    for listener in list(listeners):
        detach(listeners, listener)
    for item in list(dirs):
        yield item
    for module in list(sys.modules):
        forget(module)


class Watched:
    def close(self):
        for watcher in list(self.watchers):
            watcher.cancel()


def unregister_all():
    for name in list(registry):
        unregister(name)


def copies_the_loop_does_not_need(rows, table, other):
    for row in list(rows):  # expect: memory-swell.list-copy
        other.append(row)
    for key in list(table.keys()):  # expect: memory-swell.list-copy
        print(table[key])
    for watcher in list(other.watchers):  # expect: memory-swell.list-copy
        watcher.seen = True


def more_copies_the_loop_needs(graph, nodes, root, items, queue, pending, shared, locks):
    for member in list(graph[nodes]):
        graph[nodes].remove(member)
    for node in list(graph.nodes()):
        graph.remove_node(node)
    for element in list(root.iter("x")):
        root.remove(element)
    for index, item in list(enumerate(items)):
        items.remove(item)
    for key in list(filter(None, shared)):
        del shared[key]
    for name in list(globals()):
        del globals()[name]
    for entry in list(queue):
        queue.extendleft([entry])

    def done(job):
        pending.discard(job)

    for job in list(pending):
        done(job)


async def copies_across_other_tasks(connections, lock):
    for connection in list(connections):
        async with lock:
            connection.closed = True


class Rows:
    def show(self):
        for row in list(self.rows):  # expect: memory-swell.list-copy
            print(len(self.rows), row)


def typed_varargs(*names: str):
    for name in list(names):  # expect: memory-swell.list-copy
        handle(name)


def format_specs_in_awkward_places(value, cur):
    text = f'{value:\'^9} {value:=^9}'
    for row in list(cur):  # expect: memory-swell.list-copy
        text = f"{value} \
{value:=^9}"
    return text


def names_bound_again(chunks, keys, sources):
    record = list(chunks)
    for record in chunks:
        for key in keys:
            if key in record:
                pass
    row = list(chunks)
    found = [key for row in sources for key in keys if key in row]
    part = list(chunks)
    part, rest = sources
    for key in keys:
        if key in part:
            pass
    return found, record, rest


def short_constant_lists(tags):
    invalid = ["name", "id", "class"]
    for tag in tags:
        if tag not in invalid:
            pass


def constant_lists_that_grow(tags):
    seen = ["start"]
    for tag in tags:
        if tag not in seen:  # expect: single-thread-stall.list-membership
            seen.append(tag)
    long = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    for tag in tags:
        if tag in long:  # expect: single-thread-stall.list-membership
            pass


def lists_that_something_else_may_grow(graph, nodes, xs):
    handed = [0]
    dfs(graph, handed)
    bound = [0]
    add = bound.append
    aliased = [0]
    other = aliased
    first = second = [0]
    for x in xs:
        add(x)
        other.append(x)
        second.append(x)
        if x not in handed:  # expect: single-thread-stall.list-membership
            pass
        if x not in bound:  # expect: single-thread-stall.list-membership
            pass
        if x not in aliased:  # expect: single-thread-stall.list-membership
            pass
        if x not in first:  # expect: single-thread-stall.list-membership
            pass


def short_list_that_is_only_read(xs):
    kinds = ["a", "b"]
    print(len(kinds), kinds[0])
    for x in xs:
        if x in kinds and all(k != x for k in kinds):
            pass
    del kinds


def annotated_rebinding(xs):
    seen = list(xs)
    seen: set = set(seen)
    for x in xs:
        if x in seen:
            pass


def one_string_added_to_in_several_places(pairs):
    result = ""
    for key, value in pairs:
        result += " " + key  # expect: text-inflation.concat
        if value:
            result += f"={value}"
        for extra in value:
            result += str(extra)
    for key, _ in pairs:
        result += f";{key}"  # expect: text-inflation.concat
    return result


def local_string_extended_in_place(rows):
    text = ""
    for row in rows:
        text += f"{row};"  # expect: text-inflation.concat
        if len(text) > 80 and not text.endswith(";"):
            print(text[-1])
    return text


def local_string_that_is_copied(rows, sink):
    line = ""
    for row in rows:
        sink.append(line)
        line += str(row)  # expect: text-inflation.concat
    return line
