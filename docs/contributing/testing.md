# Tests and CI

Run all tests with `npm test`. The tests of the language server's bundled packages ran on Python 3.9, 3.10, 3.12, 3.13 and 3.14. The profiler tests ran on Python 3.9, 3.12 and 3.13. There is no automatic test in a real VS Code window. The project policy ran one time in a real window (VS Code 1.146 on macOS, both servers), with a script that is not in the repository. For container tests, see [What was tested with containers](../guides/containers.md#what-was-tested-with-containers).

## Run tests

```bash
npm test            # compile, parity, then all runtime tests
```

| Command | What it checks |
|---|---|
| `npm run check:contracts` | Compile both JSON Schemas, check the extension settings and detect stale generated constants without writing files |
| `node scripts/py.js tests/profiler/profile_contract_test.py` | Python writer version, CLI and service memory modes, report fields, service metadata, interrupted runs, source hashes and retention thresholds. [Replays completed measurements](../../tests/profiler/profile_contract_test.py#L50) after the files disappear and collectors change. |
| `node tests/client/test_contracts.js` | Profile parsing, source freshness, retention decisions and summary evidence from the same fixtures. Run `npm run compile` first |
| `npm run test:parity` | the Python and Rust servers produce **identical** diagnostics over real LSP, on every rule fixture × 4 interpreter profiles, with explicit `# expect:` markers. It also analyses functions of thousands of statements, which must be answered within 30 s (`long_function_checks`). It runs the source shape checks (`shape_checks`): every rule fixture again with a pair of parentheses around each expression, where both servers must find what the plain file gave, and short texts with carriage-return line ends, a byte order mark, a null character and expressions of up to 5,000 chained parts, where a server that cannot analyse a document must still answer for the next one. Then it runs the [project policy](../08-project-policy.md) checks (`policy_checks`) on each server and compares the two: the levels, rejected suppressions and messages that `policy_cases.py` states in its `# next:` comments, which policy file applies to a document, and the exact text of the message for an invalid policy. This npm command builds Rust first; a build failure stops the comparison. `python tests/static/parity_test.py --policy-only python` (or `rust`) runs only the policy checks on one server |
| `node scripts/py.js tests/static/policy_test.py` | the Python side of the project policy without a server: every problem string of `policy_invalid.policy.json` in order, the suppression-comment parser, levels, declared rules and name lists through `analyze`, selection by folder, that the editor schema lists exactly the rule codes and groups and that its starter snippet loads without a problem, and `pmg_check.py` (exit status 0, 1 and 2, text and JSON output, the result line, the current folder as the default path, nearest policy file, `--policy`, `--fail-on`, a file that is nested too deeply, and equivalent output from the [standalone files](../08-project-policy.md) under `python -S`). An [isolated import test](../../tests/static/policy_test.py#L247) checks that the rules and CLI leave `sys.path` alone and load no server dependencies. |
| `node scripts/py.js tests/static/cli_test.py` | the `pmg` command of the [Python package](python.md), run from the checkout as `python -m memory_guardian`: version, usage, `check` against `pmg_check.py`, the concise lines and the `short` text of every rule, `explain`, `profile` with its arguments, exit status and recorded command, `service-path`, `lsp` without its packages, and the import path that a profiled program sees. It does not build or install the wheel. |
| `node scripts/py.js tests/static/report_test.py` | `pmg report` and the summary that ends `pmg profile`: every line of the summary of a known profile, absent values, notes, source text only for an unchanged file, the contract fixtures, the HTML page as text (profile, freshness, baseline, nonce, escaping, no network address), the command and its exit status, and real runs with and without the guard |
| `node scripts/py.js tests/static/server_lifecycle_test.py` | Exercises the [Python LSP adapter](../../src/python/memory_guardian/lsp.py#L69) with a simulated workspace. Checks UTF-16 ranges, related information, evidence, document versions, invalid and clean source, close events, probe fallback, release versions and the check that runs before an upload to PyPI (`scripts/ci/publish_check.py`). |
| `node scripts/py.js tests/profiler/stop_and_module_test.py` | a profiled HTTP server under load, stopped with Ctrl+C or SIGTERM with and without the memory guard, still writes line data (exit 130, or 143 for SIGTERM without the guard); `-m` runs a module and a package as `python -m` does. The [launcher check](../../tests/profiler/stop_and_module_test.py#L172) covers traceback depth, optional imports and the target exit code. The signal tests are skipped on Windows. When a signal test fails while its program still runs, [`stop_with_its_program`](../../tests/profiler/stop_and_module_test.py#L74) kills the profiler and the program: under the memory guard the program is in a session of its own, and a program left alive keeps the pipes of the test open. |
| `node scripts/py.js tests/profiler/service_test.py` | service mode: a threaded HTTP server started with only the `PMG_PROFILE*` variables and `PYTHONPATH` writes one profile per request of its pipeline function, samples only the calling thread, counts a concurrent call, profiles a call that raises, async functions and static methods, and still runs a `sitecustomize` it hides |
| `node scripts/py.js tests/profiler/service_environments_test.py` | service mode in standard-library stand-ins: an asyncio server shaped like uvicorn with FastAPI (sync work in `async def`, an async entry, thread-pool work), a reloader child process, a function host that replaces or extends `PYTHONPATH` and the `site-packages` remedy (it creates a `venv` without pip), the editor's parser and path mapping on the profile (needs node and `npm run compile`; skipped otherwise), and `;` root separators |
| `node scripts/py.js tests/profiler/profiler_regression_test.py` | Checks [capture order and failure cleanup](../../tests/profiler/profiler_regression_test.py#L38), attribution, snapshot budgets, bookkeeping, timeline stacks, source hashes and single-function tracing. |
| `node scripts/py.js tests/profiler/profiler_test.py` | profiler accuracy on workloads with known answers: time classification, leak detection, holder naming, routine snapshot budget (10% cap; peak-capture snapshots have their own budgets) |
| `node tests/client/test_model.js` | editor-side logic: staleness, hot/cold rules, labels, messages, validation. Uses the profiles written by the profiler tests, so run it after them. Transient-memory label assertions use explicit peak values because sampling can miss short-lived buffers; measured retention checks still use the actual profile |
| `node tests/client/test_report.js`, `test_compare.js`, `test_summary.js` | pure report controls and message contents, display limits, run comparison and the run summary against its schema |
| `node tests/client/test_summary_writer.js` | Runs the [summary writer](../../src/typescript/summary/writer.ts#L22) in plain Node with a simulated clock and temporary files. Checks run selection, schema validation and serialized output for the shared fixtures. |
| `node tests/client/test_report_standalone.js` | the report page of the pip package: `report_page.html` is the build of the current sources (run `npm run build:report` after a change in `src/typescript/report`, `compare` or `profile`, and commit the file), the answers of [its host](../../src/typescript/report/standalone.ts#L43) on a stand-in page, and the two scripts of the built page in a context without Node globals |
| `node tests/client/test_report_view.js` | [report adapter](../../src/typescript/report/view.ts#L18) with a simulated VS Code panel and temporary files. Tests navigation, rejected controls, baseline changes, error recovery and reuse of the comparison by the summary. |
| `node tests/client/test_editor_events.js`, `test_extension_lifecycle.js`, `test_report_entry.js` | editor events, lifecycle and the JSON-tab entry with a simulated VS Code. Checks [summary inputs](../../src/typescript/profiling/summaryInputs.ts#L19), the 500 ms delay and cancellation across profile changes. |
| `node tests/client/test_run_options.js` | argument parsing, cursor scope and [local and container command construction](../../src/typescript/profiling/launch.ts#L36) in plain Node, including flags, path mappings, working directories and literal target arguments |
| `node tests/client/test_policy.js` | the policy files the client sends to the server (workspace roots, parent folders and searched files; folder URI, shown path, the 1 MB limit, an unreadable file skipped, the search timeout), the file and folder events that restart the server, the one later read that finds a file changed before the watcher ran, the structure of the editor schema, and that a profile does not change a level set by the policy while it still adjusts a default one, also after a refresh |
| `node tests/client/test_interpreter_roots.js` | the virtual environment a profiled file runs on (nearest `.venv` or `venv` up to its workspace folder, POSIX and Windows layouts), the `--root` list for the profiler (container mode leaves out unmapped folders), and when the report and summary show memory kept by the allocator |
| `node tests/client/test_container.js` | container path mapping and a [run through the production launcher](../../tests/client/test_container.js#L92). The test checks the arguments Python recorded and maps the resulting profile back to host paths. It uses a path alias by default or Docker with `PMG_CONTAINER_TEST=docker`. |
| `node tests/client/test_staging.js` | writes into `.pmg/`: stale profiler files removed, user files kept, symbolic links, hard links and pipes at a helper's path replaced and never followed or read (the pipe case runs in a child process with a timeout, so a regression fails instead of hanging), a linked `.pmg` refused, `writeFileAtomic` replacing a link at its target |
| `node tests/client/test_pmg_writes.js` | checks safe writes to `.pmg`, summary deletion with a linked folder, warning recovery, argument prompts and cancellation. Captures the local and container [profiler tasks](../../src/typescript/profiling/runner.ts#L81) with a simulated VS Code API. The container test stages files without running Docker. |
| `npm run test:wheel` (or `python tests/packaging/wheel_test.py [--with-lsp] [path/to/wheel]` after `npm run build:python`) | the wheel of the [Python package](python.md): exactly the package files and no dependency in the archive; then, installed with `pip --no-index` in a new virtual environment of the interpreter that runs the test, `pmg check`, `pmg profile` and service mode against the same commands from the checkout. `--with-lsp` installs the `lsp` extra from the package index and runs an LSP session. It needs uv to build, and no other set-up. Not part of `npm test`; CI runs it after the VSIX check |
| `python tests/packaging/package_test.py path/to/extension.vsix` | a packaged VSIX: runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Not part of `npm test`; see [release steps](releases.md#release-steps) |
| `npm run test:acceptance` | compile, fresh Rust build and parity, then saved-artifact acceptance checks and overhead measurements. The runner verifies the reused Rust build is current. Exit 1 means failed cases; exit 2 means incomplete coverage. Add `--gate regression` to the runner to exit 0 when only documented coverage limits or an unrequested overhead run keep criteria from passing (CI uses this) |
| `npm run test:guard` | independent growth/fixed and GIL/descendant-pressure witnesses, memory-budget enforcement, [simulated Linux child limits](../../tests/guard/memory_guard_test.py#L30) and report validation. Unsupported OS cases exit 2 and remain incomplete; OS RSS observations require process visibility. On Windows three cases need POSIX process groups or job objects and are always skipped, so `memory_guard_test.py` exits 2 there; the platform workflow accepts exit code 2 for this step on Windows only, and a failed case (exit 1) still fails the job |
| `npm run benchmark:native` | a native-retention benchmark: baseline vs time-only, fast and precise (three runs each), with diagnosis checks. Writes `.pmg/benchmark.json`; not part of `npm test` |

The schema check and both contract tests run at the start of `npm run test:runtime` and as separate [CI steps](../../.github/workflows/validate.yml). You can run these checks without opening an editor, installing Memray or generating profiles in `tests/profiler/out`.

The [contract fixtures](../../tests/fixtures/contracts/) use fixed paths, times and process IDs. Keep omitted fields, explicit `null` and measured zeroes distinct. Review changes to the [recorded differences between Python and TypeScript](../feature-map.md#run-summary) before updating expected values. The separate `test_summary.js` suite checks profiles from live workloads and the summaries built from them.

For a rule change, build Rust first and require the comparison:

```bash
npm run build:rust
PMG_REQUIRE_RUST=1 npm run test:parity
```

The [acceptance suite](acceptance.md) adds independent positive and corrected-negative witnesses for memory, GC, structure costs and concurrent conflicts. It preserves commands, outputs and profile artifacts, separates unsupported observations from passes, and measures runtime and peak RSS against a baseline with budgets set before the run. These fixtures assess measurement limits as well as rule recognition; they do not add capabilities to PMG. Each run writes its report, with the recorded environment and results, to `.validation/` (local, not tracked by git).

A failing check in `profiler_test.py` stops the later JavaScript tests, because `npm test` chains them with `&&` (CI runs each suite as its own step).
`profiler_test.py` checks the off-CPU lines of `workload.py` against the wall time that the fixture measures for its own sleeping calls (`PMG_WORKLOAD_WALL`), because a CI host can oversleep. `sorted()` blocks the sampler, so its last sample can arrive after the next line has started. A pause of 50 ms after it in `workload.py` takes that sample, which otherwise could make the `time.sleep(0.8)` line look like native time. A failure of that check prints the measured python, native and system times. It skips the python/native split checks when the measured timer overshoot (`sleep_overhead_s`) is above four switch intervals, because the GIL signal is then smaller than the timer jitter. Below that limit it takes 40 idle 10 ms sleeps and skips the checks for lines 7 and 12 when 10 or more of them differ from that overshoot by half a switch interval or more: a coarse timer can produce a low baseline by chance (at utility priority on macOS, 11 of 24 runs, with a wrong split in 8). The `sorted()` check on line 16 still runs when the profile has an entry for line 16, because that call holds the GIL for 250 ms or more. The sampler can read a thread's frames only while it holds the GIL, so a starved sampler can take no sample on that line. The script then prints `NOT OBSERVED L16 ...` (on GitHub also as a warning annotation on the run page), counts it in its last line and continues; it is neither a pass nor a failure, and the exit code stays 0. A separate check fails if the profile's `sampler_error` is set. The classification of a held GIL is fixed with scripted clocks in `test_gil_holding_call_is_native_from_scripted_timings` (`profiler_regression_test.py`). The stack test in `profiler_regression_test.py` gives each call path a 0.4 s sleep, so that a sampler slowed by 40–108 ms of timer overshoot still records every path.

`profiler_test.py` writes the profiles in `tests/profiler/out/` that `test_model.js` and `test_summary.js` read, so a crash in it shows as three failed steps. Client tests also run on Windows, with CRLF sources and backslash paths: pass the host type to `toLocal` and `toContainer` explicitly when a test fixes it, and look up `ProfileIndex` maps through `normPath`.

## Memory guard witnesses

`memory_guard_test.py` first measures retained growth and a corrected workload independently, then checks protection and corrected execution. It also tests GIL starvation, native mapping growth, child-process pressure, invalid budgets, abrupt exit and unavailable observations. `test_memory_guard.js` checks evidence validation, comparison semantics and container artifact paths; the container-path test stages the files with the extension's own `stageProfiler`. Skipped platform cases are incomplete.

- **Free-threaded builds.** The corrected-run ceiling is 96 MiB per process instead of 64 MiB: mimalloc keeps freed pages resident, but the amount stays flat as the work grows, so the run is still bounded and stays below the 256 MiB test budget.
- **Controlled counters** verify the reserve and reader-loss policy with real child cleanup. These tests do not claim to exhaust the host's available memory.
- **Pressure witnesses** fill retained buffers with data, because payload size alone does not establish physical RSS growth for zero-filled pages. The tests verify OS peak RSS before treating a workload as a positive pressure case.
- **Growth witnesses** require the small input below the budget, the large input above it, three times the retained payload, and a fixed variant below the budget. They do not require a fixed payload-to-RSS conversion: residency is an OS observation.
- **Guard off.** The full-trace accuracy workloads and the 300,000-dictionary bookkeeping regression disable the guard explicitly to obtain complete attribution traces; their workloads and memory assertions remain unchanged. Separate guard fixtures verify resource-budget stops, including profiler costs. A budget stop is not a failure of allocation attribution.

## Lint and CI jobs

The separate [documentation job](documentation.md#check-a-change) runs `python scripts/check_docs.py` and builds the site with `mkdocs build --strict` on Python 3.13. It requires no extension build. On pushes to `main`, [Publish documentation](documentation.md#publish-to-github-pages) depends only on this job and can finish while runtime tests are still running.

Install `requirements-quality.txt` and npm development dependencies, then run
`npm run lint`. It checks source layout and JSON syntax, TypeScript types,
ESLint correctness rules, Ruff import/executable-code rules and Rust Clippy
with warnings as errors. The layout check preserves this repository's compact
style and rejects trailing whitespace, tab indentation and missing final
newlines. It does not reflow whole files. Ruff exceptions apply only to four
intentional static-analysis inputs; runtime checks remain linted. The platform
workflow runs these checks before tests.

Install `requirements-acceptance.txt` in the test interpreter for live capture on Linux or macOS.
Run `node scripts/py.js tests/profiler/allocation_backend_test.py` to exercise Memray.
The suite runs the workload independently, then checks the capture and the corrected
workload. Without Memray, the runtime suite skips the capture tests and acceptance
records incomplete coverage. `test_allocation_model.js` checks the consumer contract.

`.github/workflows/validate.yml` runs on pushes to `main`, on every pull request and by hand
(one run per PR push; a newer push cancels the older run). A runtime job stops after 45 minutes, so a test that never ends cannot hold a runner for hours. The runtime job sets `PMG_PYTHON=python`, so `scripts/py.js` uses the setup-python interpreter. It defines runtime/package checks on Python
3.9 and 3.13 on Linux only (the VSIX, then the wheel of the pip package with `wheel_test.py`). The Linux 3.9 job is pinned to `ubuntu-24.04`, because
setup-python has no 3.9 build for newer `ubuntu-latest` images. Every job runs the suites of
`npm test` as separate steps, so one failure does not hide the result of later suites.

Five runtime jobs are switched off in the workflow, as comment lines in its matrix: Windows 3.9 and
3.13, macOS Intel 3.9, macOS ARM 3.13 and free-threaded 3.13t on Linux. In run 11 (`f045fe9`) the
first four failed or did not end, and the cause on Windows and on macOS Intel is not known. So no
workflow checks macOS, Windows or a free-threaded build. The steps of the job that apply only to
Windows or to the free-threaded build are still there. The text below about the free-threaded job
describes what the tests do on such a build.

On the free-threaded job, checks of sampled time print `SKIP` (the profiler samples no time per
line on free-threaded builds); `stop_and_module_test.py`, `service_test.py` and
`service_environments_test.py` leave out their checks of sampled lines there (`SAMPLED`) and check
that each profile states `stack_sampling.active: false`; on such fixtures `test_model.js` and
`test_summary.js` check only that the profiles parse, the summaries match the
schema and both explain the missing time. Memray is not installed (no 3.13t
wheel). Two limits differ on free-threaded builds, measured on 3.13.3t:
`memory_guard_test.py` allows a corrected run 96 MiB (two workers 192 MiB)
instead of 64 MiB, because mimalloc keeps about 50 MiB of freed pages resident
(flat at 70.8 MiB whether the run processes 64 MiB or 1.5 GiB); and
`runtime_acceptance_test.py` expects the GC-pressure workload to run more
collections than the fixed one rather than three times as many, because the
free-threaded collector is not generational (2 against 1 runs, 3000 against 0
cycles collected). The workflow uses the Node 24 majors of the GitHub actions (`checkout`, `setup-node`,
`setup-python` and `upload-artifact` at `v7`); their `v4`/`v5` majors run on the deprecated
Node 20. Tests run on Python 3.9 too, so they use only 3.9 APIs (`diagnostics_test.py` has its
own `AsyncBarrier`, because `asyncio.Barrier` is 3.11+). A container job runs `test_container.js` against real Docker with
`PMG_CONTAINER_TEST=docker` on `python:3.9-slim` and `python:3.13-slim`; set
the same variable locally (and optionally `PMG_CONTAINER_IMAGE`) to run it
with a local Docker; on failure it prints the exec prefix's exit status, stderr
and stdout. A separate acceptance job runs the runner with `--gate regression`:
a failed, skipped or unsupported case blocks it, while criteria that are
partial only because of a documented limit do not. It then runs
`measure_overhead.py` as a non-blocking step, because the preregistered budgets
assume a serial, isolated host; the numbers are saved with the evidence. The
full gate (`npm run test:acceptance`) still requires every criterion and budget. Local validation does not establish matrix success.

`.github/workflows/publish-python.yml`, which is [not in the repository yet](pypi.md), is not a test workflow: it uploads the pip package, to PyPI on a pushed tag `v<version>` and to TestPyPI when started by hand. See [Publish to PyPI](pypi.md).
