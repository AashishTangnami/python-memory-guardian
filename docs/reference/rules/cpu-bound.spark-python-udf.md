# Python UDFs in Spark

`cpu-bound.spark-python-udf` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

A Python UDF can move data between Spark and Python workers for each batch and execute Python for every row.

## Reported example

```python
from pyspark.sql import functions as F

upper = F.udf(lambda x: x.upper() if x is not None else None, "string")
names = df.select(upper("name"))
```

## Alternative

```python
from pyspark.sql import functions as F

names = df.select(F.upper("name"))
```

Check nulls, Unicode mappings and the resulting column name. PMG observes the profiled Python process. Use Spark metrics to assess remote worker costs.

## Detection and limits

PMG resolves imports of `pyspark.sql.functions.udf`, including aliases. It checks direct calls and decorators such as `@udf`. A `pandas_udf` does not trigger this rule.

## Configure this rule

Inspect the full diagnostic with `pmg explain cpu-bound.spark-python-udf`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cpu-bound.spark-python-udf": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cpu-bound.spark-python-udf] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
