# Deep copies in a loop

`memory-swell.deepcopy-loop` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

Copying the entire object graph for each item repeats work even when only one field changes.

## Reported example

```python
from copy import deepcopy

for name in names:
    row = deepcopy(template)
    row["name"] = name
    save(row)
```

## Alternative

```python
for name in names:
    row = {**template, "name": name}
    save(row)
```

This shallow copy shares nested objects. Copy changed branches explicitly if a consumer mutates them. Check identity and isolation in tests.

## Detection and limits

PMG resolves `copy.deepcopy` through imports and checks calls in loops. It cannot tell how large the copied graph is or whether the new object needs independent ownership.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.deepcopy-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.deepcopy-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.deepcopy-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
