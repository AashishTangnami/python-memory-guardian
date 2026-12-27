# Reading every line at once

`text-inflation.whole-file` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `maybe-incorrect`

`readlines()` allocates a list and keeps every line alive until the loop finishes.

## Reported example

```python
with open(path) as source:
    for line in source.readlines():
        parse(line)
```

## Alternative

```python
with open(path) as source:
    for line in source:
        parse(line)
```

Iteration preserves line endings. If you replace `splitlines()`, check trailing newlines, empty lines and nonstandard separators. A single huge line can still be expensive.

## Detection and limits

PMG looks for `readlines()` with no positional arguments, or a complete `read()` followed by `split()`, `rsplit()` or `splitlines()`. It cannot estimate file size. Direct iteration stays quiet.

## Configure this rule

Inspect the full diagnostic with `pmg explain text-inflation.whole-file`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"text-inflation.whole-file": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[text-inflation.whole-file] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
