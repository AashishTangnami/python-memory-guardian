# Parsing timestamps in a loop

`cpu-bound.strptime-loop` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

Parsing a format string for every date can dominate work on a large input.

## Reported example

```python
from datetime import datetime

for text in dates:
    emit(datetime.strptime(text, "%Y-%m-%d"))
```

## Alternative

```python
from datetime import datetime

for text in dates:
    emit(datetime.fromisoformat(text))
```

Use this for normalized ISO input only. The accepted formats differ. Test invalid dates, time zones, whitespace and the exact Python version your application uses.

## Detection and limits

PMG resolves `datetime.datetime.strptime` through imports and checks loops and comprehensions. A single call outside a loop does not match. PMG cannot tell whether the input uses ISO dates.

## Configure this rule

Inspect the full diagnostic with `pmg explain cpu-bound.strptime-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cpu-bound.strptime-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cpu-bound.strptime-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
