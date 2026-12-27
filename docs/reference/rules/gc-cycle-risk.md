# Cycles with finalizers

`gc-cycle-risk` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

A back reference can delay finalization, even when Python can collect the cycle. This matters for resources such as open handles.

## Reported example

```python
class Reader:
    def __init__(self, owner, handle):
        self.owner = owner
        self.handle = handle

    def __del__(self):
        self.handle.close()
```

## Alternative

```python
def read(owner, path):
    with open(path) as handle:
        owner.consume(handle)
```

Choose the scope that owns the handle. The example assumes a synchronous consumer that finishes before the block ends. A back pointer alone does not establish that a cycle exists.

## Detection and limits

PMG looks for both a possible back reference and a `__del__` method on the class. A finalizer by itself does not trigger this rule. Python can collect many such cycles. The timing of cleanup is the concern.

## Configure this rule

Inspect the full diagnostic with `pmg explain gc-cycle-risk`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"gc-cycle-risk": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[gc-cycle-risk] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
