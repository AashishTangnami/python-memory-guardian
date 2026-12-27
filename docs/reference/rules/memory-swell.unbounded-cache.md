# A cache without an eviction limit

`memory-swell.unbounded-cache` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

Every distinct key and its result can stay alive for the lifetime of the cached function.

## Reported example

```python
from functools import cache

@cache
def parse(text):
    return int(text)
```

## Alternative

```python
from functools import lru_cache

@lru_cache(maxsize=256)
def parse(text):
    return int(text)
```

Choose the bound from expected reuse and value size. It limits entry count, not bytes. A finite set of small keys may already be safe.

## Detection and limits

`@cache` or `@lru_cache(maxsize=None)` on a plain function, or the cache built by a call: `functools.cache(g)`, `lru_cache(maxsize=None)(g)`, `lru_cache(None)` (including `self.f = lru_cache(None)(self.m)`). A bounded `lru_cache`, `lru_cache(g)` and `lru_cache()` are fine; a `maxsize` held in a variable or a large literal is not checked.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.unbounded-cache`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.unbounded-cache": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.unbounded-cache] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
