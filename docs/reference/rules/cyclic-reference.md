# Back references in a loop

`cyclic-reference` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

When both ends own each other, dropping the last external reference can leave cleanup to cyclic GC.

## Reported example

```python
class Link:
    __slots__ = ("parent",)

    def __init__(self, parent):
        self.parent = parent

for parent in parents:
    parent.child = Link(parent)
```

## Alternative

```python
import weakref

class Link:
    __slots__ = ("parent",)

    def __init__(self, parent):
        self.parent = weakref.ref(parent)

for parent in parents:
    parent.child = Link(parent)
```

The parent must support weak references. Call `link.parent()` and handle `None`. Keep a strong reference if the child must keep its parent alive.

## Detection and limits

PMG looks for classes in the same file that create a possible back reference, such as `self.parent = parent`. It reports construction inside a loop and points to the link in the class. A field name is only a clue. Check whether the parent also retains the child.

## Configure this rule

Inspect the full diagnostic with `pmg explain cyclic-reference`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"cyclic-reference": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[cyclic-reference] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
