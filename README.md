<div align="center">

# Python Memory Guardian

**Find the Python code that wastes memory or time, then measure what it really costs.**

A command-line tool and a VS Code extension. The command-line tool installs no other packages.

![License](https://img.shields.io/badge/license-MIT-blue)
![Python](https://img.shields.io/badge/python-3.9%20to%203.14-blue)
![VS Code](https://img.shields.io/badge/VS%20Code-1.82%2B-blue)
![Rules](https://img.shields.io/badge/static%20rules-38-orange)
![Dependencies](https://img.shields.io/badge/pmg%20dependencies-none-brightgreen)

[Quick start](#quick-start) · [What it finds](#what-it-finds) · [Profiling](#profiling) · [VS Code](#vs-code) · [CI](#use-it-in-ci) · [How it works](#how-it-works) · [Known limits](#known-limits) · [Documentation](docs/index.md)

</div>

---

Python Memory Guardian (PMG) works in two steps. It reads your code and warns about patterns that cost more than they appear to, such as loading a whole table at once. Then it runs your program and shows which lines really use the time and the memory, so you fix the ones that matter.

![The report of one run: run time, peak memory, and a chart of process memory over time](docs/images/report-overview.png)

*One run of [the example pipeline](examples/profiling-workloads/generators.py). It does the same job twice. Memory climbs to 489 MB while the version built on lists runs, then stays almost flat while the version built on generators runs.*

## Highlights

- **Warnings that explain themselves.** Each one names the function and the variable, and suggests a better pattern.
- **Time for every line.** PMG separates time spent in Python, in C code and in waiting.
- **Memory you can trace.** See which lines held memory at the peak, what was released, and what may still be holding the rest.
- **Before and after.** Compare two runs. PMG calls a change better or worse only when it is larger than the normal difference between runs.
- **One set of rules everywhere.** The terminal, CI and the editor use the same rules and the same project policy file.
- **Honest results.** The report says how each value was measured and what it cannot show.

## Quick start

You need Python 3.9 or later, and Git. PMG is not on PyPI yet, so install it from GitHub, into the environment that runs your code:

```bash
pip install git+https://github.com/AashishTangnami/python-memory-guardian
```

Check a folder:

```console
$ pmg check app
app/api.py:5:16: warning: fetch() — sum([...]) builds the whole list before sum sees the first item; drop the brackets  [memory-swell.list-arg]
app/api.py:5:21: warning: fetch() — requests.get() has no timeout and waits for ever when the server stops answering; pass timeout=  [io-wait.http-no-timeout]
app/db.py:2:28: warning: load() › `cur` — fetchall() loads all remaining result rows at once; iterate the cursor or use fetchmany()  [heap-inflation]
Each line is a summary. --format full prints the whole message of each finding; pmg explain CODE explains one rule.
Files checked: 2. Findings: warning 3. Result: pass, none at or above error.
```

Then measure a script and open the report in your browser:

```bash
pmg profile app.py
pmg report --open
```

| Command | What it does |
| --- | --- |
| `pmg check [PATH ...]` | Checks files or folders. Does not run your code |
| `pmg explain CODE` | Explains one rule: the cost, the alternatives, and how to silence it |
| `pmg profile script.py` | Runs a script and measures it, then prints a summary |
| `pmg report` | Prints that summary again. `--open` shows the full report, `--html` saves it as one file you can send |

## What it finds

PMG has 38 rules. These are some of them:

| Pattern | Why it costs | Rule |
| --- | --- | --- |
| `cursor.fetchall()` on a large result | Every row is in memory at once | `heap-inflation` |
| `rows.append({...})` for each row of a stream | One Python object per row, all kept | `ram-fragmentation.append` |
| `f.readlines()` on a large file | The whole file, as separate strings | `text-inflation.whole-file` |
| `rows = list(gen())`, then one loop | A full list where one item at a time is enough | `memory-swell.list-once` |
| A module-level dict that only grows | Memory that is never given back | `memory-swell.module-growth` |
| `time.sleep()` inside `async def` | Blocks every other task | `single-thread-stall.async-blocking` |
| `df.apply(f, axis=1)` | One Python call per row | `cpu-bound.pandas-apply-rows` |
| `requests.get(url)` without a timeout | Can wait for ever | `io-wait.http-no-timeout` |

A warning is something to look at, not proof of a problem. The [rules reference](docs/06-rules.md) lists every rule, when it fires and when it stays quiet.

## Profiling

Choose how much detail you need with `--memory`:

| Mode | What you get | Cost |
| --- | --- | --- |
| `fast` (default) | Time for each line, and the memory of the whole process over time | 1.04 to 1.36 times the normal run time |
| `precise` | Also which lines hold memory, and what may keep it alive | About 11 to 13 times on the same example, which creates millions of small objects. Less on most code |
| `off` | Time only | |

*The costs were measured on the example pipeline; [the measurement record](docs/concepts/accuracy.md#measurement-record) has the details. To make precise mode cheaper, use a smaller input, or trace one function with `--trace-function NAME` (Python 3.12 or later).*

| Where the memory went | Where the time went |
| --- | --- |
| ![Memory diagnosis: a line that held 58 MB at its peak and released it, with what to check next](docs/images/report-memory-diagnosis.png) | ![Stack Explorer: the call stacks of a run, with wider boxes for more time](docs/images/report-stack-explorer.png) |

The profiler can also measure [one function of a running service](docs/guides/services.md), call by call. For scripts, a [memory guard](docs/advanced/memory-guard.md) can stop a run when memory pressure rises.

### Try it on the example

```bash
git clone https://github.com/AashishTangnami/python-memory-guardian
cd python-memory-guardian/examples/profiling-workloads
pmg profile generators.py --records 200000 --mode both
pmg report --open
```

## VS Code

The extension shows the same warnings while you type, puts measured time and memory next to your source lines, and opens the same report in the editor.

It is not on the Marketplace yet, so build it from a clone. You need Node.js 22 or later, Python 3.9 or later, [uv](https://docs.astral.sh/uv/), and the `code` command. On macOS or Linux:

```bash
node scripts/install-local.js
```

On Windows, follow [Build and install](docs/contributing/extension.md).

1. Reload VS Code and open your project folder.
2. Open a `.py` file. Warnings appear as you type.
3. Click the **pulse icon** in the editor title bar to profile the file.

The [user guide](docs/user-guide.md) covers the report, the settings, and work in containers, WSL and over SSH.

## Use it in CI

`pmg check` sets an exit status, so it can fail a build:

```bash
pmg check --fail-on warning app
```

A `.memory-guardian.json` file in your project sets the level of each rule, and can add rules for calls your team does not allow:

```json
{
  "version": 1,
  "rules": {
    "heap-inflation": "error",
    "memory-swell.list-once": "off"
  }
}
```

See the [project policy format](docs/08-project-policy.md) and [CI and pre-commit examples](docs/guides/ci.md).

## How it works

- **The checker** reads your source as a syntax tree. It never runs it.
- **The profiler** runs your script in your own Python. It samples the running line for time. In precise mode it uses Python's `tracemalloc` for memory.
- **The report** is one HTML page, the same in the browser and in the editor.

| Path | What it is |
| --- | --- |
| [src/python/memory_guardian/](src/python/memory_guardian/) | The `pmg` command, the rules and the Python language server |
| [src/python/pmg_profiler/](src/python/pmg_profiler/) | The profiler |
| [src/typescript/](src/typescript/) | The VS Code extension and the report |
| [src/rust/](src/rust/) | An optional language server with the same rules. A test compares its warnings with the Python server's |
| [examples/](examples/) | Programs to try PMG on |

The [technical document](docs/technical-document.md) explains each part in depth.

## Known limits

| Limit | What it means |
| --- | --- |
| **One process** | The profiler does not follow child processes, such as `multiprocessing` workers |
| **It samples** | Memory that is allocated and freed between two samples can be missed |
| **C code** | Time in C or C++ code shows on the Python line that called it, not on the C function |
| **No GPU** | GPU time and memory are not measured |
| **Free-threaded Python** | No time per line on builds such as 3.13t. Memory in precise mode still works |
| **CPython only** | Not tested on PyPy or other interpreters |
| **Tested platforms** | PMG is written for Linux, macOS and Windows, but automatic tests currently run on Linux only |

The [full list](docs/concepts/accuracy.md#limits) has the details.

## Documentation

Start with the [documentation home](docs/index.md) or [preview the searchable site locally](docs/contributing/documentation.md).

| Document | Read it to |
| --- | --- |
| [Tutorial](docs/tutorial/check.md) | Follow a warning through to a measured change |
| [User guide](docs/user-guide.md) | Profile scripts, interpret reports and work in containers |
| [Command reference](docs/reference/cli/index.md) | Find flags, defaults and exit codes |
| [Rules](docs/06-rules.md) | Look up a warning and compare alternatives |
| [Project policy](docs/08-project-policy.md) | Set rule levels and define your own checks |
| [Technical guide](docs/technical-document.md) | Understand measurements, limits and development workflows |
| [Changelog](CHANGELOG.md) | See what changed |

## Development

You need Node.js 22 or later, Python 3.9 or later, uv and Rust.

```bash
npm ci
npm run vendor:python
npm test
```

See [Development](docs/contributing/development.md) for the project layout and the tests.

## License

[MIT](LICENSE), copyright Aashish Tangnami.
