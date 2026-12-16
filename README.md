# Python Memory Guardian

Python Memory Guardian (PMG) finds Python code that uses too much memory or time. It reads your code and reports patterns that cost more than they appear to, and it measures your program when it runs. You can use it in two ways:

- **`pmg`, a Python package**, in a terminal, a CI job or a pre-commit hook. `pmg check` prints one line per finding and sets an exit status, as a type checker does. `pmg profile` measures a run and prints where the time and the memory went. `pmg report` shows that run as a report in your browser.
- **A VS Code extension.** It shows the same findings while you type, puts measured time and memory on your source lines, and shows a run as a report.

Both use the same rules, the same project policy file and the same profiler. The default profiler uses the Python standard library. Optional Memray capture adds allocator events.

<!-- SCREENSHOT: the Memory Guardian Report, Overview tab with the memory chart and the Phases table, next to a source file with inline labels. -->

## Key capabilities

- **Static rules, on the command line and while you type.** 38 rules find memory, CPU, I/O and concurrency patterns that cost more than they appear to. Examples are a full table in memory at one time, a new object per row, a list made only for one loop, a cache that only grows, a call that blocks in `async def`, row-by-row pandas code, a Spark Python UDF, and a `requests` call without a timeout. Each warning names the function and the variable, and gives a better pattern. The numbers in the whole message of a warning come from your own Python interpreter.
- **A policy for your project.** A `.memory-guardian.json` file sets the level of each rule, limits suppression comments and declares calls that your project does not allow. `pmg check` applies the same policy in a CI job.
- **Time for each line.** A sampler measures each line and divides its time into Python time, native time (C code) and wait time.
- **Memory evidence.** Fast mode observes process RSS. Precise snapshots show live traced block bytes and allocation source paths. Sampled growth stays at process scope; it cannot identify an allocating line or thread.
- **Retention and GC.** PMG identifies recent sustained-growth candidates and bounded owner paths. GC callbacks measure collection frequency, pauses, collected objects and uncollectable objects. A cycle alone is not a leak.
- **Explicit diagnostic evidence.** Workload, cleanup, copy, structure and shared-access annotations can reproduce problems. Confirmed logical lost updates require conflicting access events and an incorrect observed outcome. Unannotated access remains unavailable.
- **Phases.** The report divides the run into phases (for example ingest, process, verify) and shows the new memory that each phase needed.
- **Comparison of two runs.** Save a run as a baseline, change your code, and compare. PMG marks a change as better or worse only when it is larger than the normal difference between two equal runs.
- **Results that tell their limits.** Each value states how PMG measured it and what it cannot show. A summary file, `.pmg/summary.json`, gives the same data to scripts and AI agents.
- **One function at a time.** Precise mode can trace only one function, so the rest of the program runs at full speed.

## PMG can help you

- Find which lines use the most time, and if the time is in Python, in C code, or in waits.
- Find source paths for live traced memory, and bounded paths to its owners.
- Investigate unwanted retention with repeated workloads and declared cleanup points.
- Find out if a change to the code decreased the time or the memory.
- See which static warnings have a cost in your real program.

> **Note:** PMG works on Linux, macOS and Windows, and in Dev Containers, Codespaces, Docker, WSL and Remote-SSH. It supports CPython 3.9 to 3.14. See the [limits](docs/07-technical-design.md#10-limits).

## Get started

### On the command line

You need Python 3.9 or later. The package installs no other package. Install it into the environment that runs your code:

```bash
pip install python-memory-guardian
```

Check a folder. Each line ends with the code of its rule, and the last line states the result:

```console
$ pmg check app
app/api.py:5:17: warning: fetch() — sum([...]) builds the whole list before sum sees the first item; drop the brackets  [memory-swell.list-arg]
app/api.py:5:22: warning: fetch() — requests.get() has no timeout and waits for ever when the server stops answering; pass timeout=  [io-wait.http-no-timeout]
app/db.py:2:16: warning: load() › `cur` — fetchall() loads all remaining result rows at once; iterate the cursor or use fetchmany()  [heap-inflation]
Each line is a summary. --format full prints the whole message of each finding; pmg explain CODE explains one rule.
Files checked: 2. Findings: warning 3. Result: pass, none at or above error.
```

```bash
pmg explain heap-inflation       # the cost, the alternatives, and how to silence the rule or change its level
pmg check --fail-on warning app  # exit status 1 on a warning; the default fails on an error
pmg profile app.py               # run a script under the profiler; ends with a summary of time and memory
pmg report --open                # that run as the full report in your browser
```

The [project policy guide](docs/08-project-policy.md#check-from-the-command-line) has the options, a CI job and the pre-commit hook. The [profiler command line](docs/reference/cli.md) has the options of `pmg profile` and of `pmg report`. The report in the browser is the report of the extension, as one HTML file that you can keep or send.

### In VS Code

You need VS Code 1.82 or later and Python 3.9 or later. Install the extension, open your project folder, and open a `.py` file: warnings show while you type. To measure your program, click the **pulse icon** in the editor title bar. The [quick start](docs/01-quickstart.md) gives the steps.

## Documentation

| Section | Pages |
|---|---|
| **Getting started** | [The command line](#on-the-command-line) · [Quick start in VS Code](docs/01-quickstart.md) |
| **How to use PMG** | [Project policy](docs/08-project-policy.md): rule levels, your own rules, `pmg check` in a terminal, a CI job and a pre-commit hook · [Using the extension](docs/02-using-the-extension.md): the report, labels, Compare tab, run summary, settings · [Container and remote setup](docs/03-container-setup.md) |
| **Concepts** | [Technical description](docs/07-technical-design.md): how PMG measures time and memory, its cost, and its limits |
| **Reference** | [Rules](docs/06-rules.md) · [Profiler command line](docs/reference/cli.md) · [Profile format](docs/reference/profile-format.md) · [Summary schema](docs/pmg-summary.schema.json) |
| **Project information** | [Changelog](CHANGELOG.md) · [Developer setup](docs/04-developer-setup.md) · [Build, install and release](docs/05-build-and-release.md) · [Feature map](docs/feature-map.md) · [License](LICENSE) |

[docs/00-guides.md](docs/00-guides.md) lists all pages.

## Development

```bash
npm ci
npm run vendor:python
npm test
```

See [developer setup](docs/04-developer-setup.md).
