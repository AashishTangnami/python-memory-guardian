# Static analysis rules

Choose a code in the [rule index](#rules) to see a reported example, an alternative and the conditions to check before changing your code. Search for a code with the search box or enter `pmg explain CODE` in a terminal. For implementation details, see [static analysis](concepts/static-analysis.md) and [how to change a rule](contributing/changes.md).

## Reading a warning

Each warning starts with *where* and *what*:

```
Service.handle() › `self.history` — ⚠️ RAM Fragmentation …
Repo › `lookup` — ⚠️ Memory Swell: an unbounded cache …
handler() — ⚠️ Single-Threaded Stall: time.sleep() blocks inside `async def` …
```

A warning describes a likely cost or risk in one syntax pattern. It cannot know the input size, ownership across modules, or whether a growing collection is intentional. Profile a representative workload to see whether it costs anything in your program; a profile also raises or lowers its severity (see [using the extension](guides/annotations.md#how-a-profile-changes-warnings)).

To silence one finding, put `# memory-guardian: ignore` on its line:

```python
rows = cur.fetchall()  # memory-guardian: ignore
```

To silence only some rules on that line, name their codes or groups and, if you want, give the reason: `# memory-guardian: ignore[heap-inflation] the table has 20 rows`.

A [project policy](08-project-policy.md) (`.memory-guardian.json`) can change the level of every rule on this page or turn it off, require a reason in these comments, and add rules for calls in your own code. The severities below are the defaults.

## Rules

The diagnostic code is the key in `src/python/memory_guardian/messages.json`. Both language servers (Python and Rust) report the same codes with the same text. On the command line, `pmg check` prints a one-line summary of each finding with the code in brackets, and `pmg explain CODE` prints the whole text of that rule ([check from the command line](reference/cli/check.md#run-it)).

| Code | Default | What to look for |
|---|---|---|
| [`heap-inflation`](reference/rules/heap-inflation.md) | Warning | Fetching all database rows |
| [`pointer-chasing`](reference/rules/pointer-chasing.md) | Warning | Object columns in pandas |
| [`cyclic-reference`](reference/rules/cyclic-reference.md) | Info | Back references in a loop |
| [`gc-cycle-risk`](reference/rules/gc-cycle-risk.md) | Info | Cycles with finalizers |
| [`ram-fragmentation.append`](reference/rules/ram-fragmentation.append.md) | Warning | A new container for every row |
| [`ram-fragmentation.no-slots`](reference/rules/ram-fragmentation.no-slots.md) | Info | Per-instance attribute storage |
| [`text-inflation.concat`](reference/rules/text-inflation.concat.md) | Warning, or Info | Repeated string concatenation |
| [`text-inflation.whole-file`](reference/rules/text-inflation.whole-file.md) | Warning | Reading every line at once |
| [`text-inflation.whole-object`](reference/rules/text-inflation.whole-object.md) | Info | Reading a whole stored object |
| [`memory-swell.list-arg`](reference/rules/memory-swell.list-arg.md) | Warning | A list passed to a reduction |
| [`memory-swell.list-copy`](reference/rules/memory-swell.list-copy.md) | Warning | Copying a collection to iterate |
| [`memory-swell.list-once`](reference/rules/memory-swell.list-once.md) | Info | Lists consumed once |
| [`memory-swell.method-cache`](reference/rules/memory-swell.method-cache.md) | Warning | A cache that retains instances |
| [`memory-swell.unbounded-cache`](reference/rules/memory-swell.unbounded-cache.md) | Info | A cache without an eviction limit |
| [`memory-swell.deepcopy-loop`](reference/rules/memory-swell.deepcopy-loop.md) | Warning | Deep copies in a loop |
| [`memory-swell.recompile-loop`](reference/rules/memory-swell.recompile-loop.md) | Info | Repeated regular expression setup |
| [`memory-swell.setdefault-loop`](reference/rules/memory-swell.setdefault-loop.md) | Info | Unused default lists |
| [`memory-swell.list-extend-loop`](reference/rules/memory-swell.list-extend-loop.md) | Info | Temporary lists passed to extend |
| [`memory-swell.concat-loop`](reference/rules/memory-swell.concat-loop.md) | Warning | Rebuilding a table on every iteration |
| [`memory-swell.unbounded-queue`](reference/rules/memory-swell.unbounded-queue.md) | Info | Queues without backpressure |
| [`memory-swell.fork-start-method`](reference/rules/memory-swell.fork-start-method.md) | Info | Forking a large Python process |
| [`memory-swell.spark-to-pandas`](reference/rules/memory-swell.spark-to-pandas.md) | Warning | Collecting a Spark table on the driver |
| [`memory-swell.to-dict-records`](reference/rules/memory-swell.to-dict-records.md) | Info | Building a dictionary per record |
| [`memory-swell.module-growth`](reference/rules/memory-swell.module-growth.md) | Info | Process-wide collections that grow |
| [`memory-swell.mutable-default`](reference/rules/memory-swell.mutable-default.md) | Warning | Mutable defaults shared across calls |
| [`resource-leak.file-handle`](reference/rules/resource-leak.file-handle.md) | Warning | File handles without visible cleanup |
| [`task-retention.asyncio-task`](reference/rules/task-retention.asyncio-task.md) | Warning | Discarded background tasks |
| [`frame-retention.stored-exception`](reference/rules/frame-retention.stored-exception.md) | Info | Exceptions that retain stack frames |
| [`single-thread-stall.async-blocking`](reference/rules/single-thread-stall.async-blocking.md) | Warning | Blocking an event loop |
| [`single-thread-stall.list-membership`](reference/rules/single-thread-stall.list-membership.md) | Warning | Repeated list membership tests |
| [`single-thread-stall.cpu-thread`](reference/rules/single-thread-stall.cpu-thread.md) | Info | Python loops in worker threads |
| [`cpu-bound.pandas-iterrows`](reference/rules/cpu-bound.pandas-iterrows.md) | Warning | Iterating over pandas rows |
| [`cpu-bound.pandas-apply-rows`](reference/rules/cpu-bound.pandas-apply-rows.md) | Warning | Row-wise pandas apply |
| [`cpu-bound.polars-map-elements`](reference/rules/cpu-bound.polars-map-elements.md) | Warning | Python callbacks in Polars |
| [`cpu-bound.spark-python-udf`](reference/rules/cpu-bound.spark-python-udf.md) | Warning | Python UDFs in Spark |
| [`cpu-bound.strptime-loop`](reference/rules/cpu-bound.strptime-loop.md) | Info | Parsing timestamps in a loop |
| [`io-wait.http-no-timeout`](reference/rules/io-wait.http-no-timeout.md) | Warning | HTTP requests without a timeout |
| [`io-wait.client-in-loop`](reference/rules/io-wait.client-in-loop.md) | Warning | Recreating clients inside a loop |

These rules follow the [functools](https://docs.python.org/3/library/functools.html), [copy](https://docs.python.org/3/library/copy.html), [re](https://docs.python.org/3/library/re.html), [asyncio task](https://docs.python.org/3/library/asyncio-task.html), and [gc](https://docs.python.org/3/library/gc.html) documentation. The regex rule is limited to literal `re.compile` calls: Python already caches recent patterns passed to `re.match` and related functions. Ordinary `setdefault` grouping, `list.append`/`extend`, and a `__del__` method alone are not treated as leaks; the added rules require a specific extra allocation or back reference. Modern Python generally collects cycles with finalizers, so `gc-cycle-risk` describes delayed cleanup rather than an inevitable leak.

### Evidence strength and fix safety

Severity says how much the pattern costs if the finding is right. Two more values in each diagnostic's `data` say how far to trust it and its advice. They do not change what the editor shows; tools that read the diagnostics can use them.

- `evidence.strength`: `syntactic` means one call or expression decided the finding. `structural` means the rule also checked the code around it in the same file: an enclosing loop, class, `except` block or `async def`, or how a name is bound and used in its scope. Neither is a measurement; `confidence` stays `static` for both.
- `fix_safety`: the servers apply no edits, so this describes the alternative that the message names. `maybe-incorrect` means a local rewrite of the reported code that usually keeps its behaviour, but can change it in a case the rule cannot see (for example a list that is iterated twice, or elements that cannot be hashed). `manual` means the alternative changes what the code returns, when it runs, or its design, so only the developer can decide.

| Evidence strength | Fix safety | Rules |
|---|---|---|
| structural | manual | `cyclic-reference`, `gc-cycle-risk`, `ram-fragmentation.append`, `memory-swell.method-cache`, `memory-swell.deepcopy-loop`, `memory-swell.module-growth`, `frame-retention.stored-exception`, `single-thread-stall.cpu-thread`, `cpu-bound.strptime-loop` |
| structural | maybe-incorrect | `ram-fragmentation.no-slots`, `text-inflation.concat`, `memory-swell.list-once`, `memory-swell.recompile-loop`, `memory-swell.setdefault-loop`, `memory-swell.list-extend-loop`, `memory-swell.concat-loop`, `resource-leak.file-handle`, `single-thread-stall.async-blocking`, `single-thread-stall.list-membership`, `memory-swell.mutable-default`, `io-wait.client-in-loop` |
| syntactic | manual | `heap-inflation`, `pointer-chasing`, `memory-swell.unbounded-cache`, `memory-swell.unbounded-queue`, `memory-swell.fork-start-method`, `memory-swell.spark-to-pandas`, `memory-swell.to-dict-records`, `text-inflation.whole-object`, `cpu-bound.pandas-iterrows`, `cpu-bound.pandas-apply-rows`, `cpu-bound.polars-map-elements`, `cpu-bound.spark-python-udf` |
| syntactic | maybe-incorrect | `text-inflation.whole-file`, `memory-swell.list-arg`, `memory-swell.list-copy`, `task-retention.asyncio-task`, `io-wait.http-no-timeout` |

The table is `RULE_TRAITS` in `src/python/memory_guardian/rules/tables.py`, mirrored in `src/rust/src/tables.rs`. A code that is missing from it reports `syntactic` and `manual`, the weaker claim in both fields.

### What the newer rules report, and what they leave alone

For detection limits and examples, see [stored exceptions](reference/rules/frame-retention.stored-exception.md), [queues](reference/rules/memory-swell.unbounded-queue.md), [fork](reference/rules/memory-swell.fork-start-method.md) and [repeated concatenation](reference/rules/memory-swell.concat-loop.md).

### Performance and data-engineering rules

These rules report work done one Python object at a time where the library offers a faster form (`cpu-bound`), time spent waiting on the network or on new connections (`io-wait`), and data pulled into memory as a whole. They match calls by name after import aliases are resolved, in one file; they do not know the size of the data.

**`cpu-bound.*`.** `iterrows()`, `apply(..., axis=1)`, Polars `map_elements()` and a Spark Python `udf` all call Python code once per row or value. A matching method name may belong to another library. Check the receiver and the number of rows. `strptime` is implemented in Python, so it is reported only inside a loop or comprehension.

- Quiet: `itertuples()`, `apply` without `axis=1` (also `axis=True`, which is a bool), `map_batches()`, `pandas_udf`, and `strptime` outside a loop.

**`text-inflation.whole-object` and `memory-swell.to-dict-records`, `memory-swell.spark-to-pandas`.** Each loads a whole data set into Python objects at once: a stored object as one `bytes` value, a DataFrame as one dict per row, a Spark DataFrame in the driver. They are Info, except `toPandas()`, which is a common cause of driver out-of-memory errors.

### Structure warnings and compatible alternatives

Structure warnings are static candidates. They do not measure target object counts, allocation volume, traversal time or hardware cache misses. Sized messages quote synthetic interpreter probes; those sizes do not describe the target query or class. The object-dtype rule requires explicit dtype evidence because a pandas import or loader can produce compact numeric or extension arrays. It does not infer dtypes from a file or follow subsequent dtype changes across modules.

Every LSP diagnostic includes `data` metadata (`schema_version` 3) with its category, severity, `status="potential"`, `confidence="static"`, source-span syntax evidence, and two ratings: `evidence.strength` and `fix_safety` (see [Evidence strength and fix safety](#evidence-strength-and-fix-safety)). Workload, measured impact and trace artifact are `null` with explicit `unavailable` markers. Static analysis cannot provide runtime evidence from an editor buffer. Both backends use the same metadata contract, and parity tests compare it as well as the message and source range.

A cursor creates Python row objects as it advances, but iteration alone does not retain the whole result. The eager-result warning therefore applies to `fetchall()` only. Cursor iteration or bounded `fetchmany()` is a compatible alternative only when one-pass access meets the program's contract.

A set index requires hashable values with stable hash/equality, compatible duplicate semantics, and synchronization with list mutations. Keep the original list when order or unhashable values are required. Slots require fixed attributes and compatible inheritance, serialization, `__dict__` access and weak references. Columnar alternatives must preserve ordering, mutability, mixed values, null handling and the required access pattern. The analyzer cannot prove these contracts from syntax; the messages state the conditions rather than promise a safe automatic replacement.

`tests/fixtures/static/static_semantics_cases.py` supplies exact positive and negative syntax expectations to both language servers. `tests/static/static_regression_test.py` executes eager/streamed SQL and object/numeric pandas fixtures before it checks diagnostics, and exercises set/slots compatibility failures independently. Build the Rust server before the parity checks so changes to the embedded message catalog are tested.

### When the thread rule fires, and when threads are fine

The rule looks at what the target function does with the data it's given:

- It **fires** when the function (defined in the same file) runs a Python-level loop over its own inputs, makes no I/O or GIL-releasing native calls, and the interpreter has the GIL.
- It **stays silent** in these cases:
  - I/O-bound work: network, files, database, subprocesses.
  - Native libraries that release the GIL: hashlib, zlib, NumPy, Polars, PyArrow, DuckDB, SciPy.
  - Loops that don't depend on the input.
  - Lambdas or functions defined elsewhere, since it won't guess what they do.
  - Free-threaded interpreters.

## Version awareness

At startup the extension runs `src/python/memory_guardian/probe.py` on your interpreter (inside the container in container mode). The probe **measures** object sizes, reads the runtime GIL state, and identifies the memory allocator. Messages quote those numbers; anything the probe can't determine falls back to wording without numbers. Nothing is hard-coded per Python version. To see what was detected, open **View → Output → Python Memory Guardian**:

```
Interpreter profile: {"py_version": "3.12.3", "gil_state": "enabled", "int_size": 28, ...}
```

Each VS Code window probes its own interpreter, so sizes quoted in messages follow that interpreter.

## Sources

- docs.python.org:
  - What's New 3.12 (PEP 623); What's New 3.14 and `multiprocessing` (start methods)
  - Language reference, the `except` clause (why the `as` name is deleted); `traceback.clear_frames`
  - `queue`, `asyncio` queues (`maxsize`)
  - C-API Memory Management (pymalloc arenas)
  - `tracemalloc`, `sys` (switch interval, `_current_frames`), `threading`
  - Developing with asyncio
  - Programming FAQ ("How do I cache method calls?")
  - Free-threading HOWTO
- peps.python.org: PEP 393, 623, 683, 703, 779.
- pandas API reference, `pandas.concat` (notes); NumPy API reference, `numpy.append`.
- CPython Misc/NEWS 2.5a1 (arena release).
