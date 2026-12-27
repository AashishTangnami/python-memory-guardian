# Blocking an event loop

`single-thread-stall.async-blocking` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

A blocking operation inside a coroutine can prevent other tasks from making progress.

## Reported example

```python
import time

async def pause():
    time.sleep(1)
```

## Alternative

```python
import asyncio

async def pause():
    await asyncio.sleep(1)
```

For blocking I/O, use an asynchronous client or consider `asyncio.to_thread`. Verify thread safety and cancellation behavior. Sleeping asynchronously lets other tasks run during the delay.

## Detection and limits

PMG resolves known blocking calls such as `time.sleep`, `requests.get`, `subprocess.run` and `urllib.request.urlopen` inside `async def`. It cannot measure the wait. You can [declare additional calls](../../08-project-policy.md#names-from-your-code) in your policy.

## Configure this rule

Inspect the full diagnostic with `pmg explain single-thread-stall.async-blocking`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"single-thread-stall.async-blocking": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[single-thread-stall.async-blocking] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
