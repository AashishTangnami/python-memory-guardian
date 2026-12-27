# Process-wide collections that grow

`memory-swell.module-growth` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

A module object can outlive every request it serves. A growing history can retain data long after a request ends.

## Reported example

```python
history = []

def remember(event):
    history.append(event)
```

## Alternative

```python
from collections import deque

history = deque(maxlen=100)

def remember(event):
    history.append(event)
```

A bounded deque drops the oldest event. Choose an explicit retention policy or persist records if the full history is required.

## Detection and limits

an empty list, dict, set, `deque`, `OrderedDict` or `defaultdict` bound once at module level, that a function adds to while nothing in the file removes from it.

In a web server, a worker or a warm serverless instance, a module-level container lives as long as the process. The rule reports one that starts empty, is bound once at module level, and that a function adds to (`append`, `add`, `update`, `extend`, `setdefault`, `insert`, or `name[key] = value`). Its related location is the first place a function adds to it.

- Quiet: a container that anything in the file takes from (`pop`, `popitem`, `popleft`, `clear`, `remove`, `discard`, `del name[key]`), one that a function declares `global` and rebinds, one that starts with items, one bound twice at module level, `deque(maxlen=...)`, a name that the function binds locally, and additions made only at import time (outside any function).
- It cannot tell a registry with a fixed set of keys, which is fine, from a store that grows per request. That is why it is an Info. On the standard library it reported 41 such containers, mostly caches keyed by type and registries.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.module-growth`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.module-growth": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.module-growth] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
