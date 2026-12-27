# Per-instance attribute storage

`ram-fragmentation.no-slots` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Many small instances with the same fields can spend a significant fraction of their space on attribute storage.

## Reported example

```python
class Point:
    def __init__(self, x):
        self.x = x

points = [Point(x) for x in values]
```

## Alternative

```python
class Point:
    __slots__ = ("x",)

    def __init__(self, x):
        self.x = x

points = [Point(x) for x in values]
```

Check inheritance, dynamic attributes, weak references, serialization and access to `__dict__`. Profile a representative number of instances.

## Detection and limits

class without `__slots__` instantiated in a loop. Exceptions, Enums, NamedTuples, `dataclass(slots=True)`, and classes with explicit `setattr(self, ...)` or `self.__dict__` use are exempt. Reported once for each class, at the first use in the file that no comment silences; with a fresh profile the editor shows it at the [hottest use](../../guides/annotations.md#how-a-profile-changes-warnings).

## Configure this rule

Inspect the full diagnostic with `pmg explain ram-fragmentation.no-slots`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"ram-fragmentation.no-slots": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[ram-fragmentation.no-slots] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
