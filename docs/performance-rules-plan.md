# Plan: performance and data-engineering gaps

**Status:** Phase 1 is implemented in version 1.6.0 (2026-12-09), with the CPU group named `cpu-bound`
instead of `cpu-bound`, and one refinement found while checking real code: `toPandas()` right after
`limit(n)` is not reported. Phase 2a (`pmg_check --exclude` and the policy key `exclude`, `pmg_profile.py -m`, the profile written
on SIGTERM, line data kept when the guard is interrupted) is implemented in version 1.7.0. Phase 2b
(several `--root` folders, the interpreter per workspace folder with a `.venv` fallback, and advice on
memory kept by the allocator) is implemented in version 1.8.0. Phase 3 started in version 1.9.0 with
phase 1 of the service plan (service mode); the rest of that plan is not implemented.

## Goal

Python Memory Guardian finds memory problems well. A performance engineer and a data engineer also lose
time to row-by-row pandas code, Python UDFs, network calls without a timeout, clients built in loops and
module-level state that grows in long-running services. This plan adds rules for the gaps that can be
detected reliably from one file, fixes the tool gaps that the two example repositories exposed, and
defers the rest with the reason.

## How the candidates were checked

Each candidate rule was written as a small prototype detector with Python's `ast` module and run,
read-only, over five bodies of code. Samples of every result were read to judge whether a hit is a real
problem.

| Corpus | Python files | Kind of code |
|---|---|---|
| Integration framework (`example_docker_file`) | 104 | data framework: Azure, Databricks, SQLAlchemy, FastAPI |
| Integration catalogue (`example_docker_file`) | 816 | about 45 API-to-database integrations, with tests |
| Python Memory Guardian `src/python` | 34 | this project |
| Python 3.13 standard library | 1,720 | large, mature code: a false-alarm check |
| Python Memory Guardian `examples/` and `tests/fixtures/` | 36 | pandas, Polars, PySpark and deliberate leaks |

### Results

| Candidate | Framework | Catalogue | PMG | Stdlib | What the samples showed | Decision |
|---|---|---|---|---|---|---|
| `requests.*` call without `timeout` | 2 | 28 | 0 | 0 | every sample real (`requests.get(url)` in ingest steps) | **Phase 1** |
| Module-level list or dict grown by a function, never shrunk | 1 | 0 | 0 | 39 | framework: the FastAPI `tasks` store is never cleared; fixtures: both deliberate leaks found; stdlib: registries with a fixed set of keys | **Phase 1**, Info level |
| Mutable default that the function mutates | 0 | 0 | 0 | 14 | classic bug; no false alarms seen | **Phase 1** |
| Whole storage object read: `.readall()`, `["Body"].read()` | 1 | 0 | 0 | 10 | framework: whole blob read in `blob.py`; stdlib: `readall` implementations on `self` (excluded in the rule) | **Phase 1**, Info level |
| `datetime.strptime` inside a loop | 4 | 7 | 0 | 0 | framework tries each date format on every value | **Phase 1**, Info level |
| pandas `iterrows()` | 0 | 0 | 0 | 0 | 1 hit in a fixture; the method name exists only in pandas | **Phase 1** |
| pandas `apply(..., axis=1)` | 0 | 0 | 0 | 0 | none in these corpora; exact by name and argument | **Phase 1** |
| Polars `map_elements` | 0 | 0 | 0 | 0 | none in these corpora; exact by name | **Phase 1** |
| PySpark `udf` (not `pandas_udf`) | 0 | 0 | 0 | 0 | 1 hit in `examples/profiling-workloads/pyspark_example.py` | **Phase 1** |
| Spark `toPandas()` | 0 | 0 | 0 | 0 | none in these corpora; exact by name | **Phase 1** |
| `to_dict("records")` | 0 | 0 | 0 | 0 | none in these corpora | **Phase 1**, Info level |
| Client built inside a loop (`create_engine`, `boto3.client`, `requests.Session`, ...) | 0 | 0 | 0 | 0 | none; the narrow form has no false alarms by construction | **Phase 1** |
| Client built inside any function | 10 | 6 | 0 | 0 | factory functions that return an engine: not a problem | dropped; only the loop form ships |
| Query call inside a loop (`execute`, `query`, ...) | 8 | 82 | 0 | 27 | DDL statements run once per table, test setup: loops that are intended | **deferred** |
| `json.load` of a whole file | 0 | 44 | 1 | 5 | small configuration files; size is unknown without running | **deferred** |
| Nested regex quantifier (ReDoS) | 1 | 1 | 0 | 8 | `(\.[^.]+)+$` is flagged but safe; needs ambiguity analysis | **deferred** |
| f-string in `logger.debug` | 82 | 17 | 0 | 0 | 79 of 99 outside tests format only plain names: cheap | **dropped**; Ruff `G004` and Pylint `W1203` cover it |
| Executor or pool created without `with` | 0 | 0 | 0 | 22 | standard-library tests only | **deferred** |
| Loop over `.values` or `.to_numpy()` | 0 | 0 | 0 | 5 | too weak a signal | **deferred** |

No file in `example_docker_file` was written during these checks.

## Phase 1: new static rules

Two new rule groups are proposed, because the existing groups name memory effects. Their names need
approval.

- `cpu-bound.*`: work done one Python object at a time where a vectorized or engine-native form exists.
- `io-wait.*`: time lost waiting on the network or on a connection.

| Code | Level | Reports | Does not report |
|---|---|---|---|
| `cpu-bound.pandas-iterrows` | Warning | any `X.iterrows()` | `itertuples()` |
| `cpu-bound.pandas-apply-rows` | Warning | `X.apply(f, axis=1)` or `axis="columns"` | `apply` on a column (`axis=0`, or no `axis`) |
| `cpu-bound.polars-map-elements` | Warning | `X.map_elements(...)` | native expressions |
| `cpu-bound.spark-python-udf` | Warning | `pyspark.sql.functions.udf` as a call or decorator | `pandas_udf` |
| `cpu-bound.strptime-loop` | Info | `datetime.strptime` inside a loop | a call outside a loop |
| `memory-swell.spark-to-pandas` | Warning | `X.toPandas()` | `toLocalIterator()` |
| `memory-swell.to-dict-records` | Info | `X.to_dict("records")` or `orient="records"` | other `orient` values |
| `memory-swell.module-growth` | Info | a module-level empty `list`, `dict`, `set`, `deque` or `defaultdict` that a function grows (`append`, `add`, `update`, `extend`, `setdefault`, item assignment) and nothing shrinks (`pop`, `clear`, `del`, `remove`, rebinding through `global`) | `deque(maxlen=...)`; a container that is ever shrunk |
| `memory-swell.mutable-default` | Warning | a `[]`, `{}`, `set()`, `list()` or `dict()` default that the function grows | a mutable default that is only read |
| `text-inflation.whole-object` | Info | `.readall()`, and `.read()` on `X["Body"]` (boto3) | `self.readall()` |
| `io-wait.http-no-timeout` | Warning | `requests.get/post/put/patch/delete/head/options/request` without `timeout=` | a call that passes `**kwargs`; `httpx` (it has a default timeout) |
| `io-wait.client-in-loop` | Warning | `create_engine`, `boto3.client`, `boto3.resource`, `requests.Session`, `httpx.Client`, `pymongo.MongoClient`, Azure `BlobServiceClient` created inside a loop | the same calls outside a loop |

All twelve use what the visitor already tracks: the loop depth, function scopes, import aliases and call
arguments. Only `memory-swell.module-growth` needs a new whole-file pass, which fits beside the existing
`list_once` pass in both servers.

Work for each rule, in both servers:

1. A `sized` and a `neutral` message in `messages.json`.
2. The Python check in `rules/visitor.py` and the same check in `src/rust/src/visitor.rs`.
3. Evidence strength and fix safety in `RULE_TRAITS` (Python and Rust tables).
4. Positive and negative cases in a fixture under `tests/fixtures/static/`, marked `# expect:`.
5. The code in the policy schema's rule list.
6. The rule in `docs/06-rules.md`, the feature map and `CHANGELOG.md`; a new version number.

## Phase 2: tool gaps found on the example repositories

| Gap | Seen where | Fix |
|---|---|---|
| `pmg_check.py` stops with exit 2 on a template file that is not Python | the catalogue's cookiecutter folder | `--exclude GLOB`, repeatable, and an `exclude` list in `.memory-guardian.json` |
| The profiler cannot start `python -m package` | the framework's container-job runner | `pmg_profile.py -m module [args]` |
| The profiler counts only one root folder as "your code" | framework and integration in two repositories | `--root` repeatable; the editor passes every workspace folder |
| One interpreter setting for a workspace with one `.venv` per integration | the catalogue | make `pythonMemoryGuardian.interpreter` a per-folder setting, and fall back to `<folder>/.venv` when it exists |
| A stopped profile has no per-line data when the memory guard is on | the two-repository service test | keep the child's line data when the guard stops a run by signal |
| `docker stop` loses the profile | the same test | write the profile on SIGTERM |
| Memory that the allocator keeps after Python frees it has no explanation | research | when process memory stays high and traced memory is low, explain allocator retention and name `MALLOC_ARENA_MAX`, jemalloc and worker recycling |

## Phase 3: services

The per-run profiling of services is planned separately in
[service-profiling-plan.md](service-profiling-plan.md).

## Deferred, with what would change the decision

| Candidate | Why it waits | What would make it ready |
|---|---|---|
| Query inside a loop (N+1) | 117 hits, mostly intended loops (one DDL statement per table) | a rule limited to `SELECT` text that uses the loop variable, re-measured; meanwhile the profiler shows the wait time on the query line |
| `json.load` of a whole file | the file size is unknown without running | a profiler hint: a `json.load` line with a large memory peak |
| Catastrophic regex backtracking | a simple pattern check flags safe expressions | an ambiguity check of the kind Dlint uses |
| Executor without `with` | no hit in project code | a corpus that has the pattern |
| Loop over NumPy values | weak signal | type information, which the analyzer does not have |

## Approval needed

1. The two new group names, `cpu-bound` and `io-wait`.
2. Twelve new entries in `messages.json`, in the existing format.
3. Visitor changes in both servers, and a second whole-file pass for `memory-swell.module-growth`.
4. New command-line options: `pmg_check.py --exclude`, `pmg_profile.py -m`, a repeatable `--root`.
5. A per-folder interpreter setting, and a policy key `exclude`.

## Verification after implementation

- The prototype counts above become the expected numbers: run `pmg_check.py` on the same corpora and
  compare. A difference is either a fixed false alarm or a bug.
- `parity_test.py` with `PMG_REQUIRE_RUST=1`: both servers must give the same findings, including the
  run with every expression in parentheses.
- No new finding in `src/python` of this project.
- The packaging test on a real VSIX, and the real VS Code smoke test with both backends.
