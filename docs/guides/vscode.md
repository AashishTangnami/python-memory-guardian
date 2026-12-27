# Check and profile a script

Python Memory Guardian combines static warnings with runtime measurements. Use the warnings to choose what to inspect, then profile a representative workload to see where time and memory actually go. For how each measurement works and its limits, see the [technical document](../technical-document.md).

## Interpreter and backend

Set `pythonMemoryGuardian.interpreter` to the interpreter your project uses, for example `/usr/bin/python3`, `C:\Python312\python.exe`, or the full path to `.venv/bin/python`. An empty setting uses `python3` (or `python` on Windows) from VS Code's PATH.

**Profile Current File** picks the interpreter for each file. It uses the setting of the file's workspace folder (the setting can differ per folder in a multi-root workspace). When that is empty, it uses the nearest virtual environment: a `.venv` or `venv` folder in the file's folder or a parent folder, up to the workspace folder. A repository with one environment per project, such as an integration catalogue with `integrations/<name>/.venv`, then profiles each project on its own environment without any setting. The interpreter probe and the Python language server use the workspace-level setting only, because there is one of each per window. The default Python backend runs its language server and profiler with that interpreter. The optional Rust backend uses a packaged native server for static analysis; profiling still uses Python. Select it with `pythonMemoryGuardian.backend: "rust"` only if the installed package contains the matching Rust binary.

The interpreter probe measures details such as object sizes and GIL state, and warnings quote them. If it fails, warnings use wording without those measurements. Check **View → Output → Python Memory Guardian** for probe and server errors.

## Static warnings

Open a Python file to receive warnings while editing and on save. The [rules reference](../06-rules.md) lists every code, what triggers it, and how to silence one finding (`# memory-guardian: ignore` on its line). A warning describes a likely cost in a syntax pattern; profile to see whether it costs anything in your program.

To set the level of a rule for a whole repository, turn a rule off, or add rules for calls in your own code, add a [project policy](../08-project-policy.md) file. The editor applies it to every Python file below it and applies a change when you save the file.

## Profile a script

To practice, profile one of the scripts in [`examples/profiling-workloads/`](../../examples/profiling-workloads/), which compare memory-heavy and lighter ways to do the same job.

1. Save the Python file you want to run. It must be runnable as a script (`python yourfile.py`).
2. Click the **pulse icon** in the editor title bar, or run **Python Memory Guardian: Profile Current File** from the Command Palette.
3. Choose a memory mode:

    | Mode | What it records | Cost |
    |---|---|---|
    | **fast** (default) | Sampled time, call stacks, process memory (RSS) and Python GC callbacks | Cost depends on the workload and process startup; RSS cannot identify allocating lines or retained objects |
    | **precise** | Adds retained Python-block allocation tracebacks, recent growth and bounded holder evidence | `tracemalloc` adds substantial allocation overhead; snapshot profiling does not measure total allocation traffic |
    | **precise, only while `f()` runs** | Retained tracebacks for one function; offered when the cursor is inside it (Python 3.12+) | Lower cost outside `f`; exit retention and whole-run growth/native residuals are unavailable |
    | **time only** | Sampled time, call stacks and Python GC callbacks | Process RSS and Python allocation observations are unavailable |

4. Your program runs in a terminal panel. To stop it early, press **Ctrl+C**; a partial profile is still saved.
5. When it finishes, the **Memory Guardian Report** opens and measured lines get inline labels. The data is stored in `.pmg/profile.json` under the workspace folder; add `.pmg/` to your `.gitignore`.

The pulse icon runs the script with no arguments. If your script needs some, run **Python Memory Guardian: Profile Current File with Arguments...** from the Command Palette or the editor title bar's **...** menu and enter them (for example `--records 20000 --mode both`). They are remembered per file for that command; press Escape to cancel. A smaller input usually shows the same memory pattern in a fraction of the time.

**Memory guard.** An external [memory guard](../advanced/memory-guard.md) supervises each run by default. It takes a budget from the available system or container memory, includes the profiler's own cost, and keeps incomplete evidence when it stops a run. A stopped run does not establish a leak or an optimization.

Use **fast** for timing comparisons and **precise** when investigating who retains memory. Memory growth alone does not establish a leak.

On Python 3.12+, set `pythonMemoryGuardian.profile.monitoring` to `lines` to also record which of your lines executed. It can add overhead. It prevents an executed line that the sampler missed from being treated as cold; it does not replace sampled timing. If Python lacks `sys.monitoring` or another tool owns its profiler ID, the report says line-event coverage is unavailable.
