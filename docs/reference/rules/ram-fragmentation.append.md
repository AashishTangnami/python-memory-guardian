# A new container for every row

`ram-fragmentation.append` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

A stream can still fill memory if each row becomes another dictionary in a growing list.

## Reported example

```python
rows = []
for key, count in cursor:
    rows.append({"key": key, "count": count})
```

## Alternative

```python
keys, counts = [], []
for key, count in cursor:
    keys.append(key)
    counts.append(count)
```

Parallel columns avoid a dictionary per row but still grow with input size. Keep their indices aligned. Flush bounded batches if consumers can process each one separately.

## Detection and limits

`rows.append({...})` / tuple / list per iteration of a loop whose items come from a stream: a file, `sys.stdin`, a CSV reader, a query result or cursor, `iterrows`/`itertuples`, or a `while` that reads one row at a time. A name ending in `cursor`, `cur` or `reader` counts as one. Loops over other collections are not reported, and neither is a list that is started again or cleared inside the stream loop, such as a batch.

## Configure this rule

Inspect the full diagnostic with `pmg explain ram-fragmentation.append`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"ram-fragmentation.append": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[ram-fragmentation.append] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
