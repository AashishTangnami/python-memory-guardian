# Queues without backpressure

`memory-swell.unbounded-queue` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

If producers run faster than consumers, queued items accumulate without a size limit.

## Reported example

```python
import queue

jobs = queue.Queue()
```

## Alternative

```python
import queue

jobs = queue.Queue(maxsize=100)
```

A full queue can block producers. Decide which thread drains it, how shutdown works and whether to handle timeouts. A count limit cannot cap the size of one item.

## Detection and limits

`queue.Queue()`, `LifoQueue`, `PriorityQueue`, their `asyncio` versions, `multiprocessing.Queue` or `JoinableQueue` created with no `maxsize`, or with a literal `0`.

`maxsize` defaults to `0`, which means no limit, for the `queue`, `asyncio` and `multiprocessing` queues. `put()` then never waits, so a producer that is faster than its consumers fills memory.

- Quiet: any other `maxsize`, including a variable, `*args` or `**kwargs`, because the size is unknown; a negative literal (also unbounded, not checked); and `queue.SimpleQueue`, which is unbounded by design.
- It reports every such queue, including one that only ever holds a few items. That case is fine, and the message says so.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.unbounded-queue`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.unbounded-queue": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.unbounded-queue] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
