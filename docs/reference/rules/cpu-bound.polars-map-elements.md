# Python callbacks in Polars

`cpu-bound.polars-map-elements` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

Each element sent to Python adds dispatch and conversion overhead.

## Reported example

```python
import polars as pl

expr = pl.col("name").map_elements(lambda s: s.upper(), return_dtype=pl.String)
```

## Alternative

```python
import polars as pl

expr = pl.col("name").str.to_uppercase()
```

Test nulls, Unicode and output type. If a native expression cannot express the transformation, check whether a batch function is suitable.

## Detection and limits

PMG matches method calls named `map_elements`. It cannot see how many values reach the expression at execution time. Native expressions and `map_batches` do not match.

## Configure this rule

Inspect the full diagnostic with `pmg explain cpu-bound.polars-map-elements`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cpu-bound.polars-map-elements": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cpu-bound.polars-map-elements] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
