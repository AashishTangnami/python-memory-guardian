# Temporary lists passed to extend

`memory-swell.list-extend-loop` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

A list comprehension inside `extend` allocates an intermediate list for each batch.

## Reported example

```python
for batch in batches:
    values.extend([parse(x) for x in batch])
```

## Alternative

```python
for batch in batches:
    values.extend(parse(x) for x in batch)
```

The destination still grows. If parsing raises midway, the generator may already have appended some values. Keep the temporary list if a batch must be all or nothing.

## Detection and limits

PMG checks a call to `extend` with a list comprehension as its first argument inside an outer loop. A list that already exists or a generator expression does not match.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.list-extend-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.list-extend-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.list-extend-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
