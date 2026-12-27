# Row-wise pandas apply

`cpu-bound.pandas-apply-rows` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

A Python callback runs for every row. Column arithmetic can often compute the result in a single expression.

## Reported example

```python
cost = df.apply(lambda row: row["price"] * row["units"], axis=1)
```

## Alternative

```python
cost = df["price"] * df["units"]
```

Compare index alignment, overflow and null handling. A callback with side effects or state across rows may need explicit iteration.

## Detection and limits

PMG looks for `.apply(...)` with a literal `axis=1` or `axis="columns"` keyword. An omitted axis, `axis=True` or a variable does not match. Verify that the receiver is a DataFrame.

## Configure this rule

Inspect the full diagnostic with `pmg explain cpu-bound.pandas-apply-rows`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cpu-bound.pandas-apply-rows": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cpu-bound.pandas-apply-rows] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
