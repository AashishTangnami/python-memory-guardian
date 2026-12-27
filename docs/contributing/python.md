# The Python package

The Python sources also build a pip package, `python-memory-guardian`, that runs without VS Code. It gives the check command, the profiler and the language server as one command, `pmg`. It is a second way to ship the same files as the VSIX: the extension does not install it or use it, and you can build one without the other. The [PyPI release workflow](pypi.md) is on hold. Install from a checkout or a wheel you build.

## What the Python package holds

| Installed in `site-packages` | Function |
|---|---|
| `memory_guardian/` | the rules, `messages.json`, the interpreter probe, the check command, `pmg explain`, `pmg report` with its page `report_page.html`, the language server and the `pmg` command |
| `pmg_profile.py`, `pmg_profiler/` | the profiler, under the names it has in `src/python` |
| `pmg_diagnostics.py` | the [diagnostic helper](../advanced/diagnostics.md) that your code imports |
| `pmg_service/sitecustomize.py` | the startup hook of [service mode](../guides/services.md) |

It has no dependency: the check command and the profiler use the standard library. Two extras add optional parts: `[lsp]` installs `pygls` and `lsprotocol` for `pmg lsp`, and `[memray]` installs Memray for `--allocation-backend memray` (macOS and Linux).

Not in it: the launchers `guardian_server.py` and `pmg_check.py`, `_vendor.py` and the bundled `libs/`, the Rust server and the TypeScript client. The report of the extension is in it as one built page: `pmg report --open` shows a profile in a browser ([profiler command line](../reference/cli/report.md)). Labels on your source lines, saved baselines and `summary.json` need the extension.

## Build the Python package

```bash
npm run build:python       # uv build --out-dir dist/python
```

This needs [uv](https://docs.astral.sh/uv/) and no other step: not `npm ci`, the vendored packages or Rust. uv gets the build backend (hatchling, and `hatch-fancy-pypi-readme` for the page on PyPI) into a separate environment, builds the source package, and builds the wheel from that source package:

```
dist/python/python_memory_guardian-<version>.tar.gz
dist/python/python_memory_guardian-<version>-py3-none-any.whl
```

`pyproject.toml` names every file and folder that goes in (`only-include`), so a new top-level file in `src/python` stays out until it is named there. The version is `__version__` in `src/python/memory_guardian/__init__.py`, one of the [four places](updates.md#version-numbers) of a release; `pyproject.toml` holds no number. Its classifiers list each supported Python version; add one there when a new version is tested. `dist/` is ignored by Git, and `.vscodeignore` keeps `dist/python/` out of the VSIX.

One file of the package is itself a build output: `src/python/memory_guardian/report_page.html`, the report page. It is committed, so the build above, `pip install` from a checkout and the pre-commit hook need no Node.js. After a change in `src/typescript/report`, `src/typescript/compare` or `src/typescript/profile`, build it again and commit it:

```bash
npm run build:report       # node scripts/build-report.js; needs npm ci
```

`tests/client/test_report_standalone.js`, part of `npm test`, fails while the file is not the build of the current sources.

The page of the package on PyPI is `README.md`. PyPI resolves no relative link, so the build writes each relative link of the README as an address in the repository at the tag `v<version>`, and each relative image as the raw file at that tag (`[tool.hatch.metadata.hooks.fancy-pypi-readme]` in `pyproject.toml`). A link to a heading of the README itself stays as it is. The links work when the tag exists, which is the case for a release and not for a build of a branch.

## Install and run the Python package

```bash
pip install .                                                                      # from the repository root
pip install ".[lsp]"                                                               # with the language server
pip install dist/python/python_memory_guardian-<version>-py3-none-any.whl          # a wheel that you built
pip install "dist/python/python_memory_guardian-<version>-py3-none-any.whl[lsp]"   # with the language server
pip install path/to/python-memory-guardian                                         # from a checkout; pip builds it
```

Install it into the environment that runs your program: the profiler measures the interpreter that it runs on, and the messages of the check command quote sizes that the probe measures there.

| Command | Is the same as | Described in |
|---|---|---|
| `pmg check [options] [PATH ...]` | `python src/python/pmg_check.py ...` | [`pmg check`](../reference/cli/check.md) |
| `pmg explain [CODE ...]` | no script: the whole message of a rule, or the list of rules | [`pmg explain`](../reference/cli/explain.md) |
| `pmg report [options] [PROFILE]` | no script: a summary of a profile, or the report as an HTML file | [`pmg report`](../reference/cli/report.md) |
| `pmg profile [options] script.py [args]`, `pmg profile [options] -m module [args]` | `python src/python/pmg_profile.py ...`, and then a summary of the run | [`pmg profile`](../reference/cli/profile.md) |
| `pmg lsp` | `python src/python/guardian_server.py`, with the installed `pygls` in place of the bundled one | [`pmg lsp`](../reference/cli/lsp.md) |
| `pmg service-path` | prints the installed `pmg_service` folder, the value for `PYTHONPATH` in service mode | [`pmg service-path`](../reference/cli/service-path.md) |
| `pmg --version`, `pmg --help` | | |

`python -m memory_guardian` is the same command, for an environment whose `bin` folder is not on `PATH`. Every argument after the command goes to that command unchanged. The exit status is that of the command; an unknown command, or `pmg lsp` without its extra, exits with status 2.

## Check the Python package

```bash
npm run test:wheel                                        # build, then the test below
python tests/packaging/wheel_test.py --with-lsp           # the wheel of this version in dist/python/
python tests/packaging/wheel_test.py path/to/other.whl
```

`tests/packaging/wheel_test.py` first reads the archive: it must hold exactly the package files, no launcher or bundled package, the `pmg` entry point, the version of `package.json`, and no required package. Then it makes a virtual environment with the `venv` module of the Python that runs it, and installs the wheel with `pip --no-index`. No network is needed, and the install fails if the package needs any other package. In that environment it runs `pmg check`, `pmg profile`, `pmg report` and service mode, and compares each with the same command from the checkout on the same Python: the findings and exit status, the import path and arguments that a profiled script gets, the recorded command, and the call paths of the memory that the script holds at exit.

`--with-lsp` adds the part that needs the package index: it installs the `lsp` extra and asks the installed server for diagnostics over LSP. It prints the versions that the extra resolved to, which can differ from the versions that the extension bundles.

Run it with the oldest and the newest supported Python, as you do for the VSIX: the environment is always of the Python that runs the test. Exit status 1 means a check failed; 2 means that there is no wheel or no environment could be made. CI runs it with `--with-lsp` in every runtime job, after the VSIX check. `node scripts/py.js tests/static/cli_test.py`, part of `npm test`, tests the command from the checkout without a build.
