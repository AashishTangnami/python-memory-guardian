# Python Memory Guardian: user guide

This guide is for developers who use Python Memory Guardian (PMG) on their own code, in VS Code or from a terminal. For how each measurement works and how far to trust it, see the [technical document](technical-document.md).

| Goal | Where |
|---|---|
| Install the `pmg` command and check a folder | [README](../README.md#on-the-command-line), then [check from the command line](08-project-policy.md#check-from-the-command-line) |
| Install and try the extension | [Quick start](#1-quick-start) |
| Use the report, labels, Compare tab, run summary and settings | [Using the extension](#2-using-the-extension) |
| Work in a container, WSL, or over SSH | [Containers and remote machines](#3-containers-and-remote-machines) |
| Run the profiler from a terminal; its options and exit codes | [Profiler command line](#4-profiler-command-line) |
| See a profile without VS Code | [`pmg report`](#see-the-result-without-the-editor-pmg-report) |
| Profile a running service or API, one profile per request | [Service mode](#service-mode-one-profile-per-call), [in a container](#profile-a-service-that-runs-in-a-container) |
| Fix a problem | [Troubleshooting](#5-troubleshooting) |
| Look up a warning and its rule | [Rules reference](06-rules.md) |
| Set rule levels for a project, declare your own rules, check files in CI | [Project policy](08-project-policy.md) |
| Limit profiling memory and understand budget stops | [Memory guard](technical-document.md#4-memory-guard) |
| Read `.pmg/profile.json` or `.pmg/summary.json` from a script or agent | [Profile and summary format](technical-document.md#8-profile-and-summary-format) |

## Contents

- [1. Quick start](#1-quick-start)
- [2. Using the extension](#2-using-the-extension)
- [3. Containers and remote machines](#3-containers-and-remote-machines)
- [4. Profiler command line](#4-profiler-command-line)
- [5. Troubleshooting](#5-troubleshooting)

## 1. Quick start

Use this section to install Python Memory Guardian and inspect your first Python file in VS Code.

### Requirements

- VS Code 1.82 or newer
- Python 3.9 or newer on the machine where the extension runs
- A folder containing a Python script you can run

The extension bundles its Python server dependencies. You do not need to install them into your project's environment.

### Step 1: install

If the extension has been published to the Marketplace, install it from VS Code's Extensions view. Otherwise, obtain a `.vsix` from a maintainer or [build one locally](technical-document.md#12-build-and-install), then run **Extensions: Install from VSIX…** from the Command Palette and reload VS Code.

For a Dev Container, WSL, or Remote-SSH workspace, install the extension in that remote environment. See [Containers and remote machines](#3-containers-and-remote-machines).

### Step 2: select the interpreter

Open your project **folder** in VS Code. In Settings, search for `pythonMemoryGuardian.interpreter` and enter the Python executable your code uses, for example `/usr/bin/python3` or the full path to your virtual environment's interpreter. An empty setting uses `python3` on macOS/Linux and `python` on Windows from VS Code's PATH.

The extension probes this interpreter so diagnostics can include measurements from the runtime you actually use.

### Step 3: see static findings

Open a `.py` file. Diagnostics appear while you edit and on save. Hover over a warning for the reason and suggested change. A warning is a pattern to investigate; it is not proof that your program leaks memory.

If no diagnostics appear, open **View → Output**, select **Python Memory Guardian**, and check for an interpreter or server startup error.

### Step 4: run a profile

Save a Python file that can run as a script. Click the pulse icon in the editor title bar or run **Python Memory Guardian: Profile Current File**. Choose **fast** to measure time, or **precise** to find which code keeps memory ([all modes](#profile-a-script)). The script runs with no arguments; use **Profile Current File with Arguments...** when it needs some.

The script runs in a VS Code terminal. After it finishes, the report opens and measured lines receive inline labels. The profile is written to `.pmg/profile.json` in the project folder. Add `.pmg/` to `.gitignore` if you do not want to commit profiles.

To visualize an existing profile JSON, open it in the editor and click the graph icon in that tab's title bar. The report opens beside the JSON.

## 2. Using the extension

Python Memory Guardian combines static warnings with runtime measurements. Use the warnings to choose what to inspect, then profile a representative workload to see where time and memory actually go. For how each measurement works and its limits, see the [technical document](technical-document.md).

### Interpreter and backend

Set `pythonMemoryGuardian.interpreter` to the interpreter your project uses, for example `/usr/bin/python3`, `C:\Python312\python.exe`, or the full path to `.venv/bin/python`. An empty setting uses `python3` (or `python` on Windows) from VS Code's PATH.

**Profile Current File** picks the interpreter for each file. It uses the setting of the file's workspace folder (the setting can differ per folder in a multi-root workspace). When that is empty, it uses the nearest virtual environment: a `.venv` or `venv` folder in the file's folder or a parent folder, up to the workspace folder. A repository with one environment per project, such as an integration catalogue with `integrations/<name>/.venv`, then profiles each project on its own environment without any setting. The interpreter probe and the Python language server use the workspace-level setting only, because there is one of each per window. The default Python backend runs its language server and profiler with that interpreter. The optional Rust backend uses a packaged native server for static analysis; profiling still uses Python. Select it with `pythonMemoryGuardian.backend: "rust"` only if the installed package contains the matching Rust binary.

The interpreter probe measures details such as object sizes and GIL state, and warnings quote them. If it fails, warnings use wording without those measurements. Check **View → Output → Python Memory Guardian** for probe and server errors.

### Static warnings

Open a Python file to receive warnings while editing and on save. The [rules reference](06-rules.md) lists every code, what triggers it, and how to silence one finding (`# memory-guardian: ignore` on its line). A warning describes a likely cost in a syntax pattern; profile to see whether it costs anything in your program.

To set the level of a rule for a whole repository, turn a rule off, or add rules for calls in your own code, add a [project policy](08-project-policy.md) file. The editor applies it to every Python file below it and applies a change when you save the file.

### Profile a script

To practice, profile one of the scripts in [`examples/profiling-workloads/`](../examples/profiling-workloads/), which compare memory-heavy and lighter ways to do the same job.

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

**Memory guard.** An external [memory guard](technical-document.md#4-memory-guard) supervises each run by default. It takes a budget from the available system or container memory, includes the profiler's own cost, and keeps incomplete evidence when it stops a run. A stopped run does not establish a leak or an optimization.

Use **fast** for timing comparisons and **precise** when investigating who retains memory. Memory growth alone does not establish a leak.

On Python 3.12+, set `pythonMemoryGuardian.profile.monitoring` to `lines` to also record which of your lines executed. It can add overhead. It prevents an executed line that the sampler missed from being treated as cold; it does not replace sampled timing. If Python lacks `sys.monitoring` or another tool owns its profiler ID, the report says line-event coverage is unavailable.

### The report

Reopen the loaded report with **Python Memory Guardian: Open Profile Report** or by clicking the status bar item (`PMG 7.01 s · RSS peak 400 MB (fast)`). For a profile JSON open in the editor, click the **graph icon** in its title bar; the extension validates it and opens the report beside it (unsaved edits are shown as they are). **Open Saved Profile Report** selects any schema-2 or schema-3 profile, including output from the standalone CLI. Older schema-2 profiles load without caller stacks and memory trends.

Source navigation from the report works only while the file still matches the profile.

#### Overview

Run duration, CPU and sample counts, Python GC collection counts and pauses, top sampled lines, and process RSS over time (plus retained Python bytes in precise mode; the chart is hidden in time-only mode). Unavailable GC evidence is labelled unavailable. A positive **Process RSS residual** is an uncertain process-level difference, not measured native allocations. RSS can stay high after memory is released and has no allocating-line provenance. Click a verified source line to open it. In precise mode, drag across the chart to narrow **Memory diagnosis** to that time window.

In precise mode, a **Kept by the allocator** card appears when the process still holds at least 50 MB more than at its start, beyond what Python still holds and the profiler's own memory, although Python freed at least 50 MB it had traced. That memory is kept by the memory allocator for reuse, not by your objects. The card says how to lower it: process the data in smaller batches first, and in a long-running Linux service also `MALLOC_ARENA_MAX=2`, jemalloc or recycling workers. `.pmg/summary.json` gives the same advice in `next_steps`.

Every workspace folder counts as your code when you profile, the file's own first. A framework opened as a second folder beside the integration that uses it is then measured line by line instead of being treated as a library.

**Phases** splits the run by what the main thread was doing: contiguous stretches in one function at a chosen depth of its call stack (picked automatically; **Shallower** and **Deeper** change it). Each phase shows its duration, peak traced memory, peak RSS and **new RSS**: process memory the phase needed beyond what earlier phases had already made resident. That is how to compare two variants run in one process: on `generators.py`, both eager phases needed over 300 MB of new RSS and every streaming phase needed none, although total RSS stayed high. A phase's **Memory diagnosis** button narrows the diagnosis to it, and **Focus stacks** limits the Stack Explorer and Top functions to stacks through that function.

#### Memory diagnosis

In precise mode the whole-run report groups findings under **Suspected growing retention**, **Retained at end — leak unconfirmed** and **Peak, then released**. Check the trend, possible holders and suggested next steps. A stable plateau after warm-up can keep a line out of the growing group. A time window tests growth within that interval, even when the whole run lacks an exit snapshot. Growth or cycles alone cannot prove a leak. After tracing loss or function-scoped tracing, the last observation can precede the end of the run.

Released lines are ranked by their largest snapshot. **Check the MB values before acting on a peak percentage.** The displayed percentage and the 10% threshold for advice to process data in chunks currently use profiler bookkeeping as the denominator. The [summary reference](technical-document.md#summary-contract) explains how to compare a line with the program's traced peak.

When at least 1 MB at the peak has no user frame in its traceback, a note suggests raising `pythonMemoryGuardian.profile.frames`. Both memory modes list objects found by a bounded search. That search can miss references even when it completes.

Profiles with cooperative diagnostics also show capability states and evidence cards with workload, source, confidence, saved trace and reproduction command. A confirmed concurrency conflict requires observed conflicting access; static candidates remain potential. Cooperative coverage only includes explicitly instrumented operations. See the [CLI](#4-profiler-command-line) for this opt-in mode.

#### Stack Explorer

Aggregated Python call stacks, including library frames. Boxes are colored by origin (your code, each installed package, the standard library, Python internals such as the import system) and described in plain words when you hover, for example `_find_and_load · Python import system — loading a module (import)`, with total time, share of the run, and whether the time was spent in the function itself or in what it calls.

- **Measure:** sampled time (all, Python, native, waiting, unclassified), or precise retained bytes at the peak and last observed snapshots. The last table is labelled *Memory held at exit* only when an exit snapshot exists. Total allocation-event volume is unavailable; legacy sampled-growth stacks are suppressed.
- **Direction:** top-down (callers above callees) or bottom-up, where each top box is a function in which time was spent or memory allocated, merged across its call lines, with its callers below.
- **Frames:** group consecutive library or internal frames into one box (default), show every frame, or show only your code with library time counted in your calling function.
- **Thread** and **Find** filter the chart. Click a frame to zoom; Ctrl/Cmd-click opens your source. Calls too narrow to read merge into one striped `+N smaller calls` box, a breadcrumb shows where you are, and **Hottest path** zooms to the most expensive chain.
- **Top functions** below the chart ranks functions by their time summed across all call paths (self, total, memory for your own functions, callers). Select one to see its callers and callees, or to focus the chart on its stacks. For your own functions, **Where** shows the function's first line and is a link: click it to open the function in the editor. It stays plain text for installed packages and the standard library, and for a file that changed since the profile was taken (profile again to open it).

Native timing is an estimate at the Python call site; C/C++ frames are not captured. Across threads, sampled time can exceed the run duration.

#### Compare

Answers "did my change help?":

1. Run **Python Memory Guardian: Save Profile as Baseline** (or the tab's **Save this run as a baseline** button). A copy of the loaded profile goes to `.pmg/baselines/<name>.json`, with the git commit and whether the tree had uncommitted changes.
2. Change your code, then profile again with the same workload and mode.
3. In **Compare**, pick the baseline (or any other profile file).

It shows the whole run, each function, memory stacks by allocating function, and lines, as baseline → this run. Functions match by file and name, so moved lines still match. Only changes beyond run-to-run variation are marked better or worse; changes caused by another part of the run (the memory peak moving elsewhere, or memory no longer reused) are marked *context*. The tab warns when the runs differ in Python version, memory mode, traceback depth, sampling interval, platform, script arguments, or traced function. The thresholds are in the [technical document](technical-document.md#comparison-of-two-runs).

### Inline labels

Labels appear at the end of measured lines while the file still matches the profile:

| Label | Meaning |
|---|---|
| `⏱ 0.61 s 8.8% (native 96%)` | time on this line, its share of the run, and the Python / native / system split |
| `~` after the time | the run used precise mode, where tracing slows allocation-heavy code; read timings from a fast run |
| `▲ held 45 MB` | memory from this line still alive at the peak snapshot |
| `⚠ suspected growing retention: 45 MB held by Service.history` | recent continued growth and a possible owner; this does not confirm an unintended leak |
| `Σ Service.handle(): 3.7 s …` | totals for the whole function, shown on its `def` line |

**Suspected leaks** also appear in the Problems panel as warnings:

```
Service.handle() › `self.history.append` — ⚠️ Suspected memory leak: … 45.0 MB is still
referenced by `Service.history` (list, 30 items) when profiling ended.
```

Run **Toggle Profile Overlay** to hide or show labels, and **Clear Profile** to clear the active report and overlays.

### How a profile changes warnings

- A **hot** line (at least 5% of sampled runtime, at least 50 MB retained at the peak snapshot, or suspected growing retention; see `hotShare` and `hotMB`) is raised one severity level. A measured hotspot does not change a static prediction into a confirmed issue. Process RSS, native residuals and legacy sampled allocation growth do not determine source memory heat.
- A **cold** line is lowered to a hint, but only if it sits outside every function that was sampled. A line can run between samples, so "no samples" alone is never treated as cheap.
- A warning that is reported once for several places, such as `ram-fragmentation.no-slots` for a class created in several loops, moves to the hottest of them.
- A finding whose level a [project policy](08-project-policy.md#levels) set keeps that level. The measured evidence is still added to its message.
- If you **edit a file** after profiling it, its profile is ignored for that file (the status bar shows *PMG profile stale — re-run*), because line numbers would be wrong. Undoing the edit restores it. Re-run the profile after changing code.

### Run summary

The extension writes **`.pmg/summary.json`** when it loads a valid `.pmg/profile.json`. Opening a profile at another path does not generate a summary for it. It contains run details, process observations, retained snapshot evidence, GC metrics, cooperative diagnostics when enabled, source freshness, comparisons and next steps. Findings carry category, severity, confidence, workload, source and reproduction metadata. Each section states its method and limits. Unsupported observations remain null and capability states explain why. Last observed bytes are separate from exit bytes; exit comparisons are omitted without an exit snapshot. The summary follows `pmg-summary/1`, described by the [summary schema](pmg-summary.schema.json) and [profile contract](technical-document.md#summary-contract). Editor changes can refresh the summary. Deleting the most recently loaded run profile also removes its summary if possible. The extension skips cleanup when `.pmg` is a symbolic link. The standalone profiler writes the profile and diagnostic trace; the extension writes the summary.

### Commands and settings

| Command | What it does |
|---|---|
| **Profile Current File** | Runs the profiler on the current file (also the pulse icon in the editor title bar) |
| **Profile Current File with Arguments...** | The same, after it asks for the script's arguments |
| **Open Profile Report** | Opens the report of the loaded profile (also the status bar item) |
| **Open Saved Profile Report** | Opens a profile JSON file that you select |
| **Visualize This Report** | Opens the report of the profile JSON open in the editor (also the graph icon in its title bar) |
| **Save Profile as Baseline** | Keeps a copy of the loaded profile for the Compare tab |
| **Toggle Profile Overlay** | Shows or hides the inline labels |
| **Clear Profile** | Removes the loaded profile from the editor and the report |
| **Restart Server** | Starts the language server again |

All commands start with **Python Memory Guardian:** in the Command Palette.

| Setting | Default | What it does |
|---|---|---|
| `pythonMemoryGuardian.interpreter` | `""` | Interpreter to probe and profile with (and to run the Python backend). Empty = `python3`/`python` on PATH |
| `pythonMemoryGuardian.backend` | `python` | `python` or `rust`. Same rules and messages; Rust needs no Python on the machine running the server |
| `pythonMemoryGuardian.profile.memoryMode` | `fast` | Memory mode offered first when profiling |
| `pythonMemoryGuardian.profile.hotShare` | `0.05` | Runtime share that makes a line hot |
| `pythonMemoryGuardian.profile.hotMB` | `50` | Memory (MB) that makes a line hot |
| `pythonMemoryGuardian.profile.frames` | `4` | Precise mode: traceback depth. Higher ties more library-internal memory back to your lines, but is slower (on `import pandas`: 2 frames 1.3 s, 8 frames 2.9 s, 32 frames 7.5 s; on `generators.py --mode both --records 60000`: 2 frames 21 s, 4 frames 33 s, 8 frames 82 s). At 2 frames, 58 MB of that run's 84 MB traced peak reached no line of your code; at 4, 0.1 MB |
| `pythonMemoryGuardian.profile.monitoring` | `off` | Optional Python 3.12+ line-event coverage (`lines`); may add overhead, with sampling retained for timing |
| `pythonMemoryGuardian.profile.memoryGuard` | `auto` | `auto` or `off`: the external [memory guard](technical-document.md#4-memory-guard) |
| `pythonMemoryGuardian.profile.memoryLimitMiB` | `0` | A smaller memory budget in MiB. Zero uses 25% of initially available memory |
| `pythonMemoryGuardian.profile.memoryReserveMiB` | `512` | Available memory at which a run stops, in MiB, bounded to half the initial availability |
| `pythonMemoryGuardian.profile.diagnostics` | `false` | Records [cooperative diagnostics](technical-document.md#6-cooperative-diagnostics) and saves a JSONL trace |
| `pythonMemoryGuardian.profile.allocationBackend` | `sampled` | `sampled` or `memray`: optional [allocator capture](technical-document.md#5-allocator-capture) |
| `pythonMemoryGuardian.profile.allocationDetail` | `full` | With Memray: `full`, or `system` to leave out individual Python allocator requests |
| `pythonMemoryGuardian.container.execPrefix` | `[]` | Container mode only, see [Docker or Compose](#docker-or-compose-with-vs-code-on-the-host) |
| `pythonMemoryGuardian.container.interpreter` | `python3` | Container mode only: Python inside the container |
| `pythonMemoryGuardian.container.pathMappings` | `[]` | Container mode only: host ↔ container folders |
| `pythonMemoryGuardian.trace.server` | `off` | Log LSP traffic to the output channel (`messages` / `verbose`) |

## 3. Containers and remote machines

Choose the setup that matches where VS Code runs the extension and where Python runs your project.

| Your setup | Where the extension runs | What to do |
|---|---|---|
| **Dev Containers** ("Reopen in Container") or **GitHub Codespaces** | inside the container (automatic) | [Dev Containers and Codespaces](#dev-containers-and-codespaces): no special settings |
| **WSL** or **Remote-SSH** | on the remote machine (automatic) | [WSL and Remote-SSH](#wsl-and-remote-ssh): same as local |
| **Docker / Compose**, with VS Code editing on the host and the app running in a container | on the host | [Docker or Compose with VS Code on the host](#docker-or-compose-with-vs-code-on-the-host): set *container mode* |

The extension declares `"extensionKind": ["workspace"]`, so in remote setups VS Code installs and runs it **next to your code and interpreter**, not on your laptop. Host-side Docker/Compose is the one case that needs explicit container mode. To install an unpublished `.vsix` in a container or remote machine, see [Install into containers and remote machines](technical-document.md#install-into-containers-and-remote-machines).

### Dev Containers and Codespaces

There's a working example in [`examples/containerized-app/`](../examples/containerized-app/).

1. Install the **Dev Containers** extension (`ms-vscode-remote.remote-containers`).
2. Add the extension to your project's `.devcontainer/devcontainer.json`, and point it at the container's Python (3.9+):
   ```jsonc
   {
     "dockerComposeFile": "../compose.yaml",   // or "image": "python:3.12-slim"
     "service": "app",
     "workspaceFolder": "/app",
     "customizations": {
       "vscode": {
         "extensions": ["<publisher>.python-memory-guardian"],
         "settings": { "pythonMemoryGuardian.interpreter": "/usr/local/bin/python" }
       }
     }
   }
   ```
   The `"extensions"` list accepts only Marketplace IDs. The example's extension ID is still a placeholder; replace it after publishing. For an unpublished `.vsix`, install it in the **container window** instead.
3. Run **Dev Containers: Reopen in Container**.
4. Everything now works as on a local machine. Static analysis, version detection and the profiler all use the container's Python, and paths need no translation. No `container.execPrefix` or path mapping is needed.

**Container notes:**
- The profiler reads memory from `/proc/self/statm` and per-thread CPU clocks, both of which work in standard Linux containers without extra privileges or `--cap-add`.
- **Rust backend in a container:** the bundled binary must match the *container's* OS and CPU, not your laptop's. For example, Docker on an Apple Silicon Mac runs `linux-arm64` containers, and Alpine images need the `alpine-*` build. If in doubt, keep the default Python backend, which only needs Python in the container. Building binaries for each platform is covered in [Rust packages for other platforms](technical-document.md#rust-packages-for-other-platforms).

### Docker or Compose with VS Code on the host

Use this when you edit files on your machine and the code runs in a container, typically one started by `docker compose up` with your project bind-mounted. In this mode:

- **Static analysis** runs on the host; it only needs the source files. The host needs Python 3.9+ for the default Python backend, or set `pythonMemoryGuardian.backend` to `rust` if its host-platform binary is packaged.
- **Version detection and the profiler** run **inside the container**, through a command prefix you configure.
- **Profile paths** come back as container paths (`/app/...`) and are translated to your host paths.

Step by step, using `examples/containerized-app/`:

1. Make sure the project is bind-mounted into the container, for example in `compose.yaml`:
   ```yaml
   services:
     app:
       build: .
       volumes:
         - .:/app          # host folder  <->  /app inside the container
       command: sleep infinity
   ```
2. Start the container: `docker compose up -d`
3. Create `.vscode/settings.json` in the project (the example ships `settings.example.json`):
   ```jsonc
   {
     "pythonMemoryGuardian.container.execPrefix": ["docker", "compose", "exec", "-T", "app"],
     "pythonMemoryGuardian.container.interpreter": "python",
     "pythonMemoryGuardian.container.pathMappings": [
       { "local": "${workspaceFolder}", "container": "/app" }
     ],
     "pythonMemoryGuardian.backend": "rust"   // only if the HOST has no Python 3.9+
   }
   ```
   - `execPrefix` is the command that runs a program in your container. Use `["docker", "exec", "-i", "my-container"]` for plain Docker. Add `"-f", "path/to/compose.yaml"` after `"compose"` if the compose file isn't at the project root. Keep `-T` with compose: no TTY is needed.
   - `pathMappings` must match the bind mount: `local` is the host folder, `container` is where it appears inside. With several mounts, list each one; the longest match wins. In a multi-root workspace each workspace folder that a mapping covers counts as your code in the container too; a folder that no mapping covers is left out of the run.
4. Reload the window (**Developer: Reload Window**). The Output channel should show:
   ```
   Probing container interpreter: docker compose exec -T app python /app/.pmg/probe.py
   Interpreter profile: {"py_version": "3.12.x", ...}
   ```
5. Open `src/service.py` and run **Profile Current File**. The terminal shows the command running inside the container, and results appear on your host files as usual.

**How it works:** the extension copies its helpers (`probe.py`, `pmg_profile.py`, `pmg_diagnostics.py` and the `pmg_profiler` folder, standard library only) into `<project>/.pmg/`. The container already sees that folder through the bind mount, so nothing needs installing in your image. The profiler writes `.pmg/profile.json` there, and the extension maps paths back.

### Profile a service that runs in a container

For a service that runs in a container and does its work per request, such as `POST /api/runPipelineStep`, use the profiler's [service mode](#service-mode-one-profile-per-call): one profile per call of a function you name, written while the service keeps running. Add it with a compose override file, so the image, its command and your code stay as they are:

```yaml
# docker-compose.profile.yml: docker compose -f docker-compose.yml -f docker-compose.profile.yml up
services:
  app:
    volumes:
      - /path/to/python-memory-guardian/src/python:/pmg:ro      # the profiler, read-only
    environment:
      - PYTHONPATH=/pmg/pmg_service
      - PMG_PROFILE=1
      - PMG_PROFILE_OUT=/home/site/wwwroot/.pmg/profiles         # inside a bind mount, so the host sees them
      - PMG_PROFILE_ENTRY=integration_framework.executors.shared.core:run_pipeline_steps
      - PMG_PROFILE_SERVICE=starter
      - PMG_PROFILE_ROOTS=/home/site/wwwroot:/integration-framework/framework
```

1. Start the stack with both files. The container's log shows `[pmg] service profiling is on` and, once the module is imported, `[pmg] profiling calls of ...`.
2. Send requests as usual. Each call writes a profile and logs its path.
3. On the host, open one with **Python Memory Guardian: Open Saved Profile Report**. Set `pathMappings` for both mounted folders (here `/home/site/wwwroot` and `/integration-framework/framework`) so that the lines map to your files.

If `PYTHONPATH` is already set in the image, keep its value after the hook's folder (`/pmg/pmg_service:<existing value>`).

Check the log: it needs a line `[pmg] service profiling is on in process <id>` from the process that runs your code. If no profile appears and no such line comes from that process, the process manager started its workers with a `PYTHONPATH` of its own (some function hosts do). Then mount the hook into the interpreter's `site-packages`, which every Python process reads, and tell it where the profiler is:

```yaml
    volumes:
      - /path/to/python-memory-guardian/src/python:/pmg:ro
      - /path/to/python-memory-guardian/src/python/pmg_service/sitecustomize.py:/usr/local/lib/python3.12/site-packages/sitecustomize.py:ro
    environment:
      - PMG_PROFILE_HELPERS=/pmg
      # and the PMG_PROFILE variables above; PYTHONPATH is no longer needed
```

Find the right folder with `docker compose exec app python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"`. The mount hides a `sitecustomize.py` that the image already has there.

These steps were tested with stand-ins for uvicorn, a reloader and a function host that replaces `PYTHONPATH` (see [tested environments](#service-mode-one-profile-per-call)), not with a real Docker container.

### WSL and Remote-SSH

Open the folder through **WSL: Connect to WSL** or **Remote-SSH: Connect to Host**. The extension runs on that machine; install it in that remote window. Set `pythonMemoryGuardian.interpreter` to a path on the remote machine if needed. Container mode and path mappings are unnecessary.

### What was tested with containers

Real Docker, Dev Containers and Codespaces were not available when these steps were written. Container mode was verified with a simulated container (commands through an exec prefix, the project reached through a different path), and the example's `devcontainer.json`, `compose.yaml` and settings files were validated for syntax, not launched. Report anything that differs from these instructions.

## 4. Profiler command line

This section is about the profiler. The command that checks files against the static rules, `pmg_check.py`, is in the [project policy guide](08-project-policy.md#check-from-the-command-line).

With the [Python package](technical-document.md#the-python-package) installed, `pmg profile` is `python src/python/pmg_profile.py`: put the same options and the same script or `-m module` after it. It starts that file on the interpreter of the environment where `pmg` is installed, so every statement in this section holds for it, and the `run.command` of the profile names the file, not `pmg`.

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

Use the Python that runs your program. The default [memory guard](technical-document.md#4-memory-guard) launches a separate instrumented child process. With `--memory-guard off`, the profiler runs the target in its own process.

### Profiler options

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
| `--diagnostics` | off | Enable the cooperative [diagnostic API](technical-document.md#6-cooperative-diagnostics), with saved `<out>.events.jsonl`. Workload checkpoints, cleanup, copy/structure and access annotations supply explicit evidence. Unannotated operations have no access coverage. |
| `--allocation-backend memray` | sampled | Optional [allocator event capture](technical-document.md#5-allocator-capture). Requires Memray in the target interpreter; writes a binary artifact beside the profile. Allocator blocks, native memory and RSS remain separate quantities. |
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

### Script arguments

All arguments after the script go to your script without change. Your script sees them in `sys.argv`, and `sys.argv[0]` is the full path of the script. If the first argument after the options is `--`, the profiler removes it. Use `--` when your script name starts with `-`.

```bash
python src/python/pmg_profile.py --memory precise app.py --records 20000 --mode both
python src/python/pmg_profile.py --memory fast -- -script.py --verbose
```

#### Run a module: `-m`

`-m MODULE` runs a module as `python -m MODULE` does: a package runs its `__main__` module, the module gets `__name__ == "__main__"` with its package set, so relative imports work, and the current folder is first on `sys.path`. Every argument after the module name goes to the module, also one that starts with `-`. Put the profiler's own options before `-m`.

```bash
python src/python/pmg_profile.py --memory fast -m integration_framework.executors.container_job --step ingest
python src/python/pmg_profile.py -m mypackage --verbose
```

With `-m`, the default `--root` is the current folder, not the folder of the module file. The profile's `script` is the file that ran (for a package, its `__main__.py`). The parent packages are imported before profiling starts, as `python -m` does, so their import time is not in the profile. The profiler does not start console commands such as `gunicorn` or `celery`; run their module with `-m` where they have one.

The profile records script arguments in `run.argv` and the complete profiler invocation and initial directory in `run.command` and `run.cwd`. The Compare tab uses arguments to warn about different workloads. Reproduction must use the recorded target interpreter and environment.

### Service mode: one profile per call

A service, such as a web API that runs a pipeline for each request, does not stop after one run. Service mode profiles each call of one function inside the running process, from the moment it is called until it returns or raises, and writes a profile for each call. The service keeps running. It needs no change to the service's command or code: environment variables switch it on, and a startup hook loads it into every Python process that starts with them.

| Variable | Required | Value |
|---|---|---|
| `PYTHONPATH` | yes | the folder `src/python/pmg_service` (it holds the startup hook, `sitecustomize.py`); add it in front of any existing value. With the Python package installed, `pmg service-path` prints this folder |
| `PMG_PROFILE` | yes | `1`. Without it the hook does nothing, so one stray variable cannot switch profiling on |
| `PMG_PROFILE_OUT` | yes | the folder for the profiles. Each call writes `<folder>/<service>/<process id>-<call number>.json` |
| `PMG_PROFILE_ENTRY` | yes | the function whose calls become profiles, as `module:function`, for example `integration_framework.executors.shared.core:run_pipeline_steps`. `module:Class.method` works too, and an `async def` function |
| `PMG_PROFILE_SERVICE` | no | a name for the service, also the sub-folder; default: the name of the current folder |
| `PMG_PROFILE_MEMORY` | no | `fast` (default), `precise` or `off` |
| `PMG_PROFILE_ROOTS` | no | the folders whose files count as your code, separated by `:` (`;` on Windows); default: the current folder |
| `PMG_PROFILE_HELPERS` | no | the folder that holds `pmg_profiler` (`src/python`). Needed only when `sitecustomize.py` is copied away from it, into `site-packages` (see below) |

The hook prints one line when profiling is on, with the process ID (`[pmg] service profiling is on in process 4321 ...`), one when it finds the function, and one for each profile written. A wrong value prints the reason and the service starts without profiling; the hook never stops a service. If the image already has a `sitecustomize` module, the hook runs it too.

**When a process manager replaces `PYTHONPATH`.** Some servers and function hosts start their Python workers with a `PYTHONPATH` of their own, which drops the hook's folder: no profile appears, and the log has no start-up line from the worker's process ID (a Python-based manager can still print one for itself). Then put the hook where every Python process finds it whatever `PYTHONPATH` says, the interpreter's `site-packages`, and set `PMG_PROFILE_HELPERS` to the folder that holds `pmg_profiler`. In a container, mount the file there (see the [container recipe](#profile-a-service-that-runs-in-a-container)). A `sitecustomize.py` that the image already has in that folder is then hidden by the mount.

**Tested environments.** `tests/profiler/service_test.py` and `tests/profiler/service_environments_test.py` run service mode in stand-ins built from the standard library: a threaded HTTP server; an asyncio server shaped like uvicorn running FastAPI (a sync function called inside `async def`, an `async` entry, and work in a thread pool as `BackgroundTasks` does); a reloader parent with the server as a child process; a host that starts its worker with a replaced or an extended `PYTHONPATH`, and the `site-packages` remedy; and the editor's parser and container path mapping on a profile written under another folder. Real uvicorn, FastAPI, Azure Functions and Docker were not run, and none of it ran on Windows or Linux.

What a profile of one call contains:

- The calling thread, and threads that start during the call (for example a pipeline's worker pool). Threads that were already waiting, such as the server's own, are not sampled. A server that starts a thread per request puts a concurrent request's thread in the profile too.
- One call at a time. A call that starts while another is being profiled runs unprofiled, and the profile being recorded counts it in `run.service.skipped_concurrent_calls`.
- `run.service` also gives the entry, the call number, the process ID, the thread, the start time and the outcome (`returned`, or `raised` and the exception type).
- No memory guard: a budget stop would end the service. Use fast mode for a service under load, and precise mode for one call at a time.
- The line where your code calls the function can get a sample of the profiler's own start and stop.

Open a profile with **Python Memory Guardian: Open Saved Profile Report** in the editor, or name it to `pmg report`. In container mode the editor maps the container paths in it to your files; `pmg report` does not.

### When the profile is written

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

The [technical document](technical-document.md#8-profile-and-summary-format) defines the profile format.

### See the result without the editor: `pmg report`

With the [Python package](technical-document.md#the-python-package) installed, `pmg profile` ends with a summary of the run on standard error, after the line above. Your program's own output is not changed. This is a run of a small script in fast mode:

```
Python Memory Guardian: app.py
  1.35 s (CPU 754 ms), 26 samples, Python 3.13.0, memory mode fast
  Process memory (RSS): 25.6 MB at the start, 219.3 MB at the peak, 174.2 MB at the end

  Time by function of your code (with the library calls that its lines make)
    main      app.py:23  548 ms  42%
    parse     app.py:7   497 ms  38%
    remember  app.py:12  184 ms  14%
    slow_sum  app.py:16   76 ms   6%

  Time by line
    app.py:28  548 ms  42%  time.sleep(0.05)
    app.py:9   264 ms  20%  return json.loads(json.dumps(rows))
    app.py:8   232 ms  18%  rows = [{"id": i, "name": "row %d" % i, "tags": ["a", "b"]} for i in ...
    app.py:13  184 ms  14%  CACHE.append([r["name"] * 4 for r in rows])
    app.py:19   76 ms   6%  total += len(r["name"]) ** 2

  Largest objects reachable from the module globals of your code
    global CACHE[0]  9.7 MB (estimated)  list, 120000 items
    global CACHE[1]  9.7 MB (estimated)  list, 120000 items
    global CACHE[2]  9.7 MB (estimated)  list, 120000 items

  Notes
    Memory per line was not measured: add --memory precise (slower) to see which lines hold memory.

  The full report (memory over time, call stacks, memory diagnosis, comparison): pmg report --open
```

With `--memory precise` the summary also has the memory that each line held:

```
  Memory by line: held at the snapshot where your code held the most, and at the end of the run
                  peak      end
    app.py:9   92.8 MB        0  return json.loads(json.dumps(rows))
    app.py:13  51.4 MB  61.7 MB  CACHE.append([r["name"] * 4 for r in rows])
    app.py:8   41.6 MB    14 KB  rows = [{"id": i, "name": "row %d" % i, "tags": ["a", "b"]} for ...
```

`pmg report` reads a profile again, at any later time:

```
pmg report [PROFILE] [--top N]
pmg report --html [-o FILE] [--compare BASELINE] [PROFILE]
pmg report --open [-o FILE] [--compare BASELINE] [PROFILE]
```

| Argument | Function |
|---|---|
| `PROFILE` | The profile to read. The default is `.pmg/profile.json` |
| none of `--html` and `--open` | Print the summary on standard output |
| `--top N` | Rows in each table of the summary. The default is 5 |
| `--html` | Write the full report as one HTML file: `report.html` beside the profile, or the file of `-o`. Its path goes to standard error |
| `--open` | Write that file and open it in the default browser |
| `--compare BASELINE` | With `--html` or `--open`: put the profile of an earlier run into the page. Its Compare tab then shows what changed |

The HTML file is the [report of the extension](#2-using-the-extension): the same Overview, Memory diagnosis, Stack Explorer and Compare tabs, computed by the same code from the same profile. The differences:

- The file holds the profile and loads nothing from a network. You can keep it, attach it to a CI job or send it to another person. It shows what the profile holds, which includes the paths of your files and the names of your functions.
- A click on a location of your code shows its `path:line` at the foot of the page, and copies it where the browser allows that. A browser cannot open your editor.
- A location is a link only when the file was still the profiled text at the time the page was written. A page made on another machine, or from a [container](#run-the-profiler-in-a-container-by-hand) profile on the host, has locations as text only, and the summary has no source text.
- The Compare tab has no saved baselines. Use `--compare`, or **Other profile file…** in the page.
- The page uses the light or the dark colours of the browser.

The summary shows a number only when the profile holds it: a run that the memory guard stopped has no time tables, and a run in fast mode has no memory by line. Time by function is the sum of the function's own lines. A line's time includes the library calls that the line makes, so these numbers differ from **Self time** in the Stack Explorer, which counts library functions separately.

Set `PMG_SUMMARY=0` to end `pmg profile` without the summary. `python src/python/pmg_profile.py`, the form that the editor runs, never prints it.

`pmg report` exits with status 2 when the file is missing, is not JSON, or is not a profile of format version 2 or 3.

### Command-line examples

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

To show the result without the editor, use [`pmg report`](#see-the-result-without-the-editor-pmg-report). To show it in VS Code, open the profile file and click the graph icon in the editor title bar. You can also run **Python Memory Guardian: Open Saved Profile Report**.

### Run the profiler in a container by hand

In container mode, the extension copies `pmg_profile.py`, `pmg_diagnostics.py` and the `pmg_profiler` folder to `.pmg/` in your project and runs `.pmg/pmg_profile.py` with `pythonMemoryGuardian.container.execPrefix`. To do the same by hand:

```bash
docker compose exec -T app python /app/.pmg/pmg_profile.py --out /app/.pmg/profile.json /app/src/service.py
```

The paths in this profile are container paths. The extension changes them to host paths when it loads the profile. See [Containers and remote machines](#3-containers-and-remote-machines).

## 5. Troubleshooting

### Extension problems

| Symptom | Fix |
|---|---|
| No warnings at all | Check **View → Output → Python Memory Guardian** for startup errors. Make sure the file's language mode (bottom-right of the window) is *Python* |
| `Interpreter probe failed` in the output | `pythonMemoryGuardian.interpreter` doesn't point at a working Python; warnings fall back to version-neutral wording |
| Error says `….pmg is a symbolic link or a file, not a folder` | the extension writes profiles, summaries and baselines only into a real `.pmg` folder in your project, so it never writes through a link to another place. In container mode this also applies to the helpers. Remove the link (or file) named `.pmg`; the next profile creates the folder again |
| Report note says time was not sampled (free-threaded Python) | on a free-threaded build, such as 3.13t, the profiler cannot read other threads' state safely, so it records memory but no time per line, stacks or phases. Profile with a standard (GIL) build to see time |
| `Rust server binary not found` | the installed package has no Rust binary for this platform; switch `pythonMemoryGuardian.backend` back to `python` |
| Profile command does nothing | Save the file and make sure it runs as a script |
| Status bar says *profile stale* | you edited the file after profiling it; profile again |
| No inline labels after a run | the profile is stale, or the file is outside every workspace folder: only files under the workspace folders count as your code (library and standard-library frames are excluded). Add the folder of other code you want measured, such as a framework in another repository, to the workspace. For containers, check the path mappings |
| Precise mode is slow | expected for allocation-heavy code. Use fast mode for timing, a smaller input, or precise mode for one function |

### Container problems

| Symptom | Cause and fix |
|---|---|
| Output says `Container probe not possible (No pythonMemoryGuardian.container.pathMappings entry covers …)` | `pathMappings` doesn't cover the project folder and the staged `.pmg/` files; check `local` against your bind mount |
| `docker: command not found` in the profile terminal | `docker` isn't on the PATH VS Code sees; use the absolute path in `execPrefix` |
| `service "app" is not running` | start it first: `docker compose up -d` |
| Profile runs but no labels appear | the container path in `pathMappings` doesn't match where the container sees the files. Run `docker compose exec app ls /app` to check |
| Language server fails to start in container mode | the server runs on the **host**: install Python 3.9+ there, or set `"pythonMemoryGuardian.backend": "rust"` |
| Rust backend fails inside a Dev Container | binary built for the wrong OS/CPU (see the [container notes](#dev-containers-and-codespaces)); use a VSIX built for the container platform, or switch to the Python backend |
| A profile is lost when the container stops | `docker stop` sends SIGTERM, and the profiler writes the profile then, but Docker kills the container after 10 seconds. Give it longer with `docker stop -t 60`, especially in precise mode. A program that installs its own SIGTERM handler decides itself; stop it with `docker kill -s INT <container>` instead |
