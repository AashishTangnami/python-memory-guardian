# Repeated list membership tests

`single-thread-stall.list-membership` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Each lookup can scan the whole list. Reusing an index can reduce the cost of many queries.

## Reported example

```python
allowed = list(ids)
for key in queries:
    if key in allowed:
        emit(key)
```

## Alternative

```python
allowed = set(ids)
for key in queries:
    if key in allowed:
        emit(key)
```

Elements must be hashable and equality must agree with hashing. Account for the cost of the set and changes to the original list. Keep a list for order or repeated values.

## Detection and limits

PMG checks repeated membership tests against a known list inside a loop. It skips a read-only list of at most ten literal constants. Neither the number of lookups nor the distribution of matches is known from source.

## Configure this rule

Inspect the full diagnostic with `pmg explain single-thread-stall.list-membership`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"single-thread-stall.list-membership": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[single-thread-stall.list-membership] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
