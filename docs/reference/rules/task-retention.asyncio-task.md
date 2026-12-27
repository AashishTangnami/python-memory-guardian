# Discarded background tasks

`task-retention.asyncio-task` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `maybe-incorrect`

The event loop can hold only weak references to a task. Discarding its handle also makes failures hard to observe.

## Reported example

```python
import asyncio

async def run():
    asyncio.create_task(save())
```

## Alternative

```python
import asyncio

async def run():
    task = asyncio.create_task(save())
    await task
```

Awaiting changes when `run` finishes and propagates failures. For concurrent work, retain tasks in a collection, observe exceptions and remove completed entries. Consider a task group on Python 3.11 or later.

## Detection and limits

PMG checks `asyncio.create_task(...)` when the call stands alone. Storing its result avoids this finding but does not guarantee that anyone monitors or cancels the task.

## Configure this rule

Inspect the full diagnostic with `pmg explain task-retention.asyncio-task`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"task-retention.asyncio-task": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[task-retention.asyncio-task] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
