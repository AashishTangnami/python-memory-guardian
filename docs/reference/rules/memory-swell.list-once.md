# Lists consumed once

`memory-swell.list-once` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

A one-pass consumer can often start immediately without keeping all intermediate values alive.

## Reported example

```python
def total(n):
    squares = [i * i for i in range(n)]
    return sum(squares)
```

## Alternative

```python
def total(n):
    squares = (i * i for i in range(n))
    return sum(squares)
```

Check for a second pass, random access, changed inputs and deferred exceptions. The [pipeline tutorial](../../tutorial/check.md) tests this change against the original output.

## Detection and limits

`rows = list(gen())` or `rows = [...]`, then `rows` used once, only to iterate it: a `for` loop, a comprehension, `sum`/`any`/`all`/`min`/`max`/`iter`/`enumerate`/`zip`, or a function in the same file that only iterates that argument. Quiet when the list is used again, indexed, sliced, measured, rebound, or used inside a nested function. Also quiet when a generator would not work in its place: the use is outside the block that builds the list (`with`, `try`, a branch), it runs again (in a loop or a comprehension), the list awaits or starts work (`submit`, `create_task`), `all`/`any` would skip calls, or something it is built from changes before it has been read. Unless the list comes from its own source (`range`, a file, a CSV reader, a generator function of the file) and its element calls nothing, any other call, `await` or `yield` up to the end of the use counts as a possible change.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.list-once`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.list-once": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.list-once] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
