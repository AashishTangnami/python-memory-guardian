# Mutable defaults shared across calls

`memory-swell.mutable-default` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Python creates the default once. Calls that omit the argument then share the same growing object.

## Reported example

```python
def collect(value, rows=[]):
    rows.append(value)
    return rows
```

## Alternative

```python
def collect(value, rows=None):
    if rows is None:
        rows = []
    rows.append(value)
    return rows
```

Call the function twice without a list and check that the second result only contains the new item. Preserve the supplied collection when a caller passes an empty list.

## Detection and limits

a `[]`, `{}`, `set()`, `list()` or `dict()` default value that the function adds to.

A default value is created once, when `def` runs. When the function adds to it, every call that uses the default shares the same, growing object. The idiom `def f(x, cache={})` is a deliberate cache of this kind and is reported too, because it never shrinks.

- Quiet: a default that is only read, a parameter that the function rebinds (`acc = list(acc)`), `None` defaults, and lambdas.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.mutable-default`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.mutable-default": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.mutable-default] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
