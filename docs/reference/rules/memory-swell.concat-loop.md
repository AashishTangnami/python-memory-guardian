# Rebuilding a table on every iteration

`memory-swell.concat-loop` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Repeated concatenation copies the growing result into each new one.

## Reported example

```python
import pandas as pd

for part in parts:
    df = pd.concat([df, part])
```

## Alternative

```python
import pandas as pd

df = pd.concat([df, *parts])
```

Check index order, dtypes and empty inputs. For larger-than-memory data, write batches to a sink instead of keeping all pieces until the end.

## Detection and limits

inside a loop, a name rebuilt from itself: `df = pandas.concat([df, part])`, `arr = numpy.append(arr, x)`, or `numpy.concatenate` / `vstack` / `hstack` with the assigned name among the pieces.

`pandas.concat` and `numpy.append` return a new object and copy their inputs. When the result replaces one of the inputs on every iteration, the copying grows with the square of the final size. The pandas documentation says to build a list and concatenate once. Measured with pandas 2.3 on 2,000 chunks of 1,000 rows: 10.8 s in the loop, 0.5 s with one `concat`.

- Reported: only when the assigned name (a plain name or an attribute such as `self.df`) is itself one of the pieces, inside a loop.
- Quiet: `pandas.concat(parts)` after the loop, a result assigned to a different name, `polars.concat` and `pyarrow.concat_tables` (they do not have to copy), and the call outside a loop.
- Not checked: a result that is changed before it is assigned (`df = pandas.concat([df, part]).reset_index()`), keyword pieces (`objs=[...]`), a subscript target, and a chained or annotated assignment.

## Configure this rule

Inspect the full diagnostic with `pmg explain memory-swell.concat-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"memory-swell.concat-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[memory-swell.concat-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
