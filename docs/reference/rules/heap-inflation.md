# Fetching all database rows

`heap-inflation` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

`fetchall()` builds a collection of every remaining row before the first call to `process`.

## Reported example

```python
for row in cursor.fetchall():
    process(row)
```

## Alternative

```python
for row in cursor:
    process(row)
```

For batches, use `while batch := cursor.fetchmany(1000):` and process each batch before the next fetch. Check driver buffering and keep the cursor open until the loop ends. A list can be appropriate if later code needs random access.

## Detection and limits

PMG checks `fetchall()`. Iteration, `fetchone()` and `fetchmany()` stay quiet. A visible query can also suppress the finding when it ends with `LIMIT`, selects only supported aggregates without `GROUP BY`, or reads schema metadata.

PMG checks the query in a chained `execute(...).fetchall()` or the relevant calls to `execute` on the same cursor. A query held in a name needs a single value. If PMG loses track of the cursor or cannot resolve the SQL, the warning can still appear. A large `LIMIT` can still return an expensive result.

## Configure this rule

Inspect the full diagnostic with `pmg explain heap-inflation`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"heap-inflation": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[heap-inflation] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
