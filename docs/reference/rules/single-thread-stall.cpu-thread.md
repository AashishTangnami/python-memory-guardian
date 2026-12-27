# Python loops in worker threads

`single-thread-stall.cpu-thread` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

On a GIL-enabled interpreter, several threads executing Python loops can compete for the same interpreter lock.

## Reported example

```python
from concurrent.futures import ThreadPoolExecutor

def total(values):
    return sum(x * x for x in values)

with ThreadPoolExecutor() as pool:
    results = list(pool.map(total, batches))
```

## Alternative

```python
def total(values):
    return sum(x * x for x in values)

results = [total(batch) for batch in batches]
```

Time the sequential version as a baseline. For heavy independent jobs, measure a process pool including startup and serialization. Threads can suit I/O or native kernels. See [thread classification](../../06-rules.md#when-the-thread-rule-fires-and-when-threads-are-fine).

## Detection and limits

PMG examines named targets defined in the same file. It looks for Python loops over their arguments and excludes known I/O and native operations. A disabled GIL, a lambda or an imported target skips the finding.

## Configure this rule

Inspect the full diagnostic with `pmg explain single-thread-stall.cpu-thread`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"single-thread-stall.cpu-thread": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[single-thread-stall.cpu-thread] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
