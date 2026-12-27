# File handles without visible cleanup

`resource-leak.file-handle` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

An exception can leave a file open longer than intended. Repeated calls can consume the process file limit.

## Reported example

```python
def first_line(path):
    source = open(path)
    return source.readline()
```

## Alternative

```python
def first_line(path):
    with open(path) as source:
        return source.readline()
```

Use a context manager when this scope owns the file. If ownership transfers to the caller, document who closes it. Exercise the exception path as well as the successful read.

## Detection and limits

`open(...)`, `io.open(...)`, or `Path(...).open()` without a visible `with` or `close()`. Quiet when the handle leaves the code that opened it: returned, yielded, passed directly to a call (not as `stdin`, `stdout` or `stderr`, of which a child process gets its own copy), stored in an object or container, or given to a wrapper class (`TextIOWrapper(f)`, `closing(f)`) that is itself returned, stored or closed. A handle that a function such as `json.load(f)` only reads is still reported.

## Configure this rule

Inspect the full diagnostic with `pmg explain resource-leak.file-handle`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"resource-leak.file-handle": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[resource-leak.file-handle] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
