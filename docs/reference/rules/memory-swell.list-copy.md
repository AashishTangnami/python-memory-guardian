# Copying a collection to iterate

`memory-swell.list-copy` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `maybe-incorrect`

Wrapping a collection in `list` makes a shallow snapshot before iteration starts.

## Reported example

```python
def display(values):
    for value in list(values):
        print(value)
```

## Alternative

```python
def display(values):
    for value in values:
        print(value)
```

Keep a snapshot if the loop can change its source or if reading every item before processing the first one is intentional.

## Detection and limits

`for x in list(...)`, or over a list comprehension. Quiet when the loop needs the copy of a collection that exists, also one read through `[...]`, `.items()`, `enumerate` or `filter`: the loop changes it, passes it to a call, or yields or awaits, or the collection is shared (an attribute, a name from outside the function or one that a nested function uses) and the loop calls something other than `len`, `print`, `str` and the like. For a method result such as `list(graph.nodes())`, only a change of the object counts.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.list-copy`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.list-copy": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.list-copy] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
