# pmg profile

Run a script or module and save its measurements. For a static scan without execution, use [`pmg check`](check.md).

```text
pmg profile [options] script.py [script arguments...]
pmg profile [options] -m module [module arguments...]
```

```bash
pmg profile --memory fast --out .pmg/first.json app.py --records 20000
pmg report --open .pmg/first.json
```

The [installed command](../../getting-started/installation.md) launches `pmg_profile.py` in its own Python environment. The editor calls that file directly. In a checkout you can replace `pmg profile` with `python src/python/pmg_profile.py` and keep the same arguments. The profile's `run.command` records the launcher file. Default modes need only the standard library. Optional allocator capture needs Memray.

Use the Python that runs your program. The default [memory guard](../../advanced/memory-guard.md) launches a separate instrumented child process. With `--memory-guard off`, the profiler runs the target in its own process.

## Profiler options

| Option | Default | Function |
|---|---|---|
| `--out FILE` | `.pmg/profile.json` | The profile file to write. A relative path starts from the current folder when the profiler starts. The profiler makes the folder if necessary. |
| `--root DIR` | the folder of the script (with `-m`, the current folder) | Only files below this folder are "your code". Time and memory go to lines in these files. Files in `site-packages` and in the standard library are never your code. Give it more than once when your code is in several folders, for example a framework in one repository and the integration that uses it in another: `--root . --root ../framework`. A folder inside another adds nothing. The profile lists the folders in `run.roots`. The editor passes every workspace folder, the file's own first. |
| `--interval SECONDS` | `0.01` | The time between two samples. It must be more than zero. |
| `--memory fast` | default | Time and timestamped process RSS observations. No allocating-line attribution. |
| `--memory precise` | | Time, live traced block bytes at peak and last snapshots, allocation tracebacks, recent retention candidates and bounded owner paths. Net growth and transient peaks remain process observations. High cost on allocation-heavy code. |
| `--memory off` | | Time and GC callbacks. RSS and traced memory are unavailable. |
| `--frames N` | `4` | The traceback depth that `tracemalloc` records in precise mode, from 1 to 64. A larger value connects more library memory to your lines, but it is slower. Before 1.9.3 the default was 2, which left most of the peak inside library code on JSON-heavy runs. |
| `--monitoring lines` | `off` | Records which lines of your code ran, with `sys.monitoring`. Python 3.12 or later. The time values still come from samples. |
| `--trace-function NAME` | | Precise mode only while functions with this name, or this qualified name (`Class.method`), run. All other code runs at full speed. It needs `--memory precise` and Python 3.12 or later. There is no leak detection and no native memory estimate in this mode. |
| `--diagnostics` | off | Enable the cooperative [diagnostic API](../../advanced/diagnostics.md), with saved `<out>.events.jsonl`. Workload checkpoints, cleanup, copy/structure and access annotations supply explicit evidence. Unannotated operations have no access coverage. |
| `--allocation-backend memray` | sampled | Optional [allocator event capture](../../advanced/allocator-capture.md). Requires Memray in the target interpreter; writes a binary artifact beside the profile. Allocator blocks, native memory and RSS remain separate quantities. |
| `--allocation-detail full\|system` | full | With Memray: `system` omits individual Python allocator requests. Reports mark the lost coverage as unavailable. |
| `--memory-guard auto\|off` | auto | External RSS and available-memory guard. Linux also caps virtual address space. Unsupported observations refuse execution; polling can overshoot. |
| `--memory-limit-mb MIB` | 0 | Optional smaller budget in MiB. Zero uses 25% of initially available memory. Includes in-process profiling costs. |
| `--memory-reserve-mb MIB` | 512 | Available-memory reserve in MiB, bounded to half initial availability. |

The profiler stops with an error (exit code 2) if:

- There is no script and no `-m MODULE`, or the module cannot be found.
- `--interval` is zero, negative or infinite.
- `--frames` is less than 1 or more than 64.
- `--trace-function` has no name, the memory mode is not `precise`, or Python is older than 3.12.
- Memory options are invalid, effective budget is below 64 MiB, or required initial guard observations are unavailable.
- The folder of `--out` is named `.pmg` and is a symbolic link or a file. A cloned project can contain such a link, so the profiler refuses it before the script runs. Remove it; the profiler creates the folder again. Other folders in `--out` are your choice and may be links.

## Script arguments

All arguments after the script go to your script without change. Your script sees them in `sys.argv`, and `sys.argv[0]` is the full path of the script. If the first argument after the options is `--`, the profiler removes it. Use `--` when your script name starts with `-`.

```bash
pmg profile --memory precise app.py --records 20000 --mode both
pmg profile --memory fast -- -script.py --verbose
```

<a id="run-a-module--m"></a>

### Run a module: `-m`

`-m MODULE` runs a module as `python -m MODULE` does: a package runs its `__main__` module, the module gets `__name__ == "__main__"` with its package set, so relative imports work, and the current folder is first on `sys.path`. Every argument after the module name goes to the module, also one that starts with `-`. Put the profiler's own options before `-m`.

```bash
pmg profile --memory fast -m integration_framework.executors.container_job --step ingest
pmg profile -m mypackage --verbose
```

With `-m`, the default `--root` is the current folder, not the folder of the module file. The profile's `script` is the file that ran (for a package, its `__main__.py`). The parent packages are imported before profiling starts, as `python -m` does, so their import time is not in the profile. The profiler does not start console commands such as `gunicorn` or `celery`; run their module with `-m` where they have one.

The profile records script arguments in `run.argv` and the complete profiler invocation and initial directory in `run.command` and `run.cwd`. The Compare tab uses arguments to warn about different workloads. Reproduction must use the recorded target interpreter and environment.

## When the profile is written

The profiler writes the profile when your script stops:

| How the script stops | Profile | Exit code of the profiler |
|---|---|---|
| The script ends normally | Written | 0 |
| Memory guard observes budget/reserve pressure or loses observations | Incomplete profile and `.guard.json`; no inferred leak/OOM | 3 |
| `sys.exit(n)` | Written | `n` (1 if the value is not a number; 0 for `None`) |
| An exception that the script does not catch | Written. The traceback shows in the terminal. | 1 |
| Ctrl+C (SIGINT) | Written with the data up to that time | 130 |
| SIGTERM, for example `docker stop` | Written with the data up to that time | 143 without the memory guard; 130 with it |
| SIGKILL, or the system stops the process because it has no memory | **Not written** | The process stops |

If threads that are not daemon threads still run when the script ends, the profiler waits for normal Python thread shutdown. Then it writes the profile. After Ctrl+C or SIGTERM it does not wait for them.

A long-running program, such as a web server that runs a pipeline per request, is profiled the same way: start it through the profiler, send it work, and stop it with Ctrl+C or SIGTERM. The profile covers the whole time it ran, including the time it waited for requests.

- With the memory guard (the default), Ctrl+C or SIGTERM reaches the guard, which passes it on to the program as Ctrl+C and waits up to 60 seconds while the program writes its profile. A second Ctrl+C, or the memory budget, stops the program at once, without its line data. On Windows the guard sends nothing: a Ctrl+C in the console reaches the program directly.
- `docker stop` waits 10 seconds before it kills the container. A profile in precise mode can take longer to write; use `docker stop -t 60`.
- If your program installs its own SIGTERM handler, that handler decides what happens. The profile is written when the program then exits normally or calls `sys.exit()`.

The profiler writes the profile to a temporary file first, then renames it. Thus a reader never sees a half-written file. At the end, the profiler shows this line on standard error:

```
[pmg] profile written to /path/to/.pmg/profile.json
```

The [technical document](../formats.md) defines the profile format.

## Command-line examples

Measure time and process memory:

```bash
pmg profile app.py
```

Find which code keeps memory, with a smaller input:

```bash
pmg profile --memory precise app.py --records 20000
```

Trace Python allocations only in one function:

```bash
pmg profile --memory precise --trace-function process_eager app.py
```

Connect more library memory to your lines (slower):

```bash
pmg profile --memory precise --frames 6 app.py
```

To show the result without the editor, use [`pmg report`](report.md). To show it in VS Code, open the profile file and click the graph icon in the editor title bar. You can also run **Python Memory Guardian: Open Saved Profile Report**.
