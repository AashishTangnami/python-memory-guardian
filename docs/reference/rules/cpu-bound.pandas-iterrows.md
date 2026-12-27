# Iterating over pandas rows

`cpu-bound.pandas-iterrows` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

`iterrows()` constructs a Series for each row. This adds work and can coerce values to a common dtype.

## Reported example

```python
for _, row in df.iterrows():
    emit(row["name"], row["count"])
```

## Alternative

```python
for name, count in df[["name", "count"]].itertuples(index=False, name=None):
    emit(name, count)
```

Check column order, missing values and inferred types. If the computation can run on a column at once, measure that version too.

## Detection and limits

PMG matches `.iterrows()` with no arguments. It cannot determine the type of the receiver or the size of the frame. `.itertuples()` does not trigger this check.

## Configure this rule

Inspect the full diagnostic with `pmg explain cpu-bound.pandas-iterrows`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cpu-bound.pandas-iterrows": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cpu-bound.pandas-iterrows] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
