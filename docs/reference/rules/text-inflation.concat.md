# Repeated string concatenation

`text-inflation.concat` · **Warning, or Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Each append can copy the text assembled so far. This becomes expensive as output grows.

## Reported example

```python
report = ""
for part in parts:
    report += part
```

## Alternative

```python
report = "".join(parts)
```

Use `join` for strings already available as a sequence. It can materialize an iterator. For a large stream, write pieces to the destination as they arrive. A local string may already be fast on CPython.

## Detection and limits

`s += "..."` on a str inside a loop (bytes excluded). Info when `s` is a function's own local that no nested scope uses and nothing in the loop keeps a second reference to: CPython can then usually append in place. Attributes, items, globals, module level and closures are a warning, as each `+=` copies them. Quiet when `s` starts again on each pass: it is the loop variable or a part of it, or an earlier statement on the way to the `+=` assigns it a new value (an `if` counts when every branch assigns or leaves). Reported once for each string and outermost loop; with a fresh profile the editor shows it at the [hottest `+=`](../../guides/annotations.md#how-a-profile-changes-warnings).

## Configure this rule

Inspect the full diagnostic with `pmg explain text-inflation.concat`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"text-inflation.concat": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[text-inflation.concat] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
