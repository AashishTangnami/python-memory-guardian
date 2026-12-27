# Building a dictionary per record

`memory-swell.to-dict-records` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

Materializing a list of dictionaries adds one mapping and its entries for each row of a table.

## Reported example

```python
for record in df.to_dict("records"):
    emit(record)
```

## Alternative

```python
for values in df.itertuples(index=False, name=None):
    emit(dict(zip(df.columns, values)))
```

This keeps one dictionary per iteration if `emit` releases it. Check duplicate column names, missing values and scalar conversion. Keep the list if the caller needs it later.

## Detection and limits

PMG checks the literal orientation in `df.to_dict("records")` or `df.to_dict(orient="records")`. Other orientations and a value held in a variable stay quiet.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.to-dict-records`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.to-dict-records": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.to-dict-records] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
