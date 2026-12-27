# Object columns in pandas

`pointer-chasing` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

An object column holds references to Python objects. Numeric data can often use a compact column instead.

## Reported example

```python
import pandas as pd

df = pd.read_csv(path, dtype={"count": object})
```

## Alternative

```python
import pandas as pd

df = pd.read_csv(path, dtype={"count": "Int64"})
```

Use this type for nullable integers. Check missing values, leading zeros and mixed input before converting identifiers or labels.

## Detection and limits

pandas loaders, `Series` or `DataFrame` with explicit `dtype=object`, `dtype="object"` or an object entry in a dtype mapping, however aliased. Imports, unknown input dtypes and explicit numeric dtypes do not trigger it.

## Configure this rule

Inspect the full diagnostic with `pmg explain pointer-chasing`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"pointer-chasing": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[pointer-chasing] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
