# A cache that retains instances

`memory-swell.method-cache` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

A method cache includes `self` in the key. Even an unused instance can stay alive through that key.

## Reported example

```python
from functools import cache

class Invoice:
    @cache
    def total(self):
        return sum(self.items)
```

## Alternative

```python
from functools import cached_property

class Invoice:
    @cached_property
    def total(self):
        return sum(self.items)
```

This version requires instance attribute storage and changes `invoice.total()` to `invoice.total`. Invalidate it after edits. If the method takes arguments, consider a bounded cache instead.

## Detection and limits

PMG checks methods whose first argument is `self` for `@cache` or an unbounded `@lru_cache` with a literal `None` limit. A plain function can instead trigger [the unbounded cache rule](memory-swell.unbounded-cache.md).

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.method-cache`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.method-cache": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.method-cache] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
