# Exceptions that retain stack frames

`frame-retention.stored-exception` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `manual`

An exception can keep a traceback and the local variables of every frame along its path.

## Reported example

```python
try:
    process(row)
except ValueError as exc:
    errors.append(exc)
```

## Alternative

```python
try:
    process(row)
except ValueError as exc:
    errors.append(str(exc))
```

Text loses exception type, identity and traceback. If those details matter, extract a structured record or log the traceback before leaving the handler. Bound the number of retained records too.

## Detection and limits

inside `except ... as e`, the exception stored where it outlives the block: `obj.attr = e`, `obj[key] = e`, or `obj.append(e)` / `appendleft` / `add`, also as a direct element of a tuple or list.

An exception keeps its traceback, and the traceback keeps every frame the error passed through, with their local variables. The language reference gives this as the reason Python deletes the `as` name at the end of the `except` block. A stored exception therefore keeps those objects alive: in `tests/fixtures/static-acceptance/stored_exception_positive.py`, 1,000 stored exceptions hold 2.6 MB (each frame has one 2,000-byte local), and storing `str(exc)` instead holds 57 KB.

- Reported: the name stored in an attribute, in a subscript, or with `append`, `appendleft` or `add`, alone or as a direct element of a tuple or list (`errors.append((row, exc))`).
- Quiet: a local name (`last = exc`), `raise ... from exc`, `return exc`, anything derived from the exception (`str(exc)`, `exc.args`, `exc.with_traceback(None)`), a handler that rebinds the name, and a use inside a nested function, lambda or class.
- Not checked: `queue.put(exc)` and `future.set_exception(exc)` (a hand-over, usually short), a keyword argument such as `Result(error=exc)`, a chained or annotated assignment, `sys.exc_info()`, and an outer handler's exception stored from inside a nested `except ... as` block. Each nested `except ... as` block is searched only for its own name, so analysis time does not grow with nesting.
- It can report an exception that is stored only briefly, for example a field that a `finally` block clears. The rule cannot see how long the holder lives, so it is an Info. It can also report a name that only a nested `except ... as` block rebinds, because that block is not searched.

## Configure this rule

Inspect the full diagnostic with `pmg explain frame-retention.stored-exception`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"frame-retention.stored-exception": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[frame-retention.stored-exception] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
