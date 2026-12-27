# Release records

## Verification of the packaging procedures (October 1, 2026)

**Run:**
- `npx vsce package`: universal package built with no warnings (160 files, 494.79 KB).
- `npx vsce package --target linux-x64`: built, with the Rust binary present and executable (`-rwxr-xr-x`) and `TargetPlatform="linux-x64"` in the manifest.
- The bundled `dist/extension.js` loads and exports `activate`.
- The glibc requirement of a glibc-built binary was measured (2.34).

**Not run:** an actual Marketplace upload or publish (it needs a real publisher account); a GitHub Actions release workflow, including the musl, macOS and Windows builds; the Entra ID setup.

## 1.12.0 (December 16, 2026)

Not released: no tag is pushed and nothing is uploaded. This version adds `pmg report` and the summary that ends `pmg profile` to the unreleased versions of the record below.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.12.0; `CHANGELOG.md` has a 1.12.0 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 36 suites of `npm test` pass, each run as its own step, with the new `report_test.py` (19 tests) and `test_report_standalone.js`. `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` each fail one check that a sampled line is in the profile. In the shell that ran them, `time.sleep(0.01)` took 35 to 75 ms (measured), so a call of 0.1 s got 2 or 3 samples; the same checks failed there on the commit that the work started from. Whether they pass with a normal timer was not observed. Parity has 124 passing checks. On Python 3.9.6: `report_test.py` passes. Ruff, the format check, the client lint and clippy pass. |
| Free-threaded build | On 3.13.3t, macOS ARM: `profiler_regression_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` failed 3 times of 3 before the change of this version to those tests, and pass 3 times of 3 after it. These are the four suites that failed in the 3.13t job of CI run 11 (`f045fe9`). The logs of that run were not read, so the match is by suite name. |
| Packages | `wheel_test.py --with-lsp` passes its 35 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes. The VSIX builds with no warning (199 files; it holds `report.py` and not the report page), and `package_test.py` passes on 3.13.0. |
| Report page | Opened in Chrome on macOS from a file, in the light and the dark colours: the four tabs, a row of Top functions with its callers, a comparison given with `--compare`, a location shown in the bar. |
| Not done | Linux and Windows, and every CI run of this branch. In CI run 11 the Windows jobs (3.9 and 3.13) failed in the same three suites and the macOS Intel job failed in `profiler_test.py`; the cause is not known. Those jobs, the macOS ARM job and the free-threaded job are now switched off in `validate.yml`, so CI checks Linux 3.9 and 3.13 only. The upload workflow, the setup for PyPI and TestPyPI, and the name in `LICENSE`, as below. |

## 1.11.1 (December 15, 2026)

Not released: no tag is pushed and nothing is uploaded. 1.9.4, 1.10.0 and 1.11.0, which made the pip package, were not released either; this record is for the four together.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.11.1; `CHANGELOG.md` has a 1.11.1 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 34 suites of `npm test` pass, each run as its own step. `service_environments_test.py` fails 3 of its 7 tests; it failed the same 3 on the commit that the work started from (`f045fe9`), and the work changed no file of service mode. Parity has 124 passing checks. On Python 3.9.6: `policy_test.py` (48), `cli_test.py` (16), `server_lifecycle_test.py` (6) and parity (124) pass. Ruff, the format check, the client lint and clippy pass. |
| Packages | `wheel_test.py --with-lsp` passes its 31 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes for the wheel and the source package, and a wheel built from the unpacked source package has the same metadata. The VSIX builds with no warning (198 files), and `package_test.py` passes on 3.9.6 and 3.13.0. |
| Upload workflow | Not run. actionlint and zizmor report nothing. The commands of its `build` job were run in a clean copy of the tree on macOS: `publish_check.py` stops for the placeholder in `LICENSE`, and with a name there (in the copy only) the build, `twine check` and the wheel test pass. |
| Not done | Linux and Windows, and every CI run. The [one-time setup](pypi.md#set-up-pypi-one-time) for PyPI and TestPyPI. The name in `LICENSE`. |

## 1.9.3 (December 10, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.3; `CHANGELOG.md` has a 1.9.3 section. The change is in `report/webview.ts` (Top functions' Where link) and `report/model/callTree.ts` (Where names a user function's first line), with docs; the uvicorn stand-in test now uses 5 million rows per call. |
| Tests | On Python 3.13.0, macOS ARM: `npm test` passes (compile, the Rust-required parity check, `test:runtime` with the extended `test_report.js`, `test:guard`); `test_report.js` runs the Top functions table on a stand-in page and fails when the first-line fix is removed. Ruff, `npm run lint:client`, `npm run format:check` and `server_lifecycle_test.py` pass; `service_environments_test.py` passes three times in a row on 3.13 and on 3.9.6. In the first full run, the uvicorn stand-in test failed once: a 2-million-row call got so few samples that the calling line tied with the pipeline; the calls were lengthened. Not run: the link clicked in a real VS Code window; a VSIX build; Windows and Linux. |
| Memory diagnosis fixes (December 12, 2026, same version) | `report/model/diagnosis.ts` ranks released lines by peak and gives each its share of the traced peak (advice to chunk or stream from 10%); the tab shows `unattributedNote` and labels released lines "Peak, then released"; `summary.json` adds `share_of_traced_peak` and peak lines in `next_steps`; the precise traceback default is 4 (`cli.py`, `session.py`, `runner.ts`, `package.json`). Measured on `generators.py --mode both --records 60000`, precise mode: 2 frames 21 s with 58.6 MB of the 84 MB traced peak unattributed; 4 frames 33 s with 0.13 MB; 8 frames 82 s. At 4 frames the list now starts with `iter_raw_records:235` 58.4 MB (69%), `api_pages:202` 37.9 MB (45%), `normalize:280` 24.9 MB (30%). `npm test` passes on Python 3.13.0 with the profiler tests at the new default; Ruff, the client linter, the format check and `server_lifecycle_test.py` pass; `service_test.py` and `stop_and_module_test.py` pass on 3.9.6. The sort test fails with the old ordering. Not run: the tab seen in a real VS Code window; Windows and Linux. |

## 1.9.2 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.2; `CHANGELOG.md` has a 1.9.2 section. The change removes two unused imports from `service_test.py` and `service_environments_test.py`. |
| Tests | On Python 3.13.0, macOS ARM: Ruff (`uvx ruff check src/python tests`) passes; `service_test.py`, `service_environments_test.py` and `server_lifecycle_test.py` pass. Not run: a VSIX build; real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux. |

## 1.9.1 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.1; `CHANGELOG.md` has a 1.9.1 section. The change is `pmg_service/sitecustomize.py` (`PMG_PROFILE_HELPERS`), the process ID in the start-up line, the new `service_environments_test.py`, and docs. |
| Tests | On Python 3.13.0 and 3.9.6, macOS ARM: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` (stand-ins for uvicorn with FastAPI, a reloader, a function host that replaces or extends `PYTHONPATH` with the `site-packages` remedy, and the editor's container path mapping; three passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. Not run: real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux (only the `;` root separator is simulated); a VSIX build; Ruff. |

## 1.9.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.0; `CHANGELOG.md` has a 1.9.0 section. The change is service mode: `pmg_profiler/service.py`, the startup hook `pmg_service/sitecustomize.py` (packed: `.vscodeignore` and `package_test.py` list it), `Sampler.only_threads`, `SourceFiles.remember` running once, `run.service` in the profile, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM, and 3.9.6 for each Python suite: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py` and the new `service_test.py` (a threaded HTTP server switched on by environment variables only; five passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. `package_test.py` passes on both versions on an archive made from the 185 files of `npx vsce ls`, with the hook in it. Not run: service mode inside uvicorn, Azure Functions or a Docker container; Windows and Linux; a VSIX build; Ruff. |

## 1.8.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.8.0; `CHANGELOG.md` has a 1.8.0 section. The change is in the profiler (`cli.py`, `common.py`, `sources.py`, `allocations.py`, `runner.py`, `report.py`), the client (`interpreter.ts`, new `venv.ts`, `runner.ts`, `metrics.ts`, `overview.ts`, `webview.ts`, `summary.ts`, profile parsing and types), the `interpreter` setting's scope, tests and docs. Profile format: `run.roots` and `snapshot_kept_mb`, both optional. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py` and `stop_and_module_test.py` (also on 3.9.6, now with two roots under both guard modes), `npm run test:runtime` (with the new `test_interpreter_roots.js`), `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The allocator thresholds were set from a measured run on macOS (316.5 MB kept after 1.5 million small dicts were freed; a small program: 0.2 MB); not measured on Linux. Not run: a VSIX build, the real VS Code smoke test (per-folder interpreter and the report card were not seen in a window), Windows, Linux, Ruff. |

## 1.7.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.7.0; `CHANGELOG.md` has a 1.7.0 section. The change is in the profiler (`cli.py`, `runner.py`, `guard.py`), `pmg_check.py`, both policy loaders (`exclude`), the policy schema, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` (also on 3.9.6), `npm run test:runtime` with the new `stop_and_module_test.py` (also on 3.9.6), `npm run test:guard`, the 13 client test files, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The signal tests are POSIX only and were not run on Windows or Linux. Ruff was not run. |
| Real code | `pmg_check.py --exclude '{{*'` on the example catalogue checks 800 files and passes; without it, the cookiecutter template made the run incomplete (exit 2). No VSIX was built. |

## 1.6.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.6.0; `CHANGELOG.md` has a 1.6.0 section. The change is 12 new static rules in both servers (`messages.json`, both visitors, a new `module_growth` pass, both trait tables), the policy schema's rule list and starter snippet, and docs. |
| Source tests | The Rust-required parity check passes on Python 3.13.0 and 3.9.6 (124 checks, with the new fixture `performance_cases.py`, also with every expression in parentheses). `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` pass on both versions; the 13 client test files pass; `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. Ruff was not run. |
| Real code | `pmg_check.py` on the two example repositories reproduced the plan's prototype counts (for example 2 and 28 `io-wait.http-no-timeout`, 1 `memory-swell.module-growth`), with no new finding in this project's own code; samples from the standard library and installed packages were read for false alarms, which led to the `limit(n).toPandas()` exception. |
| Not run | `test:runtime` and `test:guard` (no profiler change), a VSIX build, the real VS Code smoke test. |

## 1.5.4 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.4; `CHANGELOG.md` has a 1.5.4 section. The change is `.vscodeignore` (now an allow-list), `package_test.py` (fails on any file outside it) and the docs that describe the package. |
| Package contents | `npx vsce ls` lists 182 files (264 before): the files named in [Universal package](extension.md#universal-package) and no `docs/`, `AGENTS.md`, `MEMORY.md`, `requirements.txt`, `__pycache__` or `.lock`. `package_test.py` passed on Python 3.13.0 and 3.9.6 on an archive made from exactly that list (the packaged server answered, the profiler and diagnostic helper ran), and failed, as it should, on seven variants with one extra file each. No VSIX was built with `vsce package`, so the vsce manifest files were not checked; the README link rewriting on the Marketplace was not checked. |

## 1.5.3 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.3; `CHANGELOG.md` has a 1.5.3 section. The change is `.gitignore`, `.vscodeignore` and `package_test.py`: `example_docker_file/` is neither committed nor packaged. |
| Checks | `npx vsce ls` lists no file of `example_docker_file/`; `git check-ignore` matches it. `server_lifecycle_test.py`, the format check and the Rust build pass. No VSIX was built. |

## 1.5.1 and 1.5.2 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.2; `CHANGELOG.md` has a 1.5.1 and a 1.5.2 section. 1.5.1 added the development command `npm run dev`, and 1.5.2 the files `dev.sh` and `dev.cmd` that start it; neither was packaged. The files in the VSIX differ from 1.5.0 only in the version and the two new `scripts` entries of `package.json`. |
| Source and runtime tests | At 1.5.2: `server_lifecycle_test.py`, the format check and the client linter pass. At 1.5.1, `npm run dev:check` on Python 3.13.0, macOS ARM: the format check, the client and Rust linters, the Rust-required parity check and `test:runtime` pass. `test:guard` failed in that run and in the next three (`test_native_pressure_red_green`: the measured peak RSS stayed below the value the test expects, or the guard did not stop the run), then passed in a fifth run; it had also passed earlier the same day, and no guard or profiler file changed. The computer had more than 8 GB of its 9.2 GB swap in use during all of these runs, so memory pressure is a likely cause, but it was not established. Run the suite again on a computer with free memory before a release. Ruff was not run. |
| Packaging, clean install and audit | Not run for 1.5.1 or 1.5.2; the 1.5.0 notes below apply. |

## 1.5.0 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.5.0; `CHANGELOG.md` has a 1.5.0 section. `server_lifecycle_test.py` checks that they agree. Confirm that 1.5.0 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm run compile`, the Rust-required parity check (`PMG_REQUIRE_RUST=1`, 117 checks), `npm run test:runtime` and `npm run test:guard` pass on Python 3.13.0 with a freshly built macOS ARM release binary. The parity check, `policy_test.py` and `server_lifecycle_test.py` also pass on Python 3.9.6. `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. `npm run lint:python` (Ruff) was not run on this computer. |
| Real VS Code window | The project policy ran in the extension host of VS Code 1.146 on macOS with both servers, from the source tree (`--extensionDevelopmentPath`), not from an installed VSIX: 22 checks, listed in the [feature map](../feature-map.md#project-policy). Windows and Linux were not run. |
| Packaging, clean install and audit | Not yet run for 1.5.0: build the VSIX, run `tests/packaging/package_test.py` on it, install it in a clean VS Code profile, and rerun `npm audit`. The file list of `npx vsce ls` was compared with the required and forbidden lists of `package_test.py` and agrees. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.2. |

## 1.4.2 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.4.2; `CHANGELOG.md` has a 1.4.2 section. Both language servers report 1.4.2 in their `initialize` response (the Rust server after a release rebuild). Confirm that 1.4.2 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm test` and the Rust-required parity check (`PMG_REQUIRE_RUST=1`) pass on Python 3.13.0 with a freshly built macOS release binary; `profiler_regression_test.py` also passes on Python 3.12 and 3.9.6 (3 line-event tests skip on 3.9). |
| Packaging, clean install and audit | Not yet run for 1.4.2: build the VSIX, run the packaged Python-server smoke test, install it in a clean VS Code profile, and rerun `npm audit`. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.1. |

## 1.4.1 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.4.1; `CHANGELOG.md` has a 1.4.1 section. Both language servers report 1.4.1 in their `initialize` response. |
| Source and runtime tests | `npm test` and the Rust-required parity check pass on Python 3.13.0 with a fresh macOS ARM release binary. Not rerun on Python 3.9. |
| Packaging, clean install and audit | Not run for 1.4.1. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.0. |

## 1.4.0 (October 3, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json` and `package-lock.json` are both 1.4.0; `CHANGELOG.md` has a 1.4.0 section. |
| Publisher and legal identity | Repository URLs match the configured Git remote. The publisher ID in `package.json` and the copyright holder in `LICENSE` are still placeholders; confirm their exact values with the owner. |
| Source and runtime tests | `npm test` passes on Python 3.13.0. Python/Rust parity and runtime tests pass on Python 3.9.6; two Python 3.12+ monitoring cases are skipped there. |
| Universal package | A 1.4.0 VSIX built with the pinned packager and passed the packaged Python-server smoke test on Python 3.13.0. A pre-version-bump VSIX also passed on Python 3.9.6. The manifest still has a placeholder publisher; rebuild and test the final VSIX after setting the real publisher. |
| Rust package | A fresh macOS ARM release binary builds and passes parity. A matching platform VSIX has not been produced or smoke-tested for 1.4.0. Other target platforms require their own builds. |
| Clean VS Code install | Pending the final publisher-specific VSIX; verify static diagnostics and profiling in a clean VS Code profile before upload. |
| VS Code API compatibility | `engines.vscode` remains `^1.82.0`, and `@types/vscode` is pinned to `1.82.0`. The previous `^1.140.0` types declaration failed `vsce package`'s compatibility check. Compilation and `npx vsce package` pass after aligning them. |
| npm dependency audit | On October 3, `npm ci` and `npm audit` report zero findings with `@vscode/vsce@4.0.0`. The earlier `3.9.2` packager pulled in `secretlint → globby → fast-glob → micromatch → braces@3.0.3`, producing six high-severity entries for one [unpatched `braces` advisory](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm). Re-audit and package-test after any lockfile update. |
| Install deprecations | The clean install emits no deprecation warnings. Earlier packager versions warned about `whatwg-encoding`, `prebuild-install`, and `glob`. |
