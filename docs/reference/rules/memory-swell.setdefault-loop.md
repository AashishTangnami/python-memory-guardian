# Unused default lists

`memory-swell.setdefault-loop` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Python evaluates the default argument even for keys that already exist.

## Reported example

```python
for key in keys:
    groups.setdefault(key, [])
```

## Alternative

```python
for key in keys:
    if key not in groups:
        groups[key] = []
```

This fits a plain dictionary with many repeated keys and one writer. The test and assignment are separate operations. Keep ordinary grouping code if it needs the return value.

## Detection and limits

PMG checks `d.setdefault(key, [])` as a standalone statement in a loop. Calls that use the returned list, such as `d.setdefault(key, []).append(value)`, stay quiet.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.setdefault-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.setdefault-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.setdefault-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
