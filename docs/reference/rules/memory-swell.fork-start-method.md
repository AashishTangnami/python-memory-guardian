# Forking a large Python process

`memory-swell.fork-start-method` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

Workers can dirty shared pages simply by touching Python objects, which reduces the savings from copy-on-write.

## Reported example

```python
import multiprocessing as mp

ctx = mp.get_context("fork")
```

## Alternative

```python
import multiprocessing as mp

ctx = mp.get_context("spawn")
```

Measure creation cost and memory in each worker separately. With `spawn`, keep targets importable, pass serializable inputs and guard process startup with `if __name__ == "__main__":`.

## Detection and limits

`multiprocessing.set_start_method("fork")` or `multiprocessing.get_context("fork")` with the method as a string literal.

A forked worker shares the parent's pages until one side writes to them. CPython writes an object's reference count into the object, so the pages that hold shared Python objects are copied as workers use them. Since Python 3.14, `fork` is not the default start method on any platform.

- Quiet: `"spawn"`, `"forkserver"`, no argument, and a method held in a variable.
- Not checked: code that depends on the platform default, and how much data the workers inherit. Neither is visible in the source.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.fork-start-method`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.fork-start-method": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.fork-start-method] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
