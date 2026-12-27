# Collecting a Spark table on the driver

`memory-swell.spark-to-pandas` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

Collecting every partition into a single pandas object can exhaust driver memory.

## Reported example

```python
preview = frame.toPandas()
```

## Alternative

```python
preview = frame.limit(100).toPandas()
```

The limit changes the result and suits a preview only. For a full export, use a distributed write. A row limit alone cannot guarantee that very wide rows will fit.

## Detection and limits

PMG matches `.toPandas()` by name, except immediately after `.limit(...)`. A limit on a previous assignment is outside this check. Verify the size on the driver before you collect.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.spark-to-pandas`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.spark-to-pandas": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.spark-to-pandas] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
