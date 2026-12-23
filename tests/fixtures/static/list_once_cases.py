"""memory-swell.list-once: a list built only to be iterated once. Expected diagnostics are marked per line."""


def produce(n):
    for i in range(n):
        yield i


def consume(items):
    total = 0
    for item in items:
        total += item
    return total


def consume_twice(items):
    return len(items) + sum(items)


def loop_once(n):
    values = list(produce(n))  # expect: memory-swell.list-once
    for v in values:
        print(v)


def comprehension_once(n):
    squares = [i * i for i in range(n)]  # expect: memory-swell.list-once
    return [s + 1 for s in squares]


def aggregate_once(n):
    kept = [i for i in produce(n) if i % 2]  # expect: memory-swell.list-once
    return sum(kept)


def into_iterating_function(n):
    rows = list(produce(n))  # expect: memory-swell.list-once
    return consume(rows)


def generator_argument(n):
    rows = list(i for i in range(n))  # expect: memory-swell.list-once
    return max(rows)


def enumerated(n):
    rows = list(produce(n))  # expect: memory-swell.list-once
    for i, r in enumerate(rows):
        print(i, r)


MODULE_ROWS = list(produce(3))  # expect: memory-swell.list-once
for _row in MODULE_ROWS:
    pass


# Not reported: the list is needed, or the use is not a single iteration.

def needs_len(n):
    rows = list(produce(n))
    return len(rows), sum(rows)


def indexed(n):
    rows = [i for i in range(n)]
    return rows[0]


def into_function_that_needs_a_list(n):
    rows = list(produce(n))
    return consume_twice(rows)


def rebound(n):
    rows = list(produce(n))
    rows = rows + [1]
    return sum(rows)


def closure(n):
    rows = list(produce(n))

    def inner():
        return sum(rows)
    return inner


def unpacked(n):
    rows = list(produce(n))
    print(*rows)


def annotated(n):
    rows: list = list(produce(n))
    for r in rows:
        print(r)


def chained(n):
    a = b = list(produce(n))
    return sum(a)


def attribute_target(holder, n):
    holder.rows = list(produce(n))
    for r in holder.rows:
        print(r)


def starred(n):
    rows = list(*[produce(n)])
    for r in rows:
        print(r)


def used_before(n):
    for r in []:
        print(rows)
    rows = list(produce(n))


def rebound_by_with(n):
    rows = list(produce(n))
    with open(__file__) as rows:
        pass


def keyword_name(n):
    rows = list(produce(n))
    return dict(rows=1)


# The list is read again on every pass: a generator would be empty after the first one.

def read_again_in_comprehension(rows):
    wanted = [rows[0].index(n) for n in ("a", "b")]
    return [[row[i] for i in wanted] for row in rows]


def read_again_in_loop(rows):
    wanted = [n for n in range(3)]
    for row in rows:
        print(row, sum(wanted))


def read_again_by_while(n):
    wanted = [i for i in range(n)]
    while n:
        n -= max(wanted)


def add_each(items):
    total = 0
    for _ in range(2):
        for item in items:
            total += item
    return total


def into_function_that_reads_again(n):
    rows = list(produce(n))
    return add_each(rows)


def rebuilt_each_pass(groups):
    for group in groups:
        kept = [g for g in group]  # expect: memory-swell.list-once
        for k in kept:
            print(k)


def first_iterable_of_comprehension(n):
    base = list(produce(n))  # expect: memory-swell.list-once
    return [b + 1 for b in base]


# The copy is needed: its source changes while, or before, the list is read.

def removes_while_reading(pending):
    snapshot = list(pending)
    for item in snapshot:
        pending.remove(item)


def clears_before_reading(queue):
    batch = [q for q in queue]
    queue.clear()
    for b in batch:
        print(b)


class Registry:
    def drain(self):
        current = list(self.items)
        for item in current:
            self.items.pop(item)


def changes_another_list(source, other):
    copied = [c.name for c in source]  # expect: memory-swell.list-once
    total = 0
    for c in copied:
        total += c
    other.done = total


def plain_copy_only_read(source):
    copied = list(source)  # expect: memory-swell.list-once
    total = 0
    for c in copied:
        total += c
    return total


# The copy of an existing collection stays when the loop calls something that may change it.

def changed_by_a_method_of_the_item(self):
    snapshot = list(self.kids)
    for kid in snapshot:
        kid.detach()


def changed_by_a_function(subs, topic):
    snapshot = list(subs[topic])
    for item in snapshot:
        forget(item)


# A generator cannot stand in for these.

def built_inside_with(path):
    with open(path) as f:
        rows = [int(line) for line in f]
    for row in rows:
        print(row)


def built_inside_try(data):
    try:
        rows = [int(x) for x in data]
    except ValueError:
        return "bad input"
    for row in rows:
        print(row)


def built_in_a_branch(flags):
    for flag in flags:
        if flag:
            rows = [x for x in range(2)]
        for row in rows:
            print(row)


def source_closed(db):
    rows = [r[0] for r in db.execute("select 1")]
    db.close()
    for row in rows:
        print(row)


def starts_all_the_work(executor):
    futures = [executor.submit(work, i) for i in range(4)]
    for future in futures:
        future.result()


async def awaits_each_item():
    rows = [await load(i) for i in range(3)]
    for row in rows:
        print(row)


def held_file(path):
    with open(path) as f:
        lines = list(f)  # expect: memory-swell.list-once
        for line in lines:
            handle(line)


def independent_range(n):
    numbers = [i * i for i in range(n)]  # expect: memory-swell.list-once
    for number in numbers:
        handle(number)


def evicted_by_a_method(self):
    stale = [k for k, v in self.d.items() if v < 9]
    for k in stale:
        self.evict(k)


async def awaited_in_the_loop(self):
    snapshot = list(self.tasks)
    for task in snapshot:
        await task


def yielded_in_the_loop(self):
    snapshot = list(self.queue)
    for item in snapshot:
        yield item


def work_between(names):
    handles = [connect(n) for n in names]
    loop()
    for h in handles:
        print(h)


def every_call_is_wanted(xs):
    results = [convert(x) for x in xs]
    return all(results)


def rewritten_in_place(path):
    lines = list(open(path))
    with open(path, "w") as out:
        for line in lines:
            out.write(line)
