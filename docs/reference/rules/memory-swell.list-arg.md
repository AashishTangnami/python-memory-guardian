# A list passed to a reduction

`memory-swell.list-arg` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `maybe-incorrect`

The list is complete before the reduction sees its first value. A generator can produce one item at a time.

## Reported example

```python
total = sum([value * value for value in values])
```

## Alternative

```python
total = sum(value * value for value in values)
```

With `any` or `all` the generator may stop early. Check whether skipped calls have side effects or raise exceptions.

## Detection and limits

PMG matches a list comprehension passed as the sole positional argument of `sum`, `any`, `all`, `min` or `max`. A list literal such as `[1, 2]` and a generator expression stay quiet.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.list-arg`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.list-arg": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.list-arg] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
