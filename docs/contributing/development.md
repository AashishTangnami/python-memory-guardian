# Development setup

This section is for work on the extension, its Python and Rust language servers, and its profiler. The [feature map](../feature-map.md) shows where each feature lives in the code.

## Prerequisites

| Tool | Version | Purpose |
|---|---|---|
| Node.js and npm | 22+ | TypeScript build, bundle, tests, packaging (`@vscode/vsce@4.0.0` requires Node 22+) |
| Python | 3.9+ | Python server, profiler, tests |
| `uv` | latest | Vendor the pinned Python server dependencies |
| Rust | 1.80+ (optional) | Rust server and full backend parity |
| VS Code | 1.82+ | Extension Development Host |
| VS Code extensions | Python + Python Debugger (`ms-python.debugpy`); rust-analyzer (optional) | Debugging |

The example under `examples/containerized-app/` has a Dev Container configuration. This checkout has no root `.devcontainer/` or `.vscode/` (launch or tasks) folder; set up the tools above on your machine.

## One command

```bash
git clone https://github.com/AashishTangnami/python-memory-guardian
cd python-memory-guardian
./dev.sh          # Linux, macOS, and Git Bash or WSL on Windows
dev.cmd           # Windows Command Prompt; in PowerShell type .\dev.cmd
```

Run the one for your system. Both files start the same script, so they do the same steps and take the same options; `npm run dev` starts it too. The command needs Node.js, Python and the VS Code `code` command; it uses `uv` once to bundle the Python packages, and Rust if it is installed. It does every step of this section in order and skips a step that is up to date:

1. It prints the tools it found and stops with the reason if one is missing.
2. It installs the npm packages (`npm ci`) and the bundled Python packages (`npm run vendor:python`) when they are missing or do not match `package-lock.json` or `requirements.txt`.
3. It builds the Rust server and puts it in `bin/`, then compiles and bundles the client.
4. It opens a VS Code development window that runs this checkout as the extension, on the folder `tests/fixtures/static`.
5. It stays in the terminal and rebuilds when a TypeScript or Rust source file, or `messages.json`, changes. Press Ctrl+C to stop it.

`npm run dev` in the steps and tables of this document means this command, however you start it.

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

[dev.sh](../../dev.sh) and [dev.cmd](../../dev.cmd) only check that Node.js is present and start [scripts/dev.js](../../scripts/dev.js), which holds the steps; the build itself needs Node.js on every system. `dev.sh` and the script were run on macOS. `dev.cmd`, and the script on Windows and Linux, were not run.

The sections below describe the same steps one at a time.

## Install and build

```bash
npm ci                           # exact dependency versions from package-lock.json
npm run vendor:python            # bundles the pinned packages from requirements.txt into src/python/libs/
npm run compile                  # type-check src/typescript -> out/ (used by tests), bundle -> dist/extension.js (what VS Code runs)
uv pip install --system debugpy==1.8.22 tree-sitter==0.26.0 tree-sitter-python==0.25.0   # optional: only for debugging / porting rules
```

- The last command pins the optional development tools. Keep `tree-sitter-python` in step with the grammar version in `src/rust/Cargo.toml`.
- `vendor:python` installs the explicitly version-pinned runtime requirements into `src/python/libs/`, using Python 3.9 as the resolver target. End users do not install these separately. The requirements are version-pinned, not hash-pinned.
- `compile` runs TypeScript compilation and the esbuild bundle. `npm run bundle` bundles separately; `npm run watch` watches TypeScript compilation but does not rebuild the bundle.
- The npm scripts find Python through `scripts/py.js`, which tries `python3`, then `python`, then `py -3`. Set `PMG_PYTHON=/path/to/python` to force one.
- Keep `@types/vscode` pinned to the minimum supported `engines.vscode` minor version in `package.json`; `vsce package` validates this match. Upgrade the editor minimum only when the extension uses an API that requires it.

To install a packaged development build into local VS Code in one step (macOS or Linux), run `node scripts/install-local.js`; see [Build and install in one step](extension.md#build-and-install-in-one-step-macos-linux).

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
| **Rules without VS Code** | [`rules.analyze`](../../src/python/memory_guardian/rules/analyze.py#L28) returns a list of [`rules.Diagnostic`](../../src/python/memory_guardian/rules/model.py#L56) records or `None` for invalid or overly deep input. Direct callers can read `d.code`, `d.severity`, `d.range` and `d.data`. Run `python3 -I -S -c "import sys; sys.path.insert(0,'src/python'); from memory_guardian import rules; [print(d.range.start.line+1, d.message[:80]) for d in rules.analyze(open('tests/fixtures/static/native_patterns.py').read())]"` |
| **Profiler** (`src/python/pmg_profile.py`) | run it directly: `python3 src/python/pmg_profile.py --memory precise --out .pmg/profile.json tests/fixtures/profiler/workload.py` |
| **Rust server** | set `"pythonMemoryGuardian.backend": "rust"` in the development window. To step through it, attach a native debugger (CodeLLDB or gdb) to the running `guardian-server` process |
| **LSP messages** | set `"pythonMemoryGuardian.trace.server": "verbose"` and read the *Python Memory Guardian* output channel |

## Project layout

```
.
├── docs/                          Guides, reference, examples, feature map and schemas
├── mkdocs.yml                     Site navigation, theme, hooks and validation
├── requirements-docs.txt          Documentation dependencies
├── examples/profiling-workloads/  Scripts to profile: generators, PyArrow, Polars, PySpark
├── examples/containerized-app/    Example service with Dev Container and Compose files
├── docs/images/                   Screenshots of the report for the README, from runs of `generators.py`
├── images/icon.png                Marketplace icon
├── scripts/
│   ├── docs_site.py               MkDocs hooks for shared files and repository links
│   ├── check_docs.py              Check rules, commands and settings against the docs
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

The [Git ignore rules](../../.gitignore) cover local builds (`out/`, `dist/`, `bin/`, `src/rust/target/`, `*.vsix`), vendored packages (`src/python/libs/`), run output (`.pmg/`, `tests/profiler/out/`, `.validation/`), credentials (`.env`, `.pypirc`, private keys) and local Claude Code settings (`.claude/`). Keep custom profiles under `.pmg/` so their JSON files stay out of Git. Commit the generated contract files in `src/typescript/contracts.ts` and `src/python/pmg_profiler/_contract.py` with the corresponding schemas and test fixtures.

Python rules and Rust modules share file names, so a rule change has an obvious counterpart. Load required helpers before target code can change `sys.path`. Keep `exec` directly in [`runner.run`](../../src/python/pmg_profiler/runner.py#L80). Extra launcher frames change the meaning of `--frames`. Add verified inputs to [`Measurements`](../../src/python/pmg_profiler/measurements.py#L74) when the report needs new evidence. Keep collector access and source reads out of `build_report`. The tuned loops in `pmg_profiler/sampler.py` and `memory.py` must not gain a call per sample; compare `tests/acceptance/measure_overhead.py` results before and after a change there.

Holder assertions use rooted reference paths, such as `global svc.history`, in editor messages, summaries and container profile round trips. The class name alone does not identify the retained owner.
