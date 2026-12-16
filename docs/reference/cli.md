# Profiler command line

This page is about the profiler. The command that checks files against the static rules, `pmg_check.py`, is in the [project policy guide](../08-project-policy.md#check-from-the-command-line).

The editor command **Profile Current File** runs `src/python/pmg_profile.py`. You can also run this script from a terminal (keep it beside its `pmg_profiler` folder), for example on a server or in a script. Default modes use the Python standard library; optional allocator capture needs Memray. You do not have to install the extension.

```
python src/python/pmg_profile.py [--out FILE] [--root DIR ...] [--interval SECONDS]
                             [--memory fast|precise|off] [--frames N]
                             [--monitoring off|lines] [--trace-function NAME]
                             [--diagnostics] [--allocation-backend sampled|memray]
                             [--allocation-detail full|system]
                             [--memory-guard auto|off] [--memory-limit-mb MIB]
                             [--memory-reserve-mb MIB]
                             script.py [script arguments...]

python src/python/pmg_profile.py [options] -m module [module arguments...]
```

Use the Python that runs your program. The default [memory guard](../memory-guard.md) launches a separate instrumented child process. With `--memory-guard off`, the profiler runs the target in its own process.

## Options

| Option | Default | Function |
|---|---|---|
| `--out FILE` | `.pmg/profile.json` | The profile file to write. A relative path starts from the current folder when the profiler starts. The profiler makes the folder if necessary. |
| `--root DIR` | the folder of the script (with `-m`, the current folder) | Only files below this folder are "your code". Time and memory go to lines in these files. Files in `site-packages` and in the standard library are never your code. Give it more than once when your code is in several folders, for example a framework in one repository and the integration that uses it in another: `--root . --root ../framework`. A folder inside another adds nothing. The profile lists the folders in `run.roots`. The editor passes every workspace folder, the file's own first. |
| `--interval SECONDS` | `0.01` | The time between two samples. It must be more than zero. |
| `--memory fast` | yes | Time and timestamped process RSS observations. No allocating-line attribution. |
| `--memory precise` | | Time, live traced block bytes at peak and last snapshots, allocation tracebacks, recent retention candidates and bounded owner paths. Net growth and transient peaks remain process observations. High cost on allocation-heavy code. |
| `--memory off` | | Time and GC callbacks. RSS and traced memory are unavailable. |
| `--frames N` | `4` | The traceback depth that `tracemalloc` records in precise mode, from 1 to 64. A larger value connects more library memory to your lines, but it is slower. Before 1.9.3 the default was 2, which left most of the peak inside library code on JSON-heavy runs. |
| `--monitoring lines` | `off` | Records which lines of your code ran, with `sys.monitoring`. Python 3.12 or later. The time values still come from samples. |
| `--trace-function NAME` | | Precise mode only while functions with this name, or this qualified name (`Class.method`), run. All other code runs at full speed. It needs `--memory precise` and Python 3.12 or later. There is no leak detection and no native memory estimate in this mode. |
| `--diagnostics` | off | Enable the cooperative [diagnostic API](../diagnostics.md), with saved `<out>.events.jsonl`. Workload checkpoints, cleanup, copy/structure and access annotations supply explicit evidence. Unannotated operations have no access coverage. |
| `--allocation-backend memray` | sampled | Optional [allocator event capture](../allocations.md). Requires Memray in the target interpreter; writes a binary artifact beside the profile. Allocator blocks, native memory and RSS remain separate quantities. |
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
python src/python/pmg_profile.py --memory precise app.py --records 20000 --mode both
python src/python/pmg_profile.py --memory fast -- -script.py --verbose
```

### Run a module: `-m`

`-m MODULE` runs a module as `python -m MODULE` does: a package runs its `__main__` module, the module gets `__name__ == "__main__"` with its package set, so relative imports work, and the current folder is first on `sys.path`. Every argument after the module name goes to the module, also one that starts with `-`. Put the profiler's own options before `-m`.

```bash
python src/python/pmg_profile.py --memory fast -m integration_framework.executors.container_job --step ingest
python src/python/pmg_profile.py -m mypackage --verbose
```

With `-m`, the default `--root` is the current folder, not the folder of the module file. The profile's `script` is the file that ran (for a package, its `__main__.py`). The parent packages are imported before profiling starts, as `python -m` does, so their import time is not in the profile. The profiler does not start console commands such as `gunicorn` or `celery`; run their module with `-m` where they have one.

The profile records script arguments in `run.argv` and the complete profiler invocation and initial directory in `run.command` and `run.cwd`. The Compare tab uses arguments to warn about different workloads. Reproduction must use the recorded target interpreter and environment.

## Service mode: one profile per call

A service, such as a web API that runs a pipeline for each request, does not stop after one run. Service mode profiles each call of one function inside the running process, from the moment it is called until it returns or raises, and writes a profile for each call. The service keeps running. It needs no change to the service's command or code: environment variables switch it on, and a startup hook loads it into every Python process that starts with them.

| Variable | Required | Value |
|---|---|---|
| `PYTHONPATH` | yes | the folder `src/python/pmg_service` (it holds the startup hook, `sitecustomize.py`); add it in front of any existing value |
| `PMG_PROFILE` | yes | `1`. Without it the hook does nothing, so one stray variable cannot switch profiling on |
| `PMG_PROFILE_OUT` | yes | the folder for the profiles. Each call writes `<folder>/<service>/<process id>-<call number>.json` |
| `PMG_PROFILE_ENTRY` | yes | the function whose calls become profiles, as `module:function`, for example `integration_framework.executors.shared.core:run_pipeline_steps`. `module:Class.method` works too, and an `async def` function |
| `PMG_PROFILE_SERVICE` | no | a name for the service, also the sub-folder; default: the name of the current folder |
| `PMG_PROFILE_MEMORY` | no | `fast` (default), `precise` or `off` |
| `PMG_PROFILE_ROOTS` | no | the folders whose files count as your code, separated by `:` (`;` on Windows); default: the current folder |
| `PMG_PROFILE_HELPERS` | no | the folder that holds `pmg_profiler` (`src/python`). Needed only when `sitecustomize.py` is copied away from it, into `site-packages` (see below) |

The hook prints one line when profiling is on, with the process ID (`[pmg] service profiling is on in process 4321 ...`), one when it finds the function, and one for each profile written. A wrong value prints the reason and the service starts without profiling; the hook never stops a service. If the image already has a `sitecustomize` module, the hook runs it too.

**When a process manager replaces `PYTHONPATH`.** Some servers and function hosts start their Python workers with a `PYTHONPATH` of their own, which drops the hook's folder: no profile appears, and the log has no start-up line from the worker's process ID (a Python-based manager can still print one for itself). Then put the hook where every Python process finds it whatever `PYTHONPATH` says, the interpreter's `site-packages`, and set `PMG_PROFILE_HELPERS` to the folder that holds `pmg_profiler`. In a container, mount the file there (see the [container recipe](../03-container-setup.md#profile-a-service-that-runs-in-a-container)). A `sitecustomize.py` that the image already has in that folder is then hidden by the mount.

**Tested environments.** `tests/profiler/service_test.py` and `tests/profiler/service_environments_test.py` run service mode in stand-ins built from the standard library: a threaded HTTP server; an asyncio server shaped like uvicorn running FastAPI (a sync function called inside `async def`, an `async` entry, and work in a thread pool as `BackgroundTasks` does); a reloader parent with the server as a child process; a host that starts its worker with a replaced or an extended `PYTHONPATH`, and the `site-packages` remedy; and the editor's parser and container path mapping on a profile written under another folder. Real uvicorn, FastAPI, Azure Functions and Docker were not run, and none of it ran on Windows or Linux.

What a profile of one call contains:

- The calling thread, and threads that start during the call (for example a pipeline's worker pool). Threads that were already waiting, such as the server's own, are not sampled. A server that starts a thread per request puts a concurrent request's thread in the profile too.
- One call at a time. A call that starts while another is being profiled runs unprofiled, and the profile being recorded counts it in `run.service.skipped_concurrent_calls`.
- `run.service` also gives the entry, the call number, the process ID, the thread, the start time and the outcome (`returned`, or `raised` and the exception type).
- No memory guard: a budget stop would end the service. Use fast mode for a service under load, and precise mode for one call at a time.
- The line where your code calls the function can get a sample of the profiler's own start and stop.

Open a profile with **Python Memory Guardian: Open Saved Report** in the editor. In container mode the editor maps the container paths in it to your files.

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

The profile format is in [profile-format.md](profile-format.md).

## Examples

Measure time and process memory:

```bash
python src/python/pmg_profile.py app.py
```

Find which code keeps memory, with a smaller input:

```bash
python src/python/pmg_profile.py --memory precise app.py --records 20000
```

Trace Python allocations only in one function:

```bash
python src/python/pmg_profile.py --memory precise --trace-function process_eager app.py
```

Connect more library memory to your lines (slower):

```bash
python src/python/pmg_profile.py --memory precise --frames 6 app.py
```

To show the result in VS Code, open the profile file and click the graph icon in the editor title bar. You can also run **Python Memory Guardian: Open Saved Profile Report**.

## In a container

In container mode, the extension copies `pmg_profile.py`, `pmg_diagnostics.py` and the `pmg_profiler` folder to `.pmg/` in your project and runs `.pmg/pmg_profile.py` with `pythonMemoryGuardian.container.execPrefix`. To do the same by hand:

```bash
docker compose exec -T app python /app/.pmg/pmg_profile.py --out /app/.pmg/profile.json /app/src/service.py
```

The paths in this profile are container paths. The extension changes them to host paths when it loads the profile. See [container and remote setup](../03-container-setup.md).

`--allocation-detail system` omits individual Python allocator requests in Memray capture. The default is `full`. Reports mark the lost coverage as unavailable.
