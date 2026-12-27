# Repeated regular expression setup

`memory-swell.recompile-loop` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

A literal pattern can be compiled once. Python already caches recent patterns, so the gain may be small.

## Reported example

```python
import re

for line in lines:
    match = re.compile("item-[0-9]+").search(line)
```

## Alternative

```python
import re

pattern = re.compile("item-[0-9]+")
for line in lines:
    match = pattern.search(line)
```

Keep dynamic expressions in the scope where they vary. Compare timings on the real input before prioritizing this change.

## Detection and limits

PMG checks `re.compile` inside loops when the first argument is a literal string or byte string. Patterns held in variables do not match. The check cannot measure cache misses.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.recompile-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.recompile-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.recompile-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
