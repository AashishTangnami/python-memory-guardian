# Developer setup

This guide is for working on the extension, its Python and Rust language servers, and its profiler. For product behavior, start with [using the extension](02-using-the-extension.md); for how the parts work, see the [technical description](07-technical-design.md); for where each feature lives in the code, see the [feature map](feature-map.md). Packaging and publishing are in [build, install and release](05-build-and-release.md).

## Prerequisites

| Tool | Version | Purpose |
|---|---|---|
| Node.js and npm | 22+ | TypeScript build, bundle, tests, packaging (`@vscode/vsce@4.0.0` requires Node 22+) |
| Python | 3.9+ | Python server, profiler, tests |
| `uv` | latest | Vendor the pinned Python server dependencies |
| Rust | 1.80+ (optional) | Rust server and full backend parity |
| VS Code | 1.82+ | Extension Development Host |
| VS Code extensions | Python + Python Debugger (`ms-python.debugpy`); rust-analyzer (optional) | Debugging |

The example under `examples/containerized-app/` has a Dev Container configuration. This checkout has no root `.devcontainer/` or `.vscode/` (launch or tasks) folder; set up the tools above on your machine. To run the Linux CI jobs in Docker instead, see [Run the Linux CI jobs in Docker](#run-the-linux-ci-jobs-in-docker).

## One command

```bash
git clone <repo-url> python-memory-guardian
cd python-memory-guardian
./dev.sh          # Linux, macOS, and Git Bash or WSL on Windows
dev.cmd           # Windows Command Prompt; in PowerShell type .\dev.cmd
```

Run the one for your system. Both files start the same script, so they do the same steps and take the same options; `npm run dev` starts it too. The command needs Node.js, Python and the VS Code `code` command; it uses `uv` once to bundle the Python packages, and Rust if it is installed. It does every step of this guide in order and skips a step that is up to date:

1. It prints the tools it found and stops with the reason if one is missing.
2. It installs the npm packages (`npm ci`) and the bundled Python packages (`npm run vendor:python`) when they are missing or do not match `package-lock.json` or `requirements.txt`.
3. It builds the Rust server and puts it in `bin/`, then compiles and bundles the client.
4. It opens a VS Code development window that runs this checkout as the extension, on the folder `tests/fixtures/static`.
5. It stays in the terminal and rebuilds when a TypeScript or Rust source file, or `messages.json`, changes. Press Ctrl+C to stop it.

`npm run dev` in the steps and tables of this guide means this command, however you start it.

After a change, tell the development window to load it:

| You changed | It is rebuilt | Then, in the development window |
|---|---|---|
| TypeScript in `src/typescript` | yes, in about a second | run **Developer: Reload Window** |
| Python in `src/python` | nothing to build | run **Python Memory Guardian: Restart Server** |
| Rust in `src/rust`, or `messages.json` | yes, in about a minute | run **Python Memory Guardian: Restart Server** (the setting `pythonMemoryGuardian.backend` selects the Rust server) |

| Command (`dev.cmd` takes the same arguments) | Effect |
|---|---|
| `./dev.sh` | set up, build, open the development window, rebuild on change |
| `./dev.sh path/to/project` | the same, with your own folder in the development window |
| `./dev.sh --check` | set up and build, then run the format check, the linters and every test suite, print one result line per suite and exit with status 1 if one failed. It skips Ruff when Ruff is not installed, and the Rust checks when Rust is not installed, and says so |
| `./dev.sh --no-window` | build and rebuild on change, without a window |
| `./dev.sh --no-watch` | build, open the window and stop |
| `./dev.sh --fresh` | run the set-up steps again, also the ones that are up to date |
| `./dev.sh --dry-run` | print the commands and run nothing |

With npm, put `--` before the arguments: `npm run dev -- --no-window`; `npm run dev:check` is `./dev.sh --check`.

Without Rust the command still works: the Python server needs no build, and the script says that the Rust server was skipped. `PMG_PYTHON` selects the Python, and `PMG_CODE_CLI` the VS Code command.

[dev.sh](../dev.sh) and [dev.cmd](../dev.cmd) only check that Node.js is present and start [scripts/dev.js](../scripts/dev.js), which holds the steps; the build itself needs Node.js on every system. `dev.sh` and the script were run on macOS. `dev.cmd`, and the script on Windows and Linux, were not run.

The rest of this guide describes the same steps one at a time.

## Install and build

```bash
npm ci                           # exact dependency versions from package-lock.json
npm run vendor:python            # bundles the pinned packages from requirements.txt into src/python/libs/
npm run compile                  # type-check src/typescript -> out/ (used by tests), bundle -> dist/extension.js (what VS Code runs)
uv pip install --system debugpy==1.8.22 tree-sitter==0.26.0 tree-sitter-python==0.25.0   # optional: only for debugging / porting rules
```

- The optional development tools are pinned in the tracked [requirements-dev.txt](../requirements-dev.txt). Keep `tree-sitter-python` in step with the grammar version in `src/rust/Cargo.toml`.
- `vendor:python` installs the explicitly version-pinned runtime requirements into `src/python/libs/`, using Python 3.9 as the resolver target. End users do not install these separately. The requirements are version-pinned, not hash-pinned.
- `compile` runs TypeScript compilation and the esbuild bundle. `npm run bundle` bundles separately; `npm run watch` watches TypeScript compilation but does not rebuild the bundle.
- The npm scripts find Python through `scripts/py.js`, which tries `python3`, then `python`, then `py -3`. Set `PMG_PYTHON=/path/to/python` to force one.
- Keep `@types/vscode` pinned to the minimum supported `engines.vscode` minor version in `package.json`; `vsce package` validates this match. Upgrade the editor minimum only when the extension uses an API that requires it.

To install a packaged development build into local VS Code in one step (macOS or Linux), run `node scripts/install-local.js`; see [build, install and release](05-build-and-release.md#build-and-install-in-one-step-macos-linux).

### Rust backend

```bash
npm run build:rust               # cargo build --release
mkdir -p bin && cp src/rust/target/release/guardian-server bin/
# Windows: copy src\rust\target\release\guardian-server.exe bin\
```

The extension loads the server from `bin/`. `npm run dev` copies it there after each build; `npm run build:rust` alone does not. Copy it if you want a locally run extension to use `pythonMemoryGuardian.backend: "rust"`.

## Run a development build

`npm run dev` ([One command](#one-command)) opens the development window for you. By hand: there is no ready-made F5 launch configuration, so after compiling, launch an Extension Development Host from a shell with VS Code's `code` command:

```bash
code --extensionDevelopmentPath=. tests/fixtures/static
```

1. Open `native_patterns.py` to see diagnostics.
2. Open `profiler/holders_workload.py` and run **Profile Current File** (choose *precise*) to see leak holders.

The VS Code CLI must be on PATH; on macOS, VS Code offers **Shell Command: Install 'code' command in PATH**. You can also add your own extension launch configuration and then use F5. Set the desired interpreter and backend in the development window, not just the source window.

After editing TypeScript, run **Developer: Reload Window** in the development window. Run `npm run watch` in a shell for automatic TypeScript recompilation, then `npm run bundle` to refresh the extension bundle.

## Debug each part

| Part | How |
|---|---|
| **TypeScript client** (`src/typescript/`) | add a local extension-host launch configuration to use breakpoints; none is included |
| **Python language server** (`src/python/memory_guardian/lsp.py`, started by the launcher `src/python/guardian_server.py`; `src/python/memory_guardian/rules/`) | add a local attach configuration; none is included |
| **Rules without VS Code** | [`rules.analyze`](../src/python/memory_guardian/rules/analyze.py#L28) returns a list of [`rules.Diagnostic`](../src/python/memory_guardian/rules/model.py#L56) records or `None` for invalid or overly deep input. Direct callers can read `d.code`, `d.severity`, `d.range` and `d.data`. Run `python3 -I -S -c "import sys; sys.path.insert(0,'src/python'); from memory_guardian import rules; [print(d.range.start.line+1, d.message[:80]) for d in rules.analyze(open('tests/fixtures/static/native_patterns.py').read())]"` |
| **Profiler** (`src/python/pmg_profile.py`) | run it directly: `python3 src/python/pmg_profile.py --memory precise --out .pmg/profile.json tests/fixtures/profiler/workload.py` |
| **Rust server** | set `"pythonMemoryGuardian.backend": "rust"` in the development window. To step through it, attach a native debugger (CodeLLDB or gdb) to the running `guardian-server` process |
| **LSP messages** | set `"pythonMemoryGuardian.trace.server": "verbose"` and read the *Python Memory Guardian* output channel |

## Run tests

```bash
npm test            # compile, parity, then all runtime tests
```

| Command | What it checks |
|---|---|
| `npm run check:contracts` | Compile both JSON Schemas, check the extension settings and detect stale generated constants without writing files |
| `node scripts/py.js tests/profiler/profile_contract_test.py` | Python writer version, CLI and service memory modes, report fields, service metadata, interrupted runs, source hashes and retention thresholds. [Replays completed measurements](../tests/profiler/profile_contract_test.py#L50) after the files disappear and collectors change. |
| `node tests/client/test_contracts.js` | Profile parsing, source freshness, retention decisions and summary evidence from the same fixtures. Run `npm run compile` first |
| `npm run test:parity` | the Python and Rust servers produce **identical** diagnostics over real LSP, on every rule fixture × 4 interpreter profiles, with explicit `# expect:` markers. It then runs the source shape checks (`shape_checks`): every rule fixture again with a pair of parentheses around each expression, where both servers must find what the plain file gave, and short texts with carriage-return line ends, a byte order mark, a null character and expressions of up to 5,000 chained parts, where a server that cannot analyse a document must still answer for the next one. Then it runs the [project policy](08-project-policy.md) checks (`policy_checks`) on each server and compares the two: the levels, rejected suppressions and messages that `policy_cases.py` states in its `# next:` comments, which policy file applies to a document, and the exact text of the message for an invalid policy. This npm command builds Rust first; a build failure stops the comparison. `python tests/static/parity_test.py --policy-only python` (or `rust`) runs only the policy checks on one server |
| `node scripts/py.js tests/static/policy_test.py` | the Python side of the project policy without a server: every problem string of `policy_invalid.policy.json` in order, the suppression-comment parser, levels, declared rules and name lists through `analyze`, selection by folder, that the editor schema lists exactly the rule codes and groups and that its starter snippet loads without a problem, and `pmg_check.py` (exit status 0, 1 and 2, text and JSON output, the result line, the current folder as the default path, nearest policy file, `--policy`, `--fail-on`, a file that is nested too deeply, and equivalent output from the [standalone files](08-project-policy.md) under `python -S`). An [isolated import test](../tests/static/policy_test.py#L247) checks that the rules and CLI leave `sys.path` alone and load no server dependencies. |
| `node scripts/py.js tests/static/cli_test.py` | the `pmg` command of the [Python package](05-build-and-release.md#the-python-package), run from the checkout as `python -m memory_guardian`: version, usage, `check` against `pmg_check.py`, the concise lines and the `short` text of every rule, `explain`, `profile` with its arguments, exit status and recorded command, `service-path`, `lsp` without its packages, and the import path that a profiled program sees. It does not build or install the wheel. |
| `node scripts/py.js tests/static/report_test.py` | `pmg report` and the summary that ends `pmg profile`: every line of the summary of a known profile, absent values, notes, source text only for an unchanged file, the contract fixtures, the HTML page as text (profile, freshness, baseline, nonce, escaping, no network address), the command and its exit status, and real runs with and without the guard |
| `node scripts/py.js tests/static/server_lifecycle_test.py` | Exercises the [Python LSP adapter](../src/python/memory_guardian/lsp.py#L69) with a simulated workspace. Checks UTF-16 ranges, related information, evidence, document versions, invalid and clean source, close events, probe fallback, release versions and the check that runs before an upload to PyPI (`scripts/ci/publish_check.py`). |
| `node scripts/py.js tests/profiler/stop_and_module_test.py` | a profiled HTTP server under load, stopped with Ctrl+C or SIGTERM with and without the memory guard, still writes line data (exit 130, or 143 for SIGTERM without the guard); `-m` runs a module and a package as `python -m` does. The [launcher check](../tests/profiler/stop_and_module_test.py#L172) covers traceback depth, optional imports and the target exit code. The signal tests are skipped on Windows. When a signal test fails while its program still runs, [`stop_with_its_program`](../tests/profiler/stop_and_module_test.py#L74) kills the profiler and the program: under the memory guard the program is in a session of its own, and a program left alive keeps the pipes of the test open. |
| `node scripts/py.js tests/profiler/service_test.py` | service mode: a threaded HTTP server started with only the `PMG_PROFILE*` variables and `PYTHONPATH` writes one profile per request of its pipeline function, samples only the calling thread, counts a concurrent call, profiles a call that raises, async functions and static methods, and still runs a `sitecustomize` it hides |
| `node scripts/py.js tests/profiler/service_environments_test.py` | service mode in standard-library stand-ins: an asyncio server shaped like uvicorn with FastAPI (sync work in `async def`, an async entry, thread-pool work), a reloader child process, a function host that replaces or extends `PYTHONPATH` and the `site-packages` remedy (it creates a `venv` without pip), the editor's parser and path mapping on the profile (needs node and `npm run compile`; skipped otherwise), and `;` root separators |
| `node scripts/py.js tests/profiler/profiler_regression_test.py` | Checks [capture order and failure cleanup](../tests/profiler/profiler_regression_test.py#L38), attribution, snapshot budgets, bookkeeping, timeline stacks, source hashes and single-function tracing. |
| `node scripts/py.js tests/profiler/profiler_test.py` | profiler accuracy on workloads with known answers: time classification, leak detection, holder naming, routine snapshot budget (10% cap; peak-capture snapshots have their own budgets) |
| `node tests/client/test_model.js` | editor-side logic: staleness, hot/cold rules, labels, messages, validation. Uses the profiles written by the profiler tests, so run it after them. Transient-memory label assertions use explicit peak values because sampling can miss short-lived buffers; measured retention checks still use the actual profile |
| `node tests/client/test_report.js`, `test_compare.js`, `test_summary.js` | pure report controls and message contents, display limits, run comparison and the run summary against its schema |
| `node tests/client/test_summary_writer.js` | Runs the [summary writer](../src/typescript/summary/writer.ts#L22) in plain Node with a simulated clock and temporary files. Checks run selection, schema validation and serialized output for the shared fixtures. |
| `node tests/client/test_report_standalone.js` | the report page of the pip package: `report_page.html` is the build of the current sources (run `npm run build:report` after a change in `src/typescript/report`, `compare` or `profile`, and commit the file), the answers of [its host](../src/typescript/report/standalone.ts#L43) on a stand-in page, and the two scripts of the built page in a context without Node globals |
| `node tests/client/test_report_view.js` | [report adapter](../src/typescript/report/view.ts#L18) with a simulated VS Code panel and temporary files. Tests navigation, rejected controls, baseline changes, error recovery and reuse of the comparison by the summary. |
| `node tests/client/test_editor_events.js`, `test_extension_lifecycle.js`, `test_report_entry.js` | editor events, lifecycle and the JSON-tab entry with a simulated VS Code. Checks [summary inputs](../src/typescript/profiling/summaryInputs.ts#L19), the 500 ms delay and cancellation across profile changes. |
| `node tests/client/test_run_options.js` | argument parsing, cursor scope and [local and container command construction](../src/typescript/profiling/launch.ts#L36) in plain Node, including flags, path mappings, working directories and literal target arguments |
| `node tests/client/test_policy.js` | the policy files the client sends to the server (workspace roots, parent folders and searched files; folder URI, shown path, the 1 MB limit, an unreadable file skipped, the search timeout), the file and folder events that restart the server, the one later read that finds a file changed before the watcher ran, the structure of the editor schema, and that a profile does not change a level set by the policy while it still adjusts a default one, also after a refresh |
| `node tests/client/test_interpreter_roots.js` | the virtual environment a profiled file runs on (nearest `.venv` or `venv` up to its workspace folder, POSIX and Windows layouts), the `--root` list for the profiler (container mode leaves out unmapped folders), and when the report and summary show memory kept by the allocator |
| `node tests/client/test_container.js` | container path mapping and a [run through the production launcher](../tests/client/test_container.js#L92). The test checks the arguments Python recorded and maps the resulting profile back to host paths. It uses a path alias by default or Docker with `PMG_CONTAINER_TEST=docker`. |
| `node tests/client/test_staging.js` | writes into `.pmg/`: stale profiler files removed, user files kept, symbolic links, hard links and pipes at a helper's path replaced and never followed or read (the pipe case runs in a child process with a timeout, so a regression fails instead of hanging), a linked `.pmg` refused, `writeFileAtomic` replacing a link at its target |
| `node tests/client/test_pmg_writes.js` | checks safe writes to `.pmg`, summary deletion with a linked folder, warning recovery, argument prompts and cancellation. Captures the local and container [profiler tasks](../src/typescript/profiling/runner.ts#L81) with a simulated VS Code API. The container test stages files without running Docker. |
| `npm run test:wheel` (or `python tests/packaging/wheel_test.py [--with-lsp] [path/to/wheel]` after `npm run build:python`) | the wheel of the [Python package](05-build-and-release.md#the-python-package): exactly the package files and no dependency in the archive; then, installed with `pip --no-index` in a new virtual environment of the interpreter that runs the test, `pmg check`, `pmg profile` and service mode against the same commands from the checkout. `--with-lsp` installs the `lsp` extra from the package index and runs an LSP session. It needs uv to build, and no other set-up. Not part of `npm test`; CI runs it after the VSIX check |
| `python tests/packaging/package_test.py path/to/extension.vsix` | a packaged VSIX: runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Not part of `npm test`; see [release steps](05-build-and-release.md#release-steps) |
| `npm run test:acceptance` | compile, fresh Rust build and parity, then saved-artifact acceptance checks and overhead measurements. The runner verifies the reused Rust build is current. Exit 1 means failed cases; exit 2 means incomplete coverage. Add `--gate regression` to the runner to exit 0 when only documented coverage limits or an unrequested overhead run keep criteria from passing (CI uses this) |
| `npm run test:guard` | independent growth/fixed and GIL/descendant-pressure witnesses, memory-budget enforcement, [simulated Linux child limits](../tests/guard/memory_guard_test.py#L30) and report validation. Unsupported OS cases exit 2 and remain incomplete; OS RSS observations require process visibility. On Windows three cases need POSIX process groups or job objects and are always skipped, so `memory_guard_test.py` exits 2 there; the platform workflow accepts exit code 2 for this step on Windows only, and a failed case (exit 1) still fails the job |
| `npm run benchmark:native` | a native-retention benchmark: baseline vs time-only, fast and precise (three runs each), with diagnosis checks. Writes `.pmg/benchmark.json`; not part of `npm test` |

The schema check and both contract tests run at the start of `npm run test:runtime` and as separate [CI steps](../.github/workflows/validate.yml). You can run these checks without opening an editor, installing Memray or generating profiles in `tests/profiler/out`.

The [contract fixtures](../tests/fixtures/contracts) use fixed paths, times and process IDs. Keep omitted fields, explicit `null` and measured zeroes distinct. Review changes to the [recorded differences between Python and TypeScript](feature-map.md#run-summary) before updating expected values. The separate `test_summary.js` suite checks profiles from live workloads and the summaries built from them.

For a rule change, build Rust first and require the comparison:

```bash
npm run build:rust
PMG_REQUIRE_RUST=1 npm run test:parity
```

The [acceptance validation suite](acceptance-validation.md) adds independent positive and corrected-negative witnesses for memory, GC, structure costs and concurrent conflicts. It preserves commands, outputs and profile artifacts, separates unsupported observations from passes, and measures runtime and peak RSS against a baseline with budgets set before the run. These fixtures assess measurement limits as well as rule recognition; they do not add capabilities to PMG. Each run writes its report, with the recorded environment and results, to `.validation/` (local, not tracked by git).

A failing check in `profiler_test.py` stops the later JavaScript tests, because `npm test` chains them with `&&` (CI runs each suite as its own step).
`profiler_test.py` checks the off-CPU lines of `workload.py` against the wall time that the fixture measures for its own sleeping calls (`PMG_WORKLOAD_WALL`), because a CI host can oversleep. It skips the python/native split checks when the measured timer overshoot (`sleep_overhead_s`) is above four switch intervals, because the GIL signal is then smaller than the timer jitter. Below that limit it takes 40 idle 10 ms sleeps and skips the checks for lines 7 and 12 when 10 or more of them differ from that overshoot by half a switch interval or more: a coarse timer can produce a low baseline by chance (at utility priority on macOS, 11 of 24 runs, with a wrong split in 8). The `sorted()` check on line 16 still runs when the profile has an entry for line 16, because that call holds the GIL for 250 ms or more. The sampler can read a thread's frames only while it holds the GIL, so a starved sampler can take no sample on that line. The script then prints `NOT OBSERVED L16 ...` (on GitHub also as a warning annotation on the run page), counts it in its last line and continues; it is neither a pass nor a failure, and the exit code stays 0. A separate check fails if the profile's `sampler_error` is set. The classification of a held GIL is fixed with scripted clocks in `test_gil_holding_call_is_native_from_scripted_timings` (`profiler_regression_test.py`). The stack test in `profiler_regression_test.py` gives each call path a 0.4 s sleep, so that a sampler slowed by 40–108 ms of timer overshoot still records every path.

`profiler_test.py` writes the profiles in `tests/profiler/out/` that `test_model.js` and `test_summary.js` read, so a crash in it shows as three failed steps. Client tests also run on Windows, with CRLF sources and backslash paths: pass the host type to `toLocal` and `toContainer` explicitly when a test fixes it, and look up `ProfileIndex` maps through `normPath`.

## Change a static rule

The Python and Rust servers must produce the same diagnostic code, range, severity, message, and related information.

1. Add or edit its wording in `src/python/memory_guardian/messages.json`. Use a `sized` variant (with `{placeholders}` from `probe.py`) and a `neutral` variant, and write a `short` text: one line without a full stop, the pattern and then the usual fix after a semicolon, with only the placeholders of the finding that `neutral` uses. The check command prints it by default; `cli_test.py` fails for a rule without one.
2. Implement the detection in `src/python/memory_guardian/rules/` (Python `ast`), usually in `visitor.py`. Use [`Visitor.add`](../src/python/memory_guardian/rules/visitor.py#L87) or return [Finding](../src/python/memory_guardian/rules/model.py#L18) objects from a separate pass. Keep protocol imports in `memory_guardian/lsp.py`.
3. Mirror it in the module of the same name in `src/rust/src/` (tree-sitter). To check node shapes, install the optional development tools (see [Install and build](#install-and-build)) and print the parse tree; don't guess them. Read a child with `field` or `call_args` and a parent with `outer` (all in `syntax.rs`), not with `child_by_field_name` or `Node::parent`: tree-sitter keeps a node for every pair of redundant parentheses, `ast` has none, and these helpers step over it. The parity test runs each fixture again with every expression in parentheses and fails on a rule that misses one.
4. Add the code to `RULE_TRAITS` in `src/python/memory_guardian/rules/tables.py` and `src/rust/src/tables.rs` with its evidence strength and fix safety (see the [rules reference](06-rules.md#evidence-strength-and-fix-safety)); `static_regression_test.py` fails if a code is missing or the two tables differ.
5. Add positive **and** negative cases to a fixture in `tests/fixtures/static/`, marked with `# expect: <code>`.
6. Run `npm run build:rust && PMG_REQUIRE_RUST=1 npm run test:parity`. Both servers must produce the same output.
7. Add the code, and its group if it is new, to the `rules` properties in `schemas/memory-guardian-policy.schema.json`, so that the editor offers it in a [project policy](08-project-policy.md) file. The servers accept the new code in a policy without this step, because they read the codes from `messages.json`; `policy_test.py` fails if the schema's list and the codes differ.
8. Run `npm run lint:python`. The fixtures are only parsed, never run, so the tests pass on a case that reads a name before it is assigned (`total = total + x` with no earlier `total`), but Ruff rejects it as an undefined name and `npm run lint` fails on every CI runner. Pass such a name in as a function parameter. Ruff also reports an `except ... as exc` name used inside a lambda or nested function, because Python unbinds it when the handler ends; when that use is the case under test, mark the line `# noqa: F821`.

The [rules reference](06-rules.md) lists the current codes. Runtime profiling lives separately in `src/python/pmg_profile.py` and `src/python/pmg_profiler/`.

## Change the project policy format

The [project policy](08-project-policy.md) is loaded twice: by `src/python/memory_guardian/rules/policy.py` and by `src/rust/src/policy.rs`. Both must accept the same files, report the same problems in the same order with the same text, and apply the same result. A change to the format needs all of these:

1. Both loaders (`load`), and where the value is used: `analyze` for levels and suppression, the visitors' call hook for name lists and declared rules.
2. Text that a finding shows goes in the `_policy` entry of `src/python/memory_guardian/messages.json`, not in either server. Problem strings are written in both loaders; the parity test compares them.
3. `schemas/memory-guardian-policy.schema.json`, which gives completion and checks in the editor. Its top level rejects unknown keys, as the loaders do.
4. The fixtures in `tests/fixtures/static/`: `policy_cases.py` with `policy_cases.policy.json` (a `# next: code level` comment states what the following line reports), and `policy_invalid.policy.json` with the expected problems in `policy_invalid.problems.json`.
5. `docs/08-project-policy.md`.

Two differences between the JSON parsers are closed on the Python side: `_strict` in `policy.py` rejects what `serde_json` rejects (a lone surrogate escape, a number outside the float range, more than 127 levels of nesting). Trimming in suppression comments is spaces and tabs only in both servers, because Python and Rust disagree on what else is white space.

## Change a profile or summary contract

1. Check a report from the [Python writer](../src/python/pmg_profiler/report.py#L8), the [runtime parser](../src/typescript/profile/parse.ts#L7) and the [summary builder](../src/typescript/summary/summary.ts). Record the observed behavior in [contract tests](../tests/client/test_contracts.js) before changing a contract. The [schema and parser cover different checks](reference/profile-format.md).
2. Edit the [profile schema](pmg-profile.schema.json) or [summary schema](pmg-summary.schema.json) and the [field reference](reference/profile-format.md). Each schema works on its own. The profile version enum lists readable versions. Its default selects the Python writer version. Keep shared mode choices in sync with the summary and [extension settings](../package.json).
3. Run `npm run generate:contracts` and review both [Python](../src/python/pmg_profiler/_contract.py) and [TypeScript](../src/typescript/contracts.ts) outputs. Commit changed outputs with the schemas. This command only generates version and choice constants. Update the affected writer, TypeScript interfaces, runtime checks and test fixtures for changes to other fields.
4. Run `npm run check:contracts` and `npm test`. The [shared validator](../scripts/contracts.js) uses Ajv in strict mode during development. The installed extension and standalone profiler use the checked-in constants and need no schema files at runtime.

## Project layout

```
.
├── docs/                           Guides, rules, technical description, feature map, profile and summary schemas
├── examples/profiling-workloads/  Scripts to profile: generators, PyArrow, Polars, PySpark
├── examples/containerized-app/    Example service with Dev Container and Compose files
├── images/icon.png                Marketplace icon
├── scripts/
│   ├── py.js                      Cross-platform Python launcher for npm scripts
│   ├── contracts.js               Strict schema validation for development and tests
│   ├── generate-contracts.js      Generate or verify the Python and TypeScript constants
│   ├── check-format.js            Layout check for `npm run format:check`
│   ├── build-report.js            Build the report page of the pip package (npm run build:report)
│   └── install-local.js           Package and install a local build (macOS, Linux)
├── src/
│   ├── typescript/                VS Code extension client
│   │   ├── extension.ts           activate and deactivate, wiring only
│   │   ├── contracts.ts           Generated profile versions, choices and summary format
│   │   ├── language/              Interpreter, probe, server options, client start and restart
│   │   ├── container/             Host/container path mapping, staging into .pmg/
│   │   ├── profile/               Profile types, validation, index, metrics, labels (no vscode)
│   │   ├── profiling/             Editor workflow, launch options, annotations, diagnostics, baselines, summary inputs
│   │   ├── report/                VS Code panel, baseline file cache and page. Pure data and control logic in report/model/.
│   │   │                          standalone.ts: the host of the page outside the editor (pmg report)
│   │   ├── compare/               Run comparison (no vscode)
│   │   └── summary/               Pure summary builder and Node writer for .pmg/summary.json (no vscode)
│   ├── python/
│   │   ├── memory_guardian/       The static analysis and the pmg command, one package with relative imports
│   │   │   ├── __init__.py        __version__: the version of the Python side
│   │   │   ├── cli.py, __main__.py   The pmg command of the pip package: check, explain, profile, report, lsp, service-path
│   │   │   ├── report.py          pmg report: a profile as a terminal summary or as the HTML report
│   │   │   ├── report_page.html   That report, built from src/typescript/report by scripts/build-report.js and committed
│   │   │   ├── lsp.py             Python language server and conversion of diagnostics to LSP
│   │   │   ├── check.py           Static check from a terminal, under the project policy
│   │   │   ├── rules/             CPython AST rules and shared diagnostic records in model.py
│   │   │   ├── messages.json      Messages shared by both servers
│   │   │   └── probe.py           Interpreter probe (also run alone, as a script)
│   │   ├── guardian_server.py     Launcher of lsp.py for the editor: loads _vendor.py first
│   │   ├── pmg_check.py           Launcher of check.py: the documented CLI path
│   │   ├── pmg_profile.py         Profiler entry point: the documented CLI path
│   │   ├── pmg_diagnostics.py     Public helper that users import
│   │   ├── pmg_profiler/          Profiler core, CLI capture adapters and optional Memray integration
│   │   └── _vendor.py             Puts the bundled server dependencies (libs/) first on sys.path
│   └── rust/                      Rust language server (Cargo.toml; src/main.rs starts it)
├── tests/
│   ├── client/                    Node tests of the TypeScript client
│   ├── static/                    Rule regression, parity and server lifecycle tests
│   ├── profiler/                  Profiler, diagnostics and allocation tests; out/ is generated
│   ├── guard/                     Memory guard tests
│   ├── packaging/                 VSIX content test; test of the built wheel in a new environment
│   ├── acceptance/                Acceptance suite and overhead measurement
│   └── fixtures/                  Rule fixtures and profiler, acceptance and static workloads
├── schemas/                        JSON schema of the project policy file, for the editor
├── package.json                    Extension manifest and npm scripts
├── pyproject.toml                  The pip package (project, extras, pmg script, wheel contents) and Ruff settings
└── requirements.txt                Version-pinned runtime dependencies, bundled for users
```

The [Git ignore rules](../.gitignore) cover local builds (`out/`, `dist/`, `bin/`, `src/rust/target/`, `*.vsix`), vendored packages (`src/python/libs/`), and run output (`.pmg/`, `tests/profiler/out/`, `.validation/`). Keep custom profiles under `.pmg/` so their JSON files stay out of Git. Commit the generated contract files in `src/typescript/contracts.ts` and `src/python/pmg_profiler/_contract.py` with the corresponding schemas and test fixtures.

Python rules and Rust modules share file names, so a rule change has an obvious counterpart. Load required helpers before target code can change `sys.path`. Keep `exec` directly in [`runner.run`](../src/python/pmg_profiler/runner.py#L80). Extra launcher frames change the meaning of `--frames`. Add verified inputs to [`Measurements`](../src/python/pmg_profiler/measurements.py#L74) when the report needs new evidence. Keep collector access and source reads out of `build_report`. The tuned loops in `pmg_profiler/sampler.py` and `memory.py` must not gain a call per sample; compare `tests/acceptance/measure_overhead.py` results before and after a change there.

Holder assertions use rooted reference paths, such as `global svc.history`, in editor messages, summaries and container profile round trips. The class name alone does not identify the retained owner.

## Optional-backend and release checks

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
describes what the tests do on such a build, which you can run locally with the `runtime-py313t` image.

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

`.github/workflows/publish-python.yml` is not a test workflow: it uploads the pip package, to PyPI on a pushed tag `v<version>` and to TestPyPI when started by hand. See [Publish to PyPI](05-build-and-release.md#publish-to-pypi).

### Run the Linux CI jobs in Docker

The root `docker-compose.yml` and `Dockerfile` are a local testing tool for the Linux jobs of `validate.yml`, with one Docker image per CI environment. Each image holds the toolchains and the pinned npm and pip dependencies; a container from it runs one job on your current code:

```bash
docker compose run --rm --build runtime-py39    # also runtime-py313, runtime-py313t, acceptance
```

| Service | Image | Python | Job script |
|---|---|---|---|
| `runtime-py39` | `pmg-ci:runtime-py3.9` | 3.9 (official image) | `runtime.sh` |
| `runtime-py313` | `pmg-ci:runtime-py3.13` | 3.13 (official image) | `runtime.sh` |
| `runtime-py313t` | `pmg-ci:runtime-py3.13t` | 3.13t (CPython source build with `--disable-gil`, as setup-python; no memray wheel) | `runtime.sh` |
| `acceptance` | `pmg-ci:acceptance` | 3.13 (official image) | `acceptance.sh` |

- The job scripts in `scripts/ci/` hold the steps. `runtime.sh` runs lint, compile, parity, each command of the `test:runtime` and `test:guard` npm scripts as its own step (read from `package.json`, so the list is kept in one place), then the VSIX check, and the build and the test of the pip package (`wheel_test.py --with-lsp`, which needs the package index). `acceptance.sh` runs the `--gate regression` acceptance suite, then the overhead measurement, which does not block. `lib.sh` runs every step even after a failure, prints a pass/FAIL list at the end, and exits 1 if a required step failed.
- The `Dockerfile` builds from the repository root, and `/.dockerignore` sends only the dependency manifests. `.vscodeignore` is an allow-list, so neither file is in the VSIX, and `package_test.py` fails on any file outside that list. Editing code never rebuilds an image; changing `package-lock.json` or a `requirements*.txt` does. Node is the latest release of major 22, as `setup-node` with `node-version: '22'` (`vsce` needs 22.12 or later).
- `scripts/ci/entrypoint.sh` lays a clean tree from the read-only checkout over the installed dependencies: tracked and new files with your uncommitted edits, but nothing git ignores. Like a CI checkout, the tree has no `tests/profiler/out/` or Rust build, so failures that local build output hides also show here (for example `workload.py` writing into the ignored `tests/profiler/out/`).
- Evidence (`guardian.vsix`, `tests/profiler/out/`, acceptance reports) is copied to `.validation/ci/<service>/`.
- Run one service at a time: the profiler and memory-guard tests depend on timing and memory, so parallel jobs on one Docker VM interfere. Give the VM at least 4 GB of memory; each image takes about 3 GB of disk.
- The images run on the host architecture. To match the x64 runners, set `DOCKER_DEFAULT_PLATFORM=linux/amd64`, which is slower under emulation. setup-python builds can differ from the official images: their debug symbols made memray site summaries larger on CI.
- Not covered: Windows and macOS, which have no Linux containers, and the `container` job, which needs a Docker daemon whose bind-mount paths match the checkout.
