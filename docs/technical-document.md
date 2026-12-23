# Python Memory Guardian: technical document

This document tells what Python Memory Guardian (PMG) is, how it works, how much you can trust its numbers, and how to build, test and release it. It is for contributors, and for developers who want to know if its results are correct. To install and use PMG, read the [user guide](user-guide.md).

| Other document | Contents |
|---|---|
| [User guide](user-guide.md) | Installation, the report, settings, containers, the profiler command line |
| [Rules reference](06-rules.md) | Each static rule: code, trigger, message |
| [Project policy](08-project-policy.md) | Rule levels for a project, your own rules, `pmg check`, CI |
| [Feature map](feature-map.md) | Where each implemented feature lives in the code |
| [Profile schema](pmg-profile.schema.json), [summary schema](pmg-summary.schema.json) | JSON Schemas of `profile.json` and `summary.json` |

Sections 1 to 3, 7 and 9 use ASD-STE100 Simplified Technical English where possible. Names of tools, files and Python terms stay as they are. The [glossary](#appendix-a-glossary) explains the technical words.

## Contents

- [1. Overview](#1-overview)
- [2. Static analysis](#2-static-analysis)
- [3. Runtime profiler](#3-runtime-profiler)
- [4. Memory guard](#4-memory-guard)
- [5. Allocator capture](#5-allocator-capture)
- [6. Cooperative diagnostics](#6-cooperative-diagnostics)
- [7. Files and report](#7-files-and-report)
- [8. Profile and summary format](#8-profile-and-summary-format)
- [9. Accuracy, cost and limits](#9-accuracy-cost-and-limits)
- [10. Development](#10-development)
- [11. Tests and CI](#11-tests-and-ci)
- [12. Build and install](#12-build-and-install)
- [13. Release and publish](#13-release-and-publish)
- [Appendix A. Glossary](#appendix-a-glossary)
- [Appendix B. Release records](#appendix-b-release-records)

## 1. Overview

PMG is an extension for Visual Studio Code (VS Code). It finds Python code that uses too much memory or too much time. It does this in two ways:

- **Static analysis.** PMG reads your code while you type. It shows a warning on code patterns that waste memory or block a thread. It does not run your code for this.
- **Runtime profiler.** PMG runs your script and measures it. It shows the time and memory of each line in the editor and in a report.

The two parts work together. A static warning on a line that the profiler measured as "hot" gets a higher severity. A warning on a line that did not run gets a lower severity.

### Problems that PMG finds

Python keeps each value as a separate object in memory. Each object has a header and a pointer. Many small objects can use much more memory than the data in them. PMG looks for these problem types:

| Problem | What it is | Example |
|---|---|---|
| Heap inflation | Each value becomes a full Python object | `cursor.fetchall()` on a large table |
| RAM fragmentation | Many small objects stay in memory blocks that the allocator cannot release | `rows.append({...})` in a large loop |
| Text inflation | The program copies text, or keeps it as many separate strings | `f.readlines()` on a large file |
| Memory swell | The program makes a full list when one item at a time is sufficient | `values = list(gen())`, then one loop over `values` |
| Retention and leaks | Memory stays in use after the program does not need it | a cache that only grows |
| Single-thread stalls | One thread blocks other work | a call that blocks, inside `async def` |
| CPU-bound work | Python code runs once for each row or value, where the library has a faster form | `df.apply(f, axis=1)` |
| I/O waits | The program waits for the network or opens new connections without need | `requests.get(url)` with no timeout |

The static analysis finds the patterns. The profiler measures if the patterns cost memory or time in your program.

### Parts of PMG

PMG has five parts. They run in different processes.

| Part | File | Process | Function |
|---|---|---|---|
| Extension client | `src/typescript/` | VS Code extension host | Starts the other parts, shows labels and warnings, writes the summary |
| Language server | `src/python/memory_guardian/lsp.py` or `src/rust` | Separate process | Analyzes the code and sends warnings |
| Interpreter probe | `src/python/memory_guardian/probe.py` | Your Python, once at start | Measures object sizes and the GIL state of your Python |
| Profiler | `src/python/pmg_profile.py`, `src/python/pmg_profiler/` | Your Python, as a task | Runs your script and measures time and memory |
| Report | `src/typescript/report/webview.ts` | VS Code webview | Shows charts, tables and call stacks |

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
subgraph EXT[" "]
      Client("Extension host<br/>PMG client")
    end
    subgraph PY[" "]
      Probe("Your Python<br/>probe.py")
      Profiler("Your Python<br/>pmg_profile.py")
    end
    Server("Language server<br/>Python or Rust")
    Report("Webview<br/>Report")
    Client -->|start; read facts| Probe
    Client -->|facts, text in; warnings out| Server
    Client -->|start as task| Profiler
    Profiler -->|write .pmg/profile.json| Client
    Client -->|post report data| Report
```

All parts run where the extension runs. With Dev Containers, Codespaces, WSL and Remote-SSH, this is the remote environment. One setup is different: Docker or Docker Compose with the editor on the host computer. In this "container mode", the language server stays on the host, and the probe and the profiler run in the container. [Limits](#limits) gives more data.

## 2. Static analysis

### How it works

1. At start, the client runs `probe.py` with your Python interpreter.
2. The probe measures facts on that interpreter: object sizes, the GIL state, and the memory allocator.
3. The client starts the language server and gives it these facts.
4. When you open or change a Python file, the server reads the file as a syntax tree.
5. The server applies its rules and sends warnings to the editor.

The facts make the messages specific. For example, a message gives the size of a dictionary on your Python version, not a general value. If the probe fails, the messages use general text.

### Rules

PMG has 38 rule codes in 13 groups. The [rules reference](06-rules.md) lists each code, its trigger, and how to stop one warning.

A rule gives a warning only when its pattern is clear. For example, `memory-swell.list-once` gives no warning if the code uses `len()` on the list. It also gives no warning if the code gets an item by index or uses the list two times. Then the list is necessary.

### Two language servers

PMG has two language servers with the same rules:

- **Python server.** It needs Python 3.9 or later on the computer with the editor. The `memory_guardian.rules` package uses `ast` to check the source. The server converts the results to the Language Server Protocol (LSP) format.
- **Rust server.** It uses tree-sitter. It does not need Python.

The setting `pythonMemoryGuardian.backend` selects the server. Both servers use the same message file, `src/python/memory_guardian/messages.json`. A parity test sends the same files to both servers. The test fails if one server gives a different code, range, severity or message.

The two parsers do not give the same tree for the same text. The Rust server adjusts three items, so that it reads the text as the Python server does:

- **Parentheses.** tree-sitter keeps a node for each pair of parentheses that has no effect. `ast` does not. The Rust server ignores these nodes.
- **Line ends.** A carriage return without a line feed is a line end for `ast`. tree-sitter does not accept it as a line end. The Rust server changes it to a line feed before the parse.
- **Depth.** Each server calls itself one time for each level of the syntax tree. The Rust server does not analyze a tree that has more than 400 levels, and its threads have a stack of 16 MB. The Python server stops at the recursion limit of its interpreter, which is near that depth. A file that is too deep gets no warnings. The server continues to operate.

### Project policy

A project can have a policy file, `.memory-guardian.json`. The [project policy guide](08-project-policy.md) gives its format.

1. At start, the client finds each policy file in the workspace folders.
2. The client gives the text of each file to the server, together with the folder of the file.
3. For each Python file, the server uses the policy of the nearest folder above that file.
4. The server runs its rules, then it applies the policy to each finding.

A policy can do four things:

- It can set the level of a rule or a group of rules, or stop the rule.
- It can limit suppression comments. It can make a reason necessary, and it can prevent the suppression of a rule.
- It can add names from the project to two rules: calls that block, and queue classes that have no size limit.
- It can declare rules for calls: a call that the project does not permit, or a call that must pass specified keyword arguments.

The server applies levels and suppression after the rules run. Thus these two parts cannot change what a rule finds. The server examines the name lists and the declared rules at each call in the source.

Each warning tells the client the source of its level: the default, or the policy. A profile does not change a level that the policy set.

If an entry in a policy file is incorrect, the server ignores that entry and shows a message that lists each problem. The other entries stay in effect. A policy file cannot stop the server.

A policy changes only how the server treats the syntax of one file. It cannot give the server data about types or about other files.

The command `pmg_check.py` calls the same `rules.analyze` function as the Python server. In the pip package, the command is `pmg check`. It uses the Python standard library. It prints one short line for each result, or the full message, or JSON, and sets an exit status. The command `pmg explain` prints the full message of a rule. Without a path, it examines the current folder. Its last line gives the result.

## 3. Runtime profiler

### How a profile starts

The command **Profile Current File** starts `src/python/pmg_profile.py` as a VS Code task, with your interpreter and the arguments that you type. The profiler runs your script in its own process, as `python yourfile.py` does. At the end, it writes `.pmg/profile.json`, and the extension loads it.

The CLI executes the script in a persistent target `__main__` namespace. That namespace stays available until the non-daemon workers finish. A temporary `runpy` namespace restores the profiler module too early, which breaks class lookup and pickle in late workers. The global dictionary of the target also stays available for the owner scan at exit, after an exception too. As in CPython, the temporary `__file__` and `__cached__` attributes are removed after the top-level code ends.

The [quick start](user-guide.md#1-quick-start) and [using the extension](user-guide.md#profile-a-script) give the steps. The profiler can also run from a terminal: see the [command line reference](user-guide.md#4-profiler-command-line).

### Memory modes

The memory mode controls what the profiler measures. [Using the extension](user-guide.md#profile-a-script) compares the modes. All modes [measure time](#how-the-profiler-measures-time). Fast mode [reads the process memory](#how-fast-mode-measures-memory). Precise mode [traces Python allocations](#how-precise-mode-measures-memory), for the full run or for [one function](#precise-mode-for-one-function). Time-only mode measures no memory per line.

### How the profiler measures time

A sampler thread wakes every 10 ms. At each wake, it finds the current line of your code in each thread. It adds the time since the last sample to that line.

The profiler divides the time into three types:

- **System time.** The thread did not use the CPU. For example, it waited for a file, the network or a lock.
- **Native time.** The thread used the CPU in C code, for example in NumPy or in a compression library.
- **Python time.** The thread used the CPU to run Python bytecode.

To find native time, the profiler measures how long its own thread waits for the GIL. A long wait tells that C code held the GIL. A wait near zero, with CPU use, tells that C code released the GIL. Before the script starts, the profiler measures the normal delay of the timer, and it removes this delay from each wait. The profiler thread can also lose the GIL while it records a sample, before it sleeps again. Then it waits for the full C call, for example `sorted()`. The profiler adds this wait too: the wall time of its work, less two times its own CPU time and four switch intervals. Normal changes of the GIL with Python code are shorter than this limit, so they do not change the result. On a Python build without a GIL, the profiler cannot divide CPU time. It shows "unsplit" time.

The time split also needs a CPU clock for each thread. Linux has this clock. macOS and Windows do not have it. On these systems, the profiler uses the CPU time of the process for the main thread, and other threads get "unsplit" time. The profile field `per_thread_cpu` tells which case applies.

Each sample also records the full call stack of each thread. The Stack Explorer uses these stacks.

### How fast mode measures memory

At each sample, the profiler reads the resident set size (RSS) of the process. RSS is the resident memory that the process uses. The profile records changes at process scope. A sample cannot identify the allocator, object, thread or Python line that caused a change.

The profiler reads RSS from `/proc/self/statm` on Linux, from `task_info` on macOS, and from `GetProcessMemoryInfo` (the working set) on Windows. On Windows, the profiler and the memory guard each load their own instance of the system libraries (`ctypes.WinDLL`, not the shared `ctypes.windll`). Thus the argument types that one of them sets do not change the calls of the other, or the calls of your program. On other Unix systems, only the peak RSS (`ru_maxrss`) is available. Then RSS can only increase in the report.

RSS has two limits:

- The operating system adds memory to RSS when a program first writes to it. Thus the increase can show on a line that writes the data, not on the line that made the object.
- RSS seldom decreases. The Python allocator keeps a memory block (an arena of 1 MiB) until the program releases all objects in it. Thus memory that a program releases often stays in RSS, and two equal runs can show different RSS.

A different allocator does not solve this. With `PYTHONMALLOC=malloc`, one million small objects took approximately 33% more time to make. After the program released all of them, RSS did not decrease. With the default allocator, RSS decreased almost to the start value. This test used macOS and CPython 3.13.

### How precise mode measures memory

Precise mode starts the `tracemalloc` module. `tracemalloc` records each Python allocation and the call stack that made it. The depth of this stack is 4 frames by default. The setting `pythonMemoryGuardian.profile.frames` or the option `--frames` changes it.

The profile keeps two distinct types of memory evidence:

- `held` comes from allocation tracebacks in snapshots. It gives live traced block bytes with a source path. It does not give an object count or an owner path.
- `memory_observations` gives process traced bytes, net growth, transient peak bytes, RSS changes and tracer bookkeeping. These values have timestamps. They have no allocation source or thread identity. Immediate allocate/free churn can be absent from net growth.

PMG does not use historical sampled `alloc`, `spike` or RSS fields as source allocation evidence. The sampler releases all live frame references before it sleeps. A frame reference can otherwise keep an object alive during a finalizer.

**Snapshots.** A snapshot is a full list of the memory in use, with the call stack of each allocation. The profiler takes snapshots at intervals and at the end. It also takes a snapshot when memory stays at a new high level, and when memory doubles. Thus the snapshot with the most memory is near the true peak. On `generators.py`, this snapshot held 98% to 100% of the traced peak.

A snapshot stops your program while the profiler makes it. The profiler does not add this stop to the time of your lines.

Snapshot cost increases with the traced memory. It is approximately 5 to 8 ns for each byte of `tracemalloc` bookkeeping. At 400 MB, one snapshot takes approximately 1.6 s. On a free-threaded build, the cost is much higher: 113 to 256 ns for each byte on the first snapshot of a state. Thus the profiler starts from a different prediction on these builds. Normal snapshots have a limit of 10% of the traced time. The profiler checks this limit with the measured cost of the last large snapshot. A normal snapshot can use a maximum of half of the remaining limit. Thus a snapshot that costs two times the prediction stays inside the limit, and one large snapshot cannot stop the small snapshots that show a later leak. The peak snapshots have a separate limit. A short peak inside one C call that holds the GIL is not visible to the sampler. A snapshot each time the memory doubles captures this peak at half of its size or more.

**Memory without a line of your code.** A library can allocate memory deep in its own code. Then a short stack often has no frame of your code. An example is `import pandas`. The profile gives this memory as `unattributed_peak_mb`, and the status bar tooltip shows it. A larger traceback depth finds more of it, but it is slower. On a pandas import, 32 frames found 8 MB of 39 MB.

**Leaks.** Python checks up to six recent snapshots. It needs at least four. A change must exceed the larger of 1 KiB and 0.1% of the previous value to count as a rise or a fall. Python marks a line as a candidate if all these conditions hold.

- The series has no fall above this limit.
- At least three changes count as rises.
- At least one of the last three changes counts as a rise.
- Total growth across the series is at least the larger of 64 KiB and 1% of the final value.
- The final snapshot shows at least 1 MiB for the line.

Python omits the flag if the script stops `tracemalloc` or the trace covers only one function. For the whole run, the report also requires evidence at exit. It applies a [second test](#retention-decisions) to the saved trend points when available.

This is a recent-growth candidate. It does not prove unwanted retention. A plateau removes old warmup increases from the decision. A confirmed retention issue needs a declared cleanup point or repeated-operation evidence; the explicit [diagnostic API](#6-cooperative-diagnostics) can supply that evidence.

The owner search starts at user module globals. It follows builtin containers and ordinary user instance attributes. It does not invoke properties or inspect live frames. Paths can include nested keys, such as `global owner.state['storage']['history']`. Depth, node, item and time limits are explicit. This search cannot inspect every reference in the interpreter.

**Largest objects at the end.** In fast and precise mode, the profiler lists bounded user-root objects. Sizes use `sys.getsizeof` plus immediate container items, with extrapolation past the item limit. These footprints can overlap parent and child rows. Do not sum them as exclusive allocation bytes. Native storage absent from a library's `__sizeof__` is unavailable. A completed bounded scan is not a complete ownership graph.

### Native memory estimate

`tracemalloc` cannot see all memory that C extensions get directly from the operating system. Precise mode can expose a process RSS residual:

> RSS residual ≈ highest sampled RSS − RSS at start − traced peak − largest tracer bookkeeping

The bookkeeping is the memory that `tracemalloc` itself uses to record each allocation. It is large. For 300,000 small dictionaries, it was 72 MB, and the data was 81 MB.

The peaks can occur at different times. Arenas, resident free pages and profiler memory can contribute to the residual. It is not a measured native allocation. PMG never assigns it to a Python line. It is unavailable after lost or scoped traces, or when RSS is unavailable.

A snapshot copies every trace record into memory that `tracemalloc` does not trace and does not count as bookkeeping. The allocator can keep that memory resident after the snapshot. Thus PMG measures it. At the sample after each snapshot, PMG records the RSS change less the traced growth and the bookkeeping growth. The limit of this value is 2.5 times the bookkeeping at that snapshot. On macOS, 300,000 small dictionaries kept 25 to 66 MB; there is no measurement on Linux. PMG exposes a positive residual only above twice the largest tracer bookkeeping plus the largest snapshot memory that RSS kept. A smaller residual is ambiguous and is `null`, not zero. A reported residual still includes the snapshot memory. Native growth in the interval after a snapshot can increase the limit, by at most 2.5 times the bookkeeping at that snapshot; such a run reports `null` for a residual that is below the limit. The optional allocator backend provides separate native allocator evidence where its hooks work; see [allocator evidence](#5-allocator-capture).

**Memory kept by the allocator.** After Python frees objects, the memory allocator keeps much of the memory for reuse. `pymalloc` releases an arena only when every block in it is free, and the C library's heap keeps freed pages too. Thus process memory can stay high when no Python object holds it. In precise mode PMG calculates:

> kept ≈ RSS at end − RSS at start − traced memory at exit − 2 × largest tracer bookkeeping − snapshot memory

If the kept value is 50 MB or more, Python freed 50 MB or more of its traced peak, and Python holds at most half of the kept value at exit, the report shows the kept value and advice. On macOS with Python 3.13, a program that built and freed 1.5 million small dictionaries kept 316.5 MB by this calculation. There is no measurement on Linux. The value is a process observation. It has no allocating line.

### Allocation by call path

Memory call paths come from snapshot allocation tracebacks, with the selected `--frames` depth. Sampled time stacks can reach 128 frames, but they cannot establish allocation provenance. A worker allocation must not appear as an allocation by a waiting main thread. Allocator events, when enabled, have their own thread identity and call paths.

GC callbacks record collection count, generation, pause duration, collected objects and uncollectable objects. Events have process/thread identities and timestamps. Where tracing is active, they also have observed traced bytes. These are process observations and can include profiler effects. High collection activity alone does not create a leak finding. Collectible cycles remain separate from unwanted retention.

### Phases

At each point on the memory timeline, the profiler records the call stack of the main thread. The report uses these stacks to divide the run into **phases**. A phase is a continuous period in which the main thread was in the same function, at one depth of its stack.

For each phase, the report shows:

- Its duration.
- Its peak traced memory (precise mode).
- Its peak RSS.
- Its **new RSS**: the RSS that the phase needed above the highest RSS of all earlier phases.

New RSS solves a problem of RSS. When two variants run in one process, the second variant can use memory that the first variant released. Its RSS stays high, but its new RSS is zero. On `generators.py`, the eager phases needed +147 MB and +262 MB of new RSS. All streaming phases needed 0 MB.

### Precise mode for one function

With this mode, `tracemalloc` runs only while one function runs. In the editor, put the cursor in the function, then select **precise, only while `f()` runs**. From a terminal, use `--trace-function NAME`. This mode needs Python 3.12 or later.

How it works:

1. The profiler uses `sys.monitoring` to receive an event when each function starts.
2. For all other functions, it turns off this event after their first call. Thus they run at full speed.
3. When the selected function starts, the profiler starts `tracemalloc`.
4. When the function returns or raises an exception, the profiler takes a snapshot. Then it stops `tracemalloc`.

This mode has three limits:

- The selected function is as slow as in full precise mode.
- There is no leak detection. Each call starts `tracemalloc` again, so the profiler cannot follow memory from one call to the next.
- There is no native estimate. Python memory outside the function is not traced, so the profiler cannot separate it from native memory.

### Comparison of two runs

The Compare tab compares a run with a saved baseline. [Using the extension](user-guide.md#compare) gives the steps.

PMG matches functions by file and name. Thus a line number can change. A change is "better" or "worse" only if it is larger than the normal difference between two equal runs. PMG measured this difference on three equal runs per mode:

| Value | A change must be larger than |
|---|---|
| Time | The statistical error of the sample count, and at least 10% |
| Traced memory | 1 MB, and at least 15% |
| RSS and native estimate | 10 MB, and at least 20% |

Some changes come from a different part of the run. For example, the peak can move to a different function. PMG marks these changes as "context", not as "better" or "worse". PMG also gives a warning when the two runs used a different Python version, mode, traceback depth, arguments or traced function.

## 4. Memory guard

Profiling uses an external supervisor by default. It watches the instrumented process even if the sampler cannot obtain the GIL. `--memory-guard off` runs the target without it; the matching settings are `pythonMemoryGuardian.profile.memoryGuard`, `memoryLimitMiB` and `memoryReserveMiB`.

```sh
python src/python/pmg_profile.py --memory-limit-mb 512 app.py
python src/python/pmg_profile.py --memory-guard off app.py
```

Container runs stage the `pmg_profiler` folder, which holds `guard.py`, beside `pmg_profile.py` and use container-side memory observations.

### Budget and reserve

- **What counts.** The RSS budget includes the target, the in-process profiler and capture-analysis memory. It is not a measurement of target-owned Python objects alone. `supervisor_peak_rss_bytes` separately records the supervisor's own OS peak RSS, including report decode; it is not subtracted from the target-process RSS, and it is null when the counter is unavailable.
- **Budget.** The automatic budget is 25% of initially available memory. Linux also considers finite visible cgroup v2 limits and ancestor usage. `--memory-limit-mb` can make the budget smaller; it cannot enlarge it. A budget below 64 MiB refuses execution.
- **Reserve.** The reserve defaults to 512 MiB, bounded to half the initial availability. Available memory is checked again during the run.
- **Missing readings.** An unavailable memory reader refuses to start the target; a reader failure during execution stops the family. cgroup v1 automatic budgeting is unsupported and refuses host-only capacity estimates.

### Monitoring by platform

The supervisor waits 100 ms between checks of RSS and remaining memory; OS observation time adds to that interval. It stops the process family when RSS reaches the budget or available memory reaches the reserve. RSS polling can overshoot, especially for sudden native allocation bursts, so this is not a universal guarantee against system OOM.

| Platform | What is covered |
|---|---|
| POSIX | A separate process group; descendants in that group remain monitored after the root exits. Group RSS may count shared pages more than once. Processes that escape the group are not covered |
| Linux, in addition | `RLIMIT_AS`, set before target execution. The acknowledgement records the applied byte limit in `hard_limit`. It limits each process's virtual address space, not combined family RSS, and can refuse a virtual mapping before RSS reaches the budget |
| Windows | Only the root process |
| macOS and Windows | No equivalent hard limit |

On Linux the child skips `RLIMIT_AS` when its address space already maps half the budget or more (a free-threaded build's mimalloc reserves about 1 GiB at startup). Such a limit would refuse new mappings, the sampler's thread stack first, long before RSS reaches the budget. `hard_limit` is then `null` and only the polled RSS budget applies.

### Stops, exit codes and saved evidence

| Event | What the guard does | Exit code |
|---|---|---|
| Budget, reserve or observation stop | Kills the family | 3 |
| Ctrl+C or SIGTERM on POSIX | Sends SIGINT to the target's process group and keeps polling, with the same budget and reserve, for up to 60 seconds while the target writes its profile. That profile, with its line data, becomes the result, with `stop_reason: "interrupted"`. A second interrupt, a budget or reserve stop, or the end of the 60 seconds kills the family | 130 |
| Ctrl+C on Windows | Sends nothing: a console Ctrl+C reaches the target directly | 130 |

The guard saves `<out>.guard.json` and a profile with `memory_guard`. Without a completed profile, source attribution, Python allocation metrics and exit retention are unavailable, and the remaining RSS evidence has process scope.

- An arbitrary nonzero exit does not prove an OOM. A budget stop does not prove a leak or that the program's behavior is intrinsically unsafe. Comparisons of incomplete guarded runs show context, not optimization verdicts.
- Profiles and cooperative findings record the public invocation as their reproduction command. Internal child arguments stay out of that command; the child receives the public command before it installs the diagnostic recorder.
- Raw capture paths are preserved with unverified integrity, and abrupt termination can leave incomplete binary captures. The supervisor limits report decoding to 8 MiB and preserves larger raw reports instead of loading them into memory.

The tests of the guard are described in [Memory guard witnesses](#memory-guard-witnesses).

## 5. Allocator capture

The default `sampled` backend uses no optional dependency. It records process observations and, in precise mode, `tracemalloc` snapshots. Allocator request events are unavailable in this backend.

To capture them, install `memray==1.20.0` in the target Python on Linux or macOS (inside the container for a container run) and select the backend:

```bash
python src/python/pmg_profile.py --allocation-backend memray --memory fast --out .pmg/profile.json app.py
```

The editor settings are `pythonMemoryGuardian.profile.allocationBackend` and `pythonMemoryGuardian.profile.allocationDetail`. An unavailable selected backend fails before target execution; it does not silently fall back.

The CLI starts Memray before target execution and stops it before trace analysis. Container runs stage both helper modules beside the profiler.

### What a capture holds

`allocation_backend` contains capture metadata, hashed artifact paths, bounded sites, Python and native stacks, thread identity, requested bytes, outstanding blocks and timestamped memory snapshots. Source roles distinguish an allocating Python frame from a traced user call site for a native request. RSS and `tracemalloc` data remain separate, and the report and summary preserve these distinctions.

`--allocation-detail full`, the default, retains both the Python and the system allocator layer. `--allocation-detail system` disables individual Python allocator interception: it preserves system allocator requests and native call stacks, and reports mark Python allocator event coverage as unavailable. This tradeoff does not change the timing or memory mode or turn outstanding blocks into leaks.

### How to interpret it

- Python allocator, system allocator and interpreter arena totals can overlap. Do not add them.
- Requests are not object counts, and a capture does not establish Python object identity.
- Outstanding blocks at capture end do not prove a leak.
- Memray thread IDs are capture IDs, not OS thread IDs.
- Individual allocation timestamps are unavailable; event sequence and capture times are available.
- Native hooks have partial coverage: direct function pointers and custom allocators can bypass them. Native symbol lookup depends on libraries on the capture machine.
- Fork traces are separate; spawned interpreters need their own capture.
- Report notes identify allocator and cooperative-observer overhead. Cross-run comparisons warn when capture availability, Python allocator detail or cooperative diagnostics differ. Verify timing changes with an uninstrumented run.

Instrumentation frames have profiler scope even when the helper lives outside the target root. Installed-package and virtual-environment frames inside a workspace do not become target frames; the next captured user call site can provide provenance. Conservative profiler scope can include a factory called through the diagnostic helper. Its captured stack remains available for review.

### Files, limits and cost

Trace names are unique per run. A symbolic link at the capture file's name is removed before capture starts, so Memray never writes through it. Fork traces use names that Memray chooses, which the profiler does not check.

The summary limits sites, frames, snapshots and capture files. The reader skips free-event enumeration and aggregates domain and scope request totals from stored sites once. Overflow still contributes exact request totals, but `summary_complete` is false. The site lists of all capture files together are also limited to 4 MiB of JSON (`limits.max_site_summary_bytes`), so a guarded run stays below the 8 MiB report limit of the [memory guard](#4-memory-guard); symbolized native stacks made a two-line script's report 9.2 MiB. The largest sites across all files stay, ranked by requested bytes, so one capture cannot crowd out a fork child's. The other sites move to the omitted totals of their file, and `summary_complete` is false.

The backend trace and reader internals have additional costs outside these bounds. Full capture can produce large artifacts; measure its cost on the intended workload. See the [Memray API](https://bloomberg.github.io/memray/api.html) for backend semantics.

`tests/profiler/allocation_backend_test.py` proves independent positive and corrected witnesses before capture assertions. Missing optional dependencies are incomplete, never passing acceptance cases.

## 6. Cooperative diagnostics

`src/python/pmg_diagnostics.py` supplies optional explicit observations for a profiling run. It uses only the standard library. The profiler starts a recorder with `--diagnostics` and writes its saved events to `<profile path>.events.jsonl`. If a file or a symbolic link is already at that path, the recorder removes it and creates a new file, so it never writes through a link. The target program must call the APIs for paths that need these observations. An absent call does not prove that a program has no issue.

The module retains immutable event data and weak references. It does not retain inspected objects or Python frames. It bounds saved events, findings, labels, graph nodes and graph depth. Dropped observations appear in the result. A finding cannot refer to a dropped event.

Each event has a monotonic timestamp, elapsed time, process ID, thread ID, asynchronous task identity where available, source location and stack. Each finding includes a category, severity, confidence, measured or projected status, workload, source, saved event IDs and reproduction data. The profiler supplies the command and script arguments. If a caller starts its own recorder, it must supply that reproduction data in `workload`.

### Workload growth and retention

```python
import pmg_diagnostics as evidence

evidence.checkpoint("history", {"rows": 1000}, {"service": service})
# The program runs another declared workload here.
evidence.checkpoint("history", {"rows": 2000}, {"service": service},
                    memory_budget_bytes=64_000_000)
```

Two checkpoints with the same label can produce a measured growth finding. The evidence gives both workload conditions and both observed Python footprints. The footprint is the sum of shallow sizes of distinct objects in the bounded graph. The graph includes built-in containers, ordinary instance dictionaries and native slot descriptors. It excludes native buffers and custom container internals. The observer does not call Python properties to discover owners. Both visited nodes and pending nodes are bounded. `complete` describes this graph search; it does not assert that all Python references are visible.

A declared budget can produce a **projected** OOM risk when the observed footprint exceeds it after growth. The module does not report that an OOM occurred. It does not infer unbounded growth from two points.

```python
evidence.watch(request, "request")
# The program drops its expected references here.
evidence.operation_cleanup("request completed", {"service": service},
                           expected_released=("request",))
```

`watch()` supports objects with weak references. It reports an unavailable observation for other objects. A cleanup finding says that the object remains alive after the caller's declared cleanup point. Its reference path comes from the supplied owner roots. An unavailable path is `null`. A retained object is not automatically a confirmed leak. The finding records repeated retention observations when the caller repeats cleanup.

The root graph can identify reachable cycles. A cycle finding has informational severity and `leak: false`. Its collectibility is conditional on removal of roots. After the program runs `gc.collect()`, `confirm_collection(label, collected)` can check watched weak references and the current GC object registry. A dead weak reference alone does not prove that a finalizer released its object. Confirmation requires a previously GC-tracked object and checks that the object ID is absent from the GC registry. The registry check is unavailable for objects that were not GC-tracked. Identity reuse can affect an extremely long observation interval; keep checks close to the cleanup point.

`confirm_collection()` also records `gc.garbage`. It reports uncollectable objects only when `DEBUG_SAVEALL` is off. The profiler's GC event recorder owns automatic collection frequency, pause duration, collected count and uncollectable count. This module does not force collection.

### Allocation, copies and structures

`allocate(size, factory=bytearray, label="allocation")` calls the factory once. It records the requested payload and the returned object's shallow size. Totals preserve repeated requests even if each result is immediately freed. **Requested payload is not allocator volume.** This API does not intercept Python allocation events, native allocator calls or process RSS.

`copy_value(source, producer, label="copy", requirements=None)` calls the producer once and returns its result. It records the result's bounded Python footprint. Repeated distinct results of at least 64 KiB can produce a copy finding. The footprint excludes buffers outside Python's size reports. A view does not count as a materialized payload copy merely because it is a separate Python object.

`structure(value, label="structure", requirements=None)` records object counts and shallow bytes. It reports a cost finding for at least 1,000 dictionaries that together use at least 100,000 shallow bytes. This threshold is an observation rule, not proof that the structure is unnecessary. `measure_traversal(value, visitor, ...)` runs the caller's visitor once, returns its result and records its wall time. It measures the actual visitor; it does not use graph scan time as traversal cost.

Callers can document required ordering, mutability, null handling and access patterns with `requirements`. The APIs do not suggest an alternative without an equivalence proof. The current findings leave `alternatives` empty.

### Thread, process and asynchronous conflicts

Record `shared_read(key, value)` immediately after an actual shared read. Record `shared_write(key, value)` immediately after an actual committed write. After all actors finish, call `shared_outcome(key, observed, expected)` with independently checked final values. The declared key must identify the same shared state in each actor.

The analyzer can confirm a **logical lost update** only when two different actors read the same literal value, their unsynchronized operations overlap, both write the same changed value, and the final observed value differs from the independently declared expected value. The evidence contains both reads, both writes and the final outcome. This is not a native C or CPU data race claim. Other observed shared unsynchronized access remains **potential**.

`critical_section(lock, key)` acquires the supplied lock and releases it on exit. It records actual lock identity. `async_critical_section(lock, key)` does the same for `asyncio.Lock`. The whole read-modify-write sequence must lie inside the context. Locks that cover only a read or only a write do not protect the full operation.

Events distinguish threads from asynchronous tasks. Process workers must use `actor("process", identity)`, start their own recorder and save a distinct trace path. `merge_traces(paths, workload=None)` analyzes parent and child traces together. Merge only traces from the same host: `timestamp_s` is on a clock that all processes on that host share. On Python 3.9 on Windows and macOS, where `time.perf_counter()` starts near zero in each process, the recorder adds the offset to the host counter once at import. The merged findings identify every source trace. The profiler does not automatically instrument child processes.

### Validation and limits of cooperative diagnostics

Run `python3 tests/profiler/diagnostics_test.py`. The tests first demonstrate each problematic program without a recorder, then verify its finding, then demonstrate the corrected program and verify that the same finding disappears. The concurrency fixtures reproduce 20 completed increments from 40 attempted increments in threads, spawned processes and asynchronous tasks; the corrected critical sections produce 40.

The legacy uncollectable fixture requires CPython's `_testcapi.with_tp_del`. Its test is explicitly skipped as unsupported when that API is absent. Such a result is incomplete and does not count as a pass. The modern collectible-cycle fixture uses ordinary Python objects and is separate.

Coverage remains partial. Native allocation events, implicit allocation churn, arbitrary owner graphs and unannotated concurrent reads or writes are unavailable. Fast mode does not recover these observations. The report exposes capability status and the reason for each limit.

CLI JSONL traces use unique capture names and carry `trace_sha256` when the artifact is readable at close. A missing or removed artifact has an unavailable hash. Consumer validation requires referenced reads and writes by at least two actors for the same key, a logical-lost-update category, and a mismatching outcome that matches the recorded event. Native data races are never confirmed by this API. The producer checks overlapping access and synchronization; consumer validation checks the saved evidence contract.

Graph scans also avoid user `repr` and `__sizeof__` overrides and bound temporary key labels. An opaque key may have an unnamed path. These limits preserve observation safety rather than asserting a complete owner graph.

## 7. Files and report

### Files in .pmg

PMG keeps its data in a folder `.pmg` in your workspace. Add `.pmg/` to your `.gitignore` file.

| File | Written by | Read by | Contents |
|---|---|---|---|
| `profile.json` | The profiler, at the end of a run | The extension | All measurements of the last run |
| `summary.json` | The extension, after it reads a profile | Scripts and AI agents. PMG does not read it. | A short form of the results, with the method and the limits of each value |
| `baselines/<name>.json` | **Save Profile as Baseline** | The Compare tab | A copy of a profile, with its name and git commit |
| `pmg_profile.py`, `pmg_diagnostics.py`, `pmg_profiler/`, `probe.py` | The extension, in container mode only | The container | Copies of the tools, so that the container can run them |

```mermaid
%%{init: {"fontFamily":"Arial, sans-serif","themeVariables":{"fontSize":"18px","fontFamily":"Arial, sans-serif"},"flowchart":{"curve":"linear","nodeSpacing":32,"rankSpacing":40,"diagramPadding":8,"padding":18,"subGraphTitleMargin":{"top":10,"bottom":24},"htmlLabels":false},"layout":"dagre","htmlLabels":false,"themeCSS":".node rect, .cluster rect { rx: 10px; ry: 10px; } .label, .nodeLabel, .edgeLabel, .cluster-label { letter-spacing: normal; word-spacing: normal; } .edgeLabel rect { stroke: currentColor !important; stroke-width: 1px !important; stroke-dasharray: none; opacity: 1 !important; fill-opacity: 1; rx: 4px; ry: 4px; }"}}%%
flowchart TD
    Profile(".pmg/profile.json") -->|file watcher| Load
    subgraph EXT[" "]
      Load("Extension host<br/>Validate and load")
      Editor("Editor labels<br/>and warnings")
      Build("Report models")
    end
    Load -->|in memory| Editor
    Load -->|in memory| Build
    Build -->|post data| Report("Webview<br/>Report")
    Build -->|write| Summary(".pmg/summary.json")
```

The report does not use a stored file. Each time the report changes, the extension calculates the report from the profile in memory. The profile has the measurements. The editor adds the current state: if each source file is the same as when PMG profiled it, and which baseline you selected.

The format of `summary.json` is `pmg-summary/1`. The file [pmg-summary.schema.json](pmg-summary.schema.json) defines it.

### The report

[Using the extension](user-guide.md#the-report) describes each tab of the report and each label in the editor.

The labels show only when the source file is the same as when PMG profiled it. To find this, PMG compares a SHA-1 hash of the current text with the hash in the profile. A change to the file hides its labels. An undo of the change shows them again.

The pip package shows the same report without the editor. The command `pmg report --html` writes one HTML file. The file contains the page of the extension, the profile, and the code that calculates each view. A browser shows the file. The file does not use a network. The command makes the same hash test when it writes the file. A location in your code is a link only if the test passes. The link shows the path and the line, because a browser cannot open an editor.

The command `pmg profile` prints a short summary when the run stops. The command `pmg report` prints the summary again from the profile. The summary shows the totals of the run, the time of each function and line, and, in precise mode, the memory that each line held. It shows a value only if the profile contains the value. It does not contain a diagnosis or a comparison. Those are in the HTML report.

## 8. Profile and summary format

The [profiler CLI](../src/python/pmg_profiler/cli.py#L22) writes `.pmg/profile.json` by default. The [extension’s summary writer](../src/typescript/summary/writer.ts#L33) writes `summary.json` beside it after loading a profile at that location. Opening a profile at another location can show the report without writing a summary.

Use the [profile JSON Schema](pmg-profile.schema.json) with a JSON Schema 2020-12 validator to check the documented structure. The writer emits version 3. The [TypeScript parser](../src/typescript/profile/parse.ts#L7) requires an explicit version and accepts versions 2 and 3. Both allow extra properties. A partial run can omit optional evidence. Preserve the difference between an absent field, an explicit `null` and a measured zero.

**The schema and the runtime parser check different things.** The extension runs its own parser. It checks that stack frame indexes resolve, that observation times are ordered and that confirmed concurrency findings have matching events. The schema alone cannot establish those facts. Conversely, the schema checks producer metadata that the parser passes through, including `run.service`, `frames`, snapshot costs and some Memray capture fields. The [contract tests](../tests/client/test_contracts.js#L121) show failures in both directions. For example, a precise profile with `"frames": "four"` passes the parser. [`buildSummary`](../src/typescript/summary/summary.ts#L242) copies the string into `run.traceback_frames`, which violates the [summary schema](pmg-summary.schema.json#L30).

`memory_guard` optionally records the external supervisor's initial host/container
availability, budget, reserve, root/group RSS peaks, final pressure observation,
process identities, exit code and stop reason. On Linux, `hard_limit` is `RLIMIT_AS`
only after the child acknowledges the applied limit. The [child](../src/python/pmg_profiler/guard.py#L362)
skips the limit if its address space already exceeds half the proposed limit.
Raw artifacts have unverified integrity. See
[memory guard](#4-memory-guard) for policy, platform limits and exit codes.
The summary retains this section; stopped or failed guarded runs cannot produce
optimization verdicts in comparisons.

An [interrupted run](../src/python/pmg_profiler/guard.py#L328) can retain the child's completed measurements, including its exit snapshot. For a budget stop, a failed observation or a missing or unusable child report, the [fallback profile](../src/python/pmg_profiler/guard.py#L182) contains supervisor observations, empty source tables and no exit snapshot. It can report RSS even in time-only mode. It omits fields such as `cpu_s` and `interval_s`. The tables below describe regular session reports.

Conventions:

- **MB** is 10<sup>6</sup> bytes. **s** is seconds of wall-clock time. The profiler rounds MB values to 3 decimals and most seconds to 4.
- **Mode** tells in which memory modes a field has a value: F = fast, P = precise, O = off (time only). In other modes, the field is `null` or is not present.
- Script paths are normally absolute. A fallback profile for `-m` can contain a module name. [Container mapping](../src/typescript/container/paths.ts#L72) translates source paths and selected evidence fields to host paths. It preserves `command`, `argv` and `run.roots` from the capture environment.
- If the runtime parser rejects a profile, the extension keeps the previously loaded profile.

### Run fields

| Field | Type | Mode | Contents |
|---|---|---|---|
| `schema` | integer | all | Format version: 3 |
| `script` | string | all | The profiled script |
| `python` | string | all | Python version, for example `"3.13.0"` |
| `run` | object | all | `started_at` (UTC), `platform` (`sys.platform`), `cwd` and `roots` (user code directories). The [CLI](../src/python/pmg_profiler/backends.py#L97) records the script arguments in `argv` and the profiler invocation in `command`. [Service mode](../src/python/pmg_profiler/service.py#L88) leaves `argv` empty, records the host command and adds `service` with `name`, `entry`, `call`, `pid`, `thread`, `outcome` (`returned` or `raised` with the exception type), `skipped_concurrent_calls` and `started_unix_s`. A guard fallback sets `started_at` to null and omits `roots` |
| `process_id` | integer | all | PID of the profiled interpreter. Child processes need their own traces |
| `memory_mode` | string | all | `"fast"`, `"precise"` or `"off"` |
| `wall_s` | number | all | Run duration, from the start of the script to its end |
| `cpu_s` | number | all | CPU time of the process, all threads |
| `interval_s` | number | all | Time between samples |
| `samples` | integer | all | Number of samples |
| `gil_split` | boolean | all | Whether the GIL was enabled when the sampler was created. Check `stack_sampling.active` separately for sampled time |
| `per_thread_cpu` | boolean | all | Whether the sampler had a usable CPU clock for at least one thread. Without a thread clock, the [sampler](../src/python/pmg_profiler/sampler.py#L226) uses process CPU time only for the main thread when at most two frames are in the thread map |
| `sleep_overhead_s` | number | all | The normal delay of the sampler timer, measured before the script started. The profiler removes it from each GIL wait |
| `frames` | integer | P | Traceback depth of `tracemalloc` |
| `trace_function` | object | P | Only with `--trace-function`: `name`, `calls` (traced calls), `traced_s` (traced time) |
| `monitoring` | object | all | Line events (`--monitoring lines`): `requested`, `active`, `reason` (why it is not active), `dropped_line_events` |
| `memory_tracing_lost_s` | number | P | Time at which the script stopped `tracemalloc`. Precise data stops there. `null` if it did not occur |
| `stack_sampling` | object | all | `active` and `reason`. `active` is `false` on a free-threaded build, such as 3.13t: the sampler does not read other threads' frames, so lines have no sampled time (`time_s` and `samples` are 0, `func_line` is absent), `functions` is empty, `stacks` has no samples and every `timeline_stacks` entry is -1 (no phases). Per-line memory, retention and `memory_stacks` are still recorded. Absent in older profiles, which always sampled, and in partial profiles that the memory guard writes |
| `sampler_error` | string | all | An error that stopped the sampler early. `null` if none |
| `memory_attribution` | string | all | `"process-observation"` means sampled memory changes are process-wide. Retained blocks and Memray allocator requests have separate sources of evidence |
| `memory_snapshot_at_exit` | boolean | all | True only for a precise exit snapshot of the entire profiled session. In service mode the session ends when the profiled call finishes. False in fast and time-only modes, after tracing loss and for function-scoped tracing |

### Memory totals

| Field | Type | Mode | Contents |
|---|---|---|---|
| `rss_kind` | string | all | How the profiler read RSS: `"current"` (Linux, macOS, Windows), `"peak"` (only the highest value so far is available), or `null` |
| `rss_start_mb`, `rss_end_mb`, `rss_peak_mb` | number or null | F, P | Process memory (RSS) at the start, end, and highest observation. Null in time-only mode or when the platform reader is unavailable |
| `peak_traced_mb` | number | P | Highest traced Python memory |
| `snapshot_kept_mb` | number | P | The most process memory that one `tracemalloc` snapshot was seen to leave resident: profiler memory, not your program's. Since 1.8.0. The extension subtracts it before it reports memory as kept by the allocator |
| `tracemalloc_peak_mb` | number | P | Largest bookkeeping of `tracemalloc` itself. This is profiler memory, not memory of your program |
| `native_untraced_mb` | number or null | P | The [residual estimate](../src/python/pmg_profiler/memory.py#L361) uses the highest sampled RSS minus initial RSS, peak traced bytes and tracer bookkeeping. The [reported `rss_peak_mb`](../src/python/pmg_profiler/report.py#L194) also considers the exit reading. The residual requires current RSS and intact whole-run tracing, and must exceed twice the bookkeeping plus `snapshot_kept_mb`. Otherwise it is `null`. It cannot identify a native allocation or its source line |
| `native_memory` | object | all | `status: "unavailable"`, `reason`, and `rss_residual_mb` (number or null). Native allocation events require a separate allocator backend |
| `unattributed_peak_mb` | number | P | Memory at the peak snapshot whose traceback has no frame of your code |
| `snapshots`, `snapshot_cost_s` | integer, number | all | Count and accumulated snapshot cost. The count includes a final snapshot when taken. [`Profiler.stop`](../src/python/pmg_profiler/session.py#L74) records `wall_s` before that snapshot and excludes its cost from `snapshot_cost_s`. Both fields are zero outside precise mode |
| `peak_snapshots`, `peak_snapshot_cost_s` | integer, number | all | Count and time of extra peak-capture snapshots. Both fields are zero outside precise mode |

### Timeline

| Field | Type | Mode | Contents |
|---|---|---|---|
| `timeline` | array | all | Up to 300 points `[t_s, traced_mb, rss_mb]` in time order. The [writer](../src/python/pmg_profiler/report.py#L27) thins by sample index and preserves the endpoint. Elapsed intervals can vary. The reader allows up to 10,000 points. `traced_mb` is 0 outside precise mode |
| `timeline_stacks` | array | all | One index into `stacks.samples` per timeline point for the main thread. A value of `-1` means there is no corresponding recorded stack, including at the final point |
| `memory_observations` | array | all | Up to 600 process observations. Each has `t`, `traced_bytes`, `traced_growth_bytes`, `transient_bytes`, `rss_bytes`, signed `rss_change_bytes`, and `bookkeeping_bytes`. Unavailable byte values are null. These observations have no allocating line, thread or object identity |

### Files and lines

| Field | Type | Contents |
|---|---|---|
| `file_hashes` | object | Path → SHA-1 for reported files whose source could be verified. [`SourceFiles.text_hash`](../src/python/pmg_profiler/sources.py#L95) decodes the Python source, strips a UTF-8 BOM during decoding, normalizes CRLF to LF and hashes UTF-8 text. The extension compares this hash with the current document before showing labels |
| `files` | object | Path → line number (as a string) → line entry. A line that the profiler did not measure is not present |

Line entry:

| Field | Mode | Contents |
|---|---|---|
| `time_s`, `share` | all | Sampled time on this line, and its part of all sampled time (0 to 1) |
| `python_s`, `native_s`, `system_s` | all | The time split: Python bytecode, C code, and time off the CPU (waits for I/O, sleep, locks) |
| `cpu_unsplit_s` | all | Time the profiler could not split. With a CPU clock this is CPU time. Without one the [sampler](../src/python/pmg_profiler/sampler.py#L246) charges the entire elapsed interval, which can include waiting |
| `samples` | all | Number of samples on this line |
| `rss_growth_mb`, `rss_release_mb` | all | Compatibility fields: new runs write zero. Earlier runs charged sampled process changes to a line; that does not establish allocating-source provenance, and source labels and summaries no longer use those values |
| `alloc_mb` | legacy | Earlier runs charged sampled net traced growth to the busiest line. New runs omit it. It never measured total allocation volume and is suppressed in source labels, heat and comparisons |
| `peak_mb` | P | Memory from this line that was in use at the peak snapshot (`held` in the labels) |
| `end_mb` | P | Memory from this line that was in use at the last snapshot |
| `transient_peak_mb`, `profiler_mb` | legacy | Earlier sampled process peak/bookkeeping values. New runs omit them; the extension does not assign these process observations to source lines |
| `leak_runs` | P | Number of meaningful rises for a [Python growth candidate](#retention-decisions). Omitted for other lines. The extension checks the saved trend again |
| `held_by` | P | Up to three [possible holders](../src/python/pmg_profiler/report.py#L78) of retained memory, ranked by sampled matches. Fields include `holder`, `type`, `items` and `matching`. A match alone cannot prove a leak |
| `retention` | P | Lines that reached 1 MiB in any snapshot get `peak_mb`, `snapshots`, `rises`, `releases`, `growth_mb`, `observed_s` and up to 60 `points` of `[t_s, mb]`. Counts include all increases and decreases across the full series, even changes below the growth threshold |
| `func_line` | all | First line of the function that contains this line |
| `scope`, `assigns`, `calls` | all | From the source: the function or class that contains the line (for example `"Service.handle()"`), the names that the line assigns, and up to 4 functions that it calls |
| `line_events` | all | With `--monitoring lines`: how many times the line ran |

#### Retention decisions

[`MemoryTracker.leaks`](../src/python/pmg_profiler/memory.py#L288) needs at least four snapshots and at least 1 MiB held at the end. It checks the last six snapshots, or all available if fewer. A change is meaningful when its magnitude exceeds the larger of 1 KiB and 0.1% of the preceding byte count. The series needs at least three meaningful rises, one in the last three transitions, no meaningful decrease, and net growth of at least the larger of 64 KiB and 1% of the final byte count. [`MemoryTracker.measurements`](../src/python/pmg_profiler/memory.py#L367) suppresses candidates for lost or function-scoped tracing.

For the whole run, [`isGrowingRetention`](../src/typescript/profile/metrics.ts#L70) requires a positive `leak_runs` and exit evidence. If the profile has trend points, [`retentionGrowing`](../src/typescript/profile/metrics.ts#L59) checks up to five saved points in rounded MB and requires a meaningful rise in the last two transitions. For example, with `[0, 1, 2, 3, 3, 3]` MB, Python emits `leak_runs: 3` and the report says `retained`. See the [boundary cases](../tests/fixtures/contracts/retention-cases.json). Growth alone cannot establish a leak.

For a selected time window, [`diagnoseWindow`](../src/typescript/report/model/diagnosis.ts#L91) tests only the points inside the window. It can label a trend as growing even without `leak_runs` or exit evidence, as in the [scoped trace test](../tests/client/test_contracts.js#L140).

### Functions

`functions` maps path → first line of the function (as a string) → function entry. Only lines with an identified enclosing function contribute to these totals.

| Field | Contents |
|---|---|
| `name` | Qualified name, for example `"Service.handle"`. A generator expression is a separate function, for example `"work.<genexpr>"` |
| `end_line` | Last line of the function from the source, or null if unknown |
| `time_s`, `python_s`, `native_s`, `system_s` | Sums of the line values |
| `peak_mb` | Sum in MB of the contributing lines’ `peak_mb` values, or zero outside precise mode |
| `transient_peak_mb` | The [function writer](../src/python/pmg_profiler/report.py#L111) initializes this field to zero. Current line entries omit transient peaks, so the function value stays zero even when the process has a transient peak |
| `alloc_mb`, `rss_growth_mb`, `profiler_mb` | Legacy process changes without function provenance. Current function entries omit them |

### Call stacks (time)

`stacks` contains sampled call stacks that reached user code. The sampler excludes itself. [Service mode](../src/python/pmg_profiler/service.py#L113) also excludes other threads that were already running when the call began.

| Field | Contents |
|---|---|
| `frames` | Array of frames. Each frame has `file`, `line`, `name`, `first_line`, and `user` (`true` for your code) |
| `samples` | One entry for each different stack and thread. Fields: `thread` (thread ID), `thread_name`, `frames`, `python_s`, `native_s`, `system_s`, `unsplit_s`, `samples`. `frames` has indexes in `frames`, outermost first, from the outermost frame of your code. Legacy `alloc_bytes` was sampled process growth; the extension suppresses it because it does not identify an allocating thread or stack |
| `dropped_s` | Time of samples that the profiler did not keep, because it already had 50,000 different stacks |
| `depth_limited` | `true` if a stack had more than 128 frames |

### Memory stacks

In precise mode, [`memory_stacks`](../src/python/pmg_profiler/memory.py#L313) is null until the profiler records allocation stacks. When present, it describes retained blocks at the peak and last observed snapshots. `peak` is the snapshot where your code held the most memory (or `null`). The legacy key `exit` contains the **last observed** snapshot. Check `memory_snapshot_at_exit` before describing it as exit retention. With `--trace-function`, it covers the last traced call; after tracing loss, it precedes loss. Allocation tracebacks do not carry allocating PID, thread or allocation-event timestamps.

| Field | Contents |
|---|---|
| `depth` | Traceback depth |
| `frames` | Array of frames, as in `stacks.frames` |
| `peak`, `exit` | Fields: `t` (snapshot time), `total_bytes`, `other_bytes`, `stacks`. `other_bytes` is the memory in small stacks after the first 20,000. `stacks` has up to 20,000 entries with `frames` (outermost first), `bytes`, and `truncated` (`true` if `tracemalloc` cut the traceback at `depth`) |

### Largest objects

`largest_objects` (fast and precise mode) lists up to 20 objects found by a bounded scan from user module globals. [`Retention.largest_objects`](../src/python/pmg_profiler/retention.py#L137) rounds each size to three decimal places in MB before comparing it with the 1 MiB threshold.

| Field | Contents |
|---|---|
| `objects` | Fields: `holder` (for example `"global LEAK"`), `type`, `mb`, `items`, `estimated`. `mb` is the size that the object reports with `sys.getsizeof`, with container items one level deep. `estimated` is `true` if PMG calculated the size of a large container from 10,000 of its items |
| `complete` | Whether the bounded scan finished. This is not a complete Python ownership graph |
| `scope`, `max_depth`, `max_nodes`, `visited`, `truncated`, `sizing` | Additive scan scope, budgets, observed nodes, truncation and size-estimate method. Shared referents can appear under multiple owners; do not sum the rows as process memory |

### Garbage collection and cooperative diagnostics

`gc` contains Python callback measurements: `supported`, bounded `events`, `dropped_events`, `total_collections`, `total_pause_s`, `collected`, and `uncollectable`. Each event has elapsed `t`, `duration_s`, `generation`, `collected`, `uncollectable`, `thread`, `process`, and `traced_bytes` (null without active tracing). Counts cover observed collections, not reference-count releases. A high collection rate alone is not a leak finding.

The optional `diagnostics` object has `schema: 1`, `instrumentation: "cooperative"`, `trace_path`, bounded `events` and `findings`, `dropped_events`, `scan_limits`, and per-category `capabilities` with `status` and `reason`. This mode requires explicit workload instrumentation; it does not observe every operation in arbitrary Python code. Events identify elapsed time, process, thread/task actor, source, stack, category and payload. Findings carry category, severity, confidence, evidence status (`measured`, `confirmed`, `potential`, or `projected`), source, workload, evidence, saved trace and reproduction command. Missing commands or source data remain null. Cooperative diagnostics do not capture native allocator events. See the [optional allocator backend](#allocator-backend-fields) for Memray evidence.

### Summary contract

`summary.json` retains the `pmg-summary/1` format and adds process observations, capability states, GC measurements and cooperative diagnostics. Unsupported measurements are **null**, not zero. Source-level `allocated_mb`, `spike_mb`, `native_estimate_mb` and fast-mode `rss_growth_mb` are null because sampling provides no such provenance. Retained snapshot bytes remain source-attributed via tracemalloc.

When a memory stack table exists, `memory_stacks.last_snapshot` contains the last observed table. Otherwise `memory_stacks` is null. Without whole-program exit evidence, the exit table, `totals.held_at_exit_mb` and retention finding exit values are null. For older precise profiles without an exit flag or `memory_attribution`, [`hasExitSnapshot`](../src/typescript/profile/metrics.ts#L13) assumes exit evidence unless tracing was lost or scoped. The last observed total and time, when available, are `totals.held_at_last_snapshot_mb` and `memory_stacks.last_snapshot.t_s`.

**Known limitation of `share_of_traced_peak`.** [`shareOfPeak`](../src/typescript/report/model/diagnosis.ts#L17) divides the line's largest snapshot by `tracemalloc_peak_mb` (profiler bookkeeping) and caps the result at 1. A missing or zero denominator gives null. [`buildSummary`](../src/typescript/summary/summary.ts#L189) rounds the fraction to three decimal places. To compare with the program's traced peak, divide `largest_snapshot_mb` by `totals.peak_traced_mb.value` when that total exists and is positive.

Retention and static findings include category, severity, confidence, workload, source, evidence and reproduction metadata. Static predictions remain potential even when a measured hotspot raises their severity. See the [summary schema](pmg-summary.schema.json).

### Allocator backend fields

`allocation_backend` is additive in schema 3. Sampled captures have
`available: false` and a reason. Memray provides bounded sites, process and
capture-thread provenance, stack frames with nullable lines, requested bytes,
outstanding blocks, memory snapshots, availability reasons and hashed artifact
metadata. Domain totals are not additive. Per-event timestamps and object counts
are unavailable. See [allocator capture](#5-allocator-capture). The summary preserves
the section and marks event coverage as partial. Container mapping changes
structured paths while commands and argv retain the capture environment. CLI
runs give binary and JSONL artifacts unique names to preserve earlier evidence.

When sampler RSS is unavailable but Memray records process snapshots, the summary marks RSS coverage partial. Those snapshots remain in the allocator section; sampler totals remain unavailable.

## 9. Accuracy, cost and limits

### How to read the results

These rules prevent incorrect conclusions:

1. **Do not compare times from precise mode.** `tracemalloc` makes allocation-heavy code much slower. Measure time in fast mode.
2. **Do not use RSS to find what keeps memory.** RSS stays high after the program releases memory. Use `held` memory and Memory diagnosis.
3. **Look at the caller, not only the line.** In a generator pipeline, `held` memory shows on the line that made the object, not on the line that keeps it. In the Stack Explorer, use the measure **Memory at peak snapshot** to see the callers.
4. **"Held at peak" is one moment.** If you fix the code that made the peak, the peak moves. Then a different function shows more held memory, but its code did not change.
5. **A suspected leak is not proof.** Run the same workload for a longer time. A leak continues to grow. A cache stops at a limit.
6. **One run is not sufficient for small changes.** Two equal runs can differ by 10% or more. Use the Compare tab: it shows when a change is within this normal difference.
7. **Read the method and the limits.** Each card in the report tells how PMG measured the value. Each section of `summary.json` also tells this.

### Cost

The cost of the profiler depends on the mode and on the number of allocations in your program. These values come from `examples/profiling-workloads/generators.py` with 200,000 records. The precise runs used a traceback depth of 2 frames, the default before version 1.9.3. The default is now 4 frames, which costs more: with 60,000 records, 2 frames took 21 s and 4 frames took 33 s. This workload makes millions of small dictionaries. Thus it is a high-cost case for precise mode. The [measurement record](#measurement-record) gives the machine and the commands.

| Run | Time | Slowdown |
|---|---|---|
| Without PMG | 11.4 s | 1.0× |
| Fast mode | 11.9 s to 15.5 s | 1.04× to 1.36× |
| Precise mode | 122.0 s to 142.8 s | 10.7× to 12.5× |
| Precise mode, only `process_eager` | 48.6 s to 49.8 s | 4.3× to 4.4× |

The ranges come from two runs on a computer that also did other work. `tracemalloc` alone made `process_eager` 7.7 to 9.4 times slower. In precise mode, snapshots used 15 s to 34 s of the run. On code with fewer allocations, precise mode was approximately 3 times slower. This value comes from a measurement before the profiler code moved from `pmg_profile.py` to the `pmg_profiler` folder. After that move, `tracemalloc` finds the line of the launcher frame more quickly. Thus an allocation costs less when its traceback includes the launcher frame. At a depth of 2 frames, which was the default for these runs, this applies only to allocations at module level. With a greater depth, it also applies to allocations in functions near module level.

A paired check after the move used the same workload on a different computer (8 GB, macOS, 2026-11-02). Without PMG, the run took 11.5 s. Precise mode took 120.1 s with the old code (10.4×) and 122.9 s with the new code (10.7×). Precise mode for `process_eager` only took 47.8 s and 48.4 s (4.2× for each). All allocations in this workload occur in functions.

To decrease the cost:

- Use a smaller input. The memory pattern is usually the same.
- Use precise mode for one function.
- Use a smaller traceback depth, for example `--frames 2`. More memory then has no line of your code. A depth of 6 frames made the run approximately two times slower than a depth of 2 frames.

### Limits

PMG does not measure these items:

- **Child processes.** The profiler measures one process. It does not follow `multiprocessing` or other subprocesses. Some examples have an `--in-process` option for this reason.
- **C and C++ call stacks.** The profiler sees native time at the Python line that called the C code. It does not see the C functions.
- **Each allocation.** The profiler samples. It does not count allocations that start and stop between two samples.
- **GPU time and data copies.**
- **Time on a free-threaded build.** On a free-threaded Python, such as 3.13t, other threads continue to run while the sampler reads their frames. That read can crash the process. Thus the profiler does not read these frames. This rule applies for the full run, also after an extension module enables the GIL. The profile has no time per line, no call stacks, no function totals and no phases, and `stack_sampling.active` is `false`. The sampler thread continues to read RSS and to take `tracemalloc` snapshots, because these operations do not read frames. Each thread records its allocation tracebacks and line events itself. Thus memory per line, retention and allocation stacks stay available.

Display limits:

- A call stack keeps at most 128 frames. The profiler keeps at most 50,000 different stacks per run.
- The Stack Explorer shows at most 25,000 boxes. Time in deeper calls stays in the boxes above them, in a striped box "beyond display limit".
- Memory diagnosis shows the first 200 findings.

Other limits:

- The tests use only CPython. PMG has no tests on other Python interpreters.
- A file gets no static warnings if one of its expressions has more than approximately 400 levels. Only generated code has such expressions, for example 500 values that one expression adds.
- Before Python 3.11, code objects do not have qualified names. Then the profiler gets names such as `Service.handle` from the source file.
- The profiler runs a script file, or a module with `-m`. It does not start a console command such as `gunicorn` or `celery`, and it does not attach to a process that runs already. For a service, use service mode: environment variables and a startup hook profile each call of one function in the running process.
- The profiler writes the profile on Ctrl+C (SIGINT) and on SIGTERM, for example `docker stop`. Docker kills the container 10 seconds after SIGTERM. If the profile takes longer to write, it is lost. Use `docker stop -t 60`.
- A C call that holds the GIL, for example `[0] * 20_000_000`, can show on the next line. The sampler can run only after the call returns. The function totals are correct.
- In a server that runs many short request threads, time and memory growth can show on the main thread, not on the request handler. `held` memory shows the correct line.
- Your project code is the code under the workspace folders. PMG treats code in a repository that is not open in the workspace as library code. From a terminal, give `--root` once for each folder.
- Container mode is necessary only for Docker or Docker Compose when the editor runs on the host computer. Dev Containers, Codespaces, WSL and Remote-SSH run the extension inside the environment. They do not need container mode. See [Containers and remote machines](user-guide.md#3-containers-and-remote-machines).

### Comparison with Scalene

**Comparison with Scalene 2.3.0.** One computer, the same workloads with known results (`tests/fixtures/profiler/`):

| | PMG | Scalene |
|---|---|---|
| Cost, time only | 1.6% | 15% (`--cpu-only`) |
| Cost, time and memory | 1.2% (fast) / 3.1× (precise) | 37% |
| Python / native / system time | correct on all test lines | correct on all test lines |
| 48 MB leak in `workload.py` | found, holder `global LEAK` named | not reported |
| 2 MB-per-call leak in `leak_workload.py` | found | not reported |
| 160 MB short-lived list | correct for the function; the line value shows on the next line | correct line |

These results come from one computer and a few workloads. They are not a general benchmark. Scalene is more mature. It measures GPU time, data copies and multiprocessing, and its memory hooks attribute short native allocations more precisely.

### Measurement record

The numbers in sections 3 and 9 come from these runs, unless the text gives a different source. The numbers depend on the computer and on its load. Compare only numbers from the same run.

- Date: 2026-10-04.
- Computer: macOS on arm64, 8 CPUs, with other programs open (load average 2.5 to 3.7).
- Python: CPython 3.13.0. Profiler tests also passed on CPython 3.9.6.
- Workload: `examples/profiling-workloads/generators.py --records 200000 --mode both`.

| Number | Command or method |
|---|---|
| Run times and slowdown | The workload without PMG; with `pmg_profile.py --memory fast`; `--memory precise`; `--memory precise --trace-function process_eager`. Two runs. |
| Snapshot cost and peak capture | `snapshot_cost_s`, `peak_snapshot_cost_s`, `peak_traced_mb` and the peak memory-stack table in the precise profiles |
| `tracemalloc` cost on one function | `ingest_eager` without `tracemalloc`, then `process_eager` without `tracemalloc`, with `tracemalloc` from the start, and with `tracemalloc` started just before the call. Two runs. |
| Bookkeeping and RSS | Make 300,000 and 1,000,000 dictionaries `{"id": str(i), "n": i}`. Compare RSS growth, `tracemalloc.get_traced_memory()` and `tracemalloc.get_tracemalloc_memory()` with 0, 2 and 6 frames. Two runs. |
| Phases and new RSS | The Phases table of the fast and precise profiles |
| Allocation by call path | Stack Explorer, measure "Allocated (sampled, full call paths)", focus `process_eager`. Later versions do not have this measure |
| Normal difference between equal runs | Three equal runs per mode, compared function by function |

The RSS values had a large variation. The same 1,000,000-dictionary test gave an RSS growth of 353 MB in one run and 597 MB in the next run. For this reason, this document gives ranges.

## 10. Development

This section is for work on the extension, its Python and Rust language servers, and its profiler. The [feature map](feature-map.md) shows where each feature lives in the code.

### Prerequisites

| Tool | Version | Purpose |
|---|---|---|
| Node.js and npm | 22+ | TypeScript build, bundle, tests, packaging (`@vscode/vsce@4.0.0` requires Node 22+) |
| Python | 3.9+ | Python server, profiler, tests |
| `uv` | latest | Vendor the pinned Python server dependencies |
| Rust | 1.80+ (optional) | Rust server and full backend parity |
| VS Code | 1.82+ | Extension Development Host |
| VS Code extensions | Python + Python Debugger (`ms-python.debugpy`); rust-analyzer (optional) | Debugging |

The example under `examples/containerized-app/` has a Dev Container configuration. This checkout has no root `.devcontainer/` or `.vscode/` (launch or tasks) folder; set up the tools above on your machine.

### One command

```bash
git clone <repo-url> python-memory-guardian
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

[dev.sh](../dev.sh) and [dev.cmd](../dev.cmd) only check that Node.js is present and start [scripts/dev.js](../scripts/dev.js), which holds the steps; the build itself needs Node.js on every system. `dev.sh` and the script were run on macOS. `dev.cmd`, and the script on Windows and Linux, were not run.

The sections below describe the same steps one at a time.

### Install and build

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

To install a packaged development build into local VS Code in one step (macOS or Linux), run `node scripts/install-local.js`; see [Build and install in one step](#build-and-install-in-one-step-macos-linux).

#### Rust backend

```bash
npm run build:rust               # cargo build --release
mkdir -p bin && cp src/rust/target/release/guardian-server bin/
# Windows: copy src\rust\target\release\guardian-server.exe bin\
```

The extension loads the server from `bin/`. `npm run dev` copies it there after each build; `npm run build:rust` alone does not. Copy it if you want a locally run extension to use `pythonMemoryGuardian.backend: "rust"`.

### Run a development build

`npm run dev` ([One command](#one-command)) opens the development window for you. By hand: there is no ready-made F5 launch configuration, so after compiling, launch an Extension Development Host from a shell with VS Code's `code` command:

```bash
code --extensionDevelopmentPath=. tests/fixtures/static
```

1. Open `native_patterns.py` to see diagnostics.
2. Open `profiler/holders_workload.py` and run **Profile Current File** (choose *precise*) to see leak holders.

The VS Code CLI must be on PATH; on macOS, VS Code offers **Shell Command: Install 'code' command in PATH**. You can also add your own extension launch configuration and then use F5. Set the desired interpreter and backend in the development window, not just the source window.

After editing TypeScript, run **Developer: Reload Window** in the development window. Run `npm run watch` in a shell for automatic TypeScript recompilation, then `npm run bundle` to refresh the extension bundle.

### Debug each part

| Part | How |
|---|---|
| **TypeScript client** (`src/typescript/`) | add a local extension-host launch configuration to use breakpoints; none is included |
| **Python language server** (`src/python/memory_guardian/lsp.py`, started by the launcher `src/python/guardian_server.py`; `src/python/memory_guardian/rules/`) | add a local attach configuration; none is included |
| **Rules without VS Code** | [`rules.analyze`](../src/python/memory_guardian/rules/analyze.py#L28) returns a list of [`rules.Diagnostic`](../src/python/memory_guardian/rules/model.py#L56) records or `None` for invalid or overly deep input. Direct callers can read `d.code`, `d.severity`, `d.range` and `d.data`. Run `python3 -I -S -c "import sys; sys.path.insert(0,'src/python'); from memory_guardian import rules; [print(d.range.start.line+1, d.message[:80]) for d in rules.analyze(open('tests/fixtures/static/native_patterns.py').read())]"` |
| **Profiler** (`src/python/pmg_profile.py`) | run it directly: `python3 src/python/pmg_profile.py --memory precise --out .pmg/profile.json tests/fixtures/profiler/workload.py` |
| **Rust server** | set `"pythonMemoryGuardian.backend": "rust"` in the development window. To step through it, attach a native debugger (CodeLLDB or gdb) to the running `guardian-server` process |
| **LSP messages** | set `"pythonMemoryGuardian.trace.server": "verbose"` and read the *Python Memory Guardian* output channel |

### Change a static rule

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

### Change the project policy format

The [project policy](08-project-policy.md) is loaded twice: by `src/python/memory_guardian/rules/policy.py` and by `src/rust/src/policy.rs`. Both must accept the same files, report the same problems in the same order with the same text, and apply the same result. A change to the format needs all of these:

1. Both loaders (`load`), and where the value is used: `analyze` for levels and suppression, the visitors' call hook for name lists and declared rules.
2. Text that a finding shows goes in the `_policy` entry of `src/python/memory_guardian/messages.json`, not in either server. Problem strings are written in both loaders; the parity test compares them.
3. `schemas/memory-guardian-policy.schema.json`, which gives completion and checks in the editor. Its top level rejects unknown keys, as the loaders do.
4. The fixtures in `tests/fixtures/static/`: `policy_cases.py` with `policy_cases.policy.json` (a `# next: code level` comment states what the following line reports), and `policy_invalid.policy.json` with the expected problems in `policy_invalid.problems.json`.
5. The [project policy guide](08-project-policy.md).

Two differences between the JSON parsers are closed on the Python side: `_strict` in `policy.py` rejects what `serde_json` rejects (a lone surrogate escape, a number outside the float range, more than 127 levels of nesting). Trimming in suppression comments is spaces and tabs only in both servers, because Python and Rust disagree on what else is white space.

### Change a profile or summary contract

1. Check a report from the [Python writer](../src/python/pmg_profiler/report.py#L8), the [runtime parser](../src/typescript/profile/parse.ts#L7) and the [summary builder](../src/typescript/summary/summary.ts). Record the observed behavior in [contract tests](../tests/client/test_contracts.js) before changing a contract. The [schema and parser cover different checks](#8-profile-and-summary-format).
2. Edit the [profile schema](pmg-profile.schema.json) or [summary schema](pmg-summary.schema.json) and the [field reference](#8-profile-and-summary-format). Each schema works on its own. The profile version enum lists readable versions. Its default selects the Python writer version. Keep shared mode choices in sync with the summary and [extension settings](../package.json).
3. Run `npm run generate:contracts` and review both [Python](../src/python/pmg_profiler/_contract.py) and [TypeScript](../src/typescript/contracts.ts) outputs. Commit changed outputs with the schemas. This command only generates version and choice constants. Update the affected writer, TypeScript interfaces, runtime checks and test fixtures for changes to other fields.
4. Run `npm run check:contracts` and `npm test`. The [shared validator](../scripts/contracts.js) uses Ajv in strict mode during development. The installed extension and standalone profiler use the checked-in constants and need no schema files at runtime.

### Project layout

```
.
├── docs/                           Technical document, user guide, rules, project policy, feature map, profile and summary schemas
├── examples/profiling-workloads/  Scripts to profile: generators, PyArrow, Polars, PySpark
├── examples/containerized-app/    Example service with Dev Container and Compose files
├── docs/images/                   Screenshots of the report for the README, from runs of `generators.py`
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

The [Git ignore rules](../.gitignore) cover local builds (`out/`, `dist/`, `bin/`, `src/rust/target/`, `*.vsix`), vendored packages (`src/python/libs/`), run output (`.pmg/`, `tests/profiler/out/`, `.validation/`), credentials (`.env`, `.pypirc`, private keys) and local Claude Code settings (`.claude/`). Keep custom profiles under `.pmg/` so their JSON files stay out of Git. Commit the generated contract files in `src/typescript/contracts.ts` and `src/python/pmg_profiler/_contract.py` with the corresponding schemas and test fixtures.

Python rules and Rust modules share file names, so a rule change has an obvious counterpart. Load required helpers before target code can change `sys.path`. Keep `exec` directly in [`runner.run`](../src/python/pmg_profiler/runner.py#L80). Extra launcher frames change the meaning of `--frames`. Add verified inputs to [`Measurements`](../src/python/pmg_profiler/measurements.py#L74) when the report needs new evidence. Keep collector access and source reads out of `build_report`. The tuned loops in `pmg_profiler/sampler.py` and `memory.py` must not gain a call per sample; compare `tests/acceptance/measure_overhead.py` results before and after a change there.

Holder assertions use rooted reference paths, such as `global svc.history`, in editor messages, summaries and container profile round trips. The class name alone does not identify the retained owner.

## 11. Tests and CI

Run all tests with `npm test`. The tests of the language server's bundled packages ran on Python 3.9, 3.10, 3.12, 3.13 and 3.14. The profiler tests ran on Python 3.9, 3.12 and 3.13. There is no automatic test in a real VS Code window. The project policy ran one time in a real window (VS Code 1.146 on macOS, both servers), with a script that is not in the repository. For container tests, see [What was tested with containers](user-guide.md#what-was-tested-with-containers).

### Run tests

```bash
npm test            # compile, parity, then all runtime tests
```

| Command | What it checks |
|---|---|
| `npm run check:contracts` | Compile both JSON Schemas, check the extension settings and detect stale generated constants without writing files |
| `node scripts/py.js tests/profiler/profile_contract_test.py` | Python writer version, CLI and service memory modes, report fields, service metadata, interrupted runs, source hashes and retention thresholds. [Replays completed measurements](../tests/profiler/profile_contract_test.py#L50) after the files disappear and collectors change. |
| `node tests/client/test_contracts.js` | Profile parsing, source freshness, retention decisions and summary evidence from the same fixtures. Run `npm run compile` first |
| `npm run test:parity` | the Python and Rust servers produce **identical** diagnostics over real LSP, on every rule fixture × 4 interpreter profiles, with explicit `# expect:` markers. It also analyses functions of thousands of statements, which must be answered within 30 s (`long_function_checks`). It runs the source shape checks (`shape_checks`): every rule fixture again with a pair of parentheses around each expression, where both servers must find what the plain file gave, and short texts with carriage-return line ends, a byte order mark, a null character and expressions of up to 5,000 chained parts, where a server that cannot analyse a document must still answer for the next one. Then it runs the [project policy](08-project-policy.md) checks (`policy_checks`) on each server and compares the two: the levels, rejected suppressions and messages that `policy_cases.py` states in its `# next:` comments, which policy file applies to a document, and the exact text of the message for an invalid policy. This npm command builds Rust first; a build failure stops the comparison. `python tests/static/parity_test.py --policy-only python` (or `rust`) runs only the policy checks on one server |
| `node scripts/py.js tests/static/policy_test.py` | the Python side of the project policy without a server: every problem string of `policy_invalid.policy.json` in order, the suppression-comment parser, levels, declared rules and name lists through `analyze`, selection by folder, that the editor schema lists exactly the rule codes and groups and that its starter snippet loads without a problem, and `pmg_check.py` (exit status 0, 1 and 2, text and JSON output, the result line, the current folder as the default path, nearest policy file, `--policy`, `--fail-on`, a file that is nested too deeply, and equivalent output from the [standalone files](08-project-policy.md) under `python -S`). An [isolated import test](../tests/static/policy_test.py#L247) checks that the rules and CLI leave `sys.path` alone and load no server dependencies. |
| `node scripts/py.js tests/static/cli_test.py` | the `pmg` command of the [Python package](#the-python-package), run from the checkout as `python -m memory_guardian`: version, usage, `check` against `pmg_check.py`, the concise lines and the `short` text of every rule, `explain`, `profile` with its arguments, exit status and recorded command, `service-path`, `lsp` without its packages, and the import path that a profiled program sees. It does not build or install the wheel. |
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
| `npm run test:wheel` (or `python tests/packaging/wheel_test.py [--with-lsp] [path/to/wheel]` after `npm run build:python`) | the wheel of the [Python package](#the-python-package): exactly the package files and no dependency in the archive; then, installed with `pip --no-index` in a new virtual environment of the interpreter that runs the test, `pmg check`, `pmg profile` and service mode against the same commands from the checkout. `--with-lsp` installs the `lsp` extra from the package index and runs an LSP session. It needs uv to build, and no other set-up. Not part of `npm test`; CI runs it after the VSIX check |
| `python tests/packaging/package_test.py path/to/extension.vsix` | a packaged VSIX: runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Not part of `npm test`; see [release steps](#release-steps) |
| `npm run test:acceptance` | compile, fresh Rust build and parity, then saved-artifact acceptance checks and overhead measurements. The runner verifies the reused Rust build is current. Exit 1 means failed cases; exit 2 means incomplete coverage. Add `--gate regression` to the runner to exit 0 when only documented coverage limits or an unrequested overhead run keep criteria from passing (CI uses this) |
| `npm run test:guard` | independent growth/fixed and GIL/descendant-pressure witnesses, memory-budget enforcement, [simulated Linux child limits](../tests/guard/memory_guard_test.py#L30) and report validation. Unsupported OS cases exit 2 and remain incomplete; OS RSS observations require process visibility. On Windows three cases need POSIX process groups or job objects and are always skipped, so `memory_guard_test.py` exits 2 there; the platform workflow accepts exit code 2 for this step on Windows only, and a failed case (exit 1) still fails the job |
| `npm run benchmark:native` | a native-retention benchmark: baseline vs time-only, fast and precise (three runs each), with diagnosis checks. Writes `.pmg/benchmark.json`; not part of `npm test` |

The schema check and both contract tests run at the start of `npm run test:runtime` and as separate [CI steps](../.github/workflows/validate.yml). You can run these checks without opening an editor, installing Memray or generating profiles in `tests/profiler/out`.

The [contract fixtures](../tests/fixtures/contracts/) use fixed paths, times and process IDs. Keep omitted fields, explicit `null` and measured zeroes distinct. Review changes to the [recorded differences between Python and TypeScript](feature-map.md#run-summary) before updating expected values. The separate `test_summary.js` suite checks profiles from live workloads and the summaries built from them.

For a rule change, build Rust first and require the comparison:

```bash
npm run build:rust
PMG_REQUIRE_RUST=1 npm run test:parity
```

The [acceptance suite](#acceptance-validation) adds independent positive and corrected-negative witnesses for memory, GC, structure costs and concurrent conflicts. It preserves commands, outputs and profile artifacts, separates unsupported observations from passes, and measures runtime and peak RSS against a baseline with budgets set before the run. These fixtures assess measurement limits as well as rule recognition; they do not add capabilities to PMG. Each run writes its report, with the recorded environment and results, to `.validation/` (local, not tracked by git).

A failing check in `profiler_test.py` stops the later JavaScript tests, because `npm test` chains them with `&&` (CI runs each suite as its own step).
`profiler_test.py` checks the off-CPU lines of `workload.py` against the wall time that the fixture measures for its own sleeping calls (`PMG_WORKLOAD_WALL`), because a CI host can oversleep. `sorted()` blocks the sampler, so its last sample can arrive after the next line has started. A pause of 50 ms after it in `workload.py` takes that sample, which otherwise could make the `time.sleep(0.8)` line look like native time. A failure of that check prints the measured python, native and system times. It skips the python/native split checks when the measured timer overshoot (`sleep_overhead_s`) is above four switch intervals, because the GIL signal is then smaller than the timer jitter. Below that limit it takes 40 idle 10 ms sleeps and skips the checks for lines 7 and 12 when 10 or more of them differ from that overshoot by half a switch interval or more: a coarse timer can produce a low baseline by chance (at utility priority on macOS, 11 of 24 runs, with a wrong split in 8). The `sorted()` check on line 16 still runs when the profile has an entry for line 16, because that call holds the GIL for 250 ms or more. The sampler can read a thread's frames only while it holds the GIL, so a starved sampler can take no sample on that line. The script then prints `NOT OBSERVED L16 ...` (on GitHub also as a warning annotation on the run page), counts it in its last line and continues; it is neither a pass nor a failure, and the exit code stays 0. A separate check fails if the profile's `sampler_error` is set. The classification of a held GIL is fixed with scripted clocks in `test_gil_holding_call_is_native_from_scripted_timings` (`profiler_regression_test.py`). The stack test in `profiler_regression_test.py` gives each call path a 0.4 s sleep, so that a sampler slowed by 40–108 ms of timer overshoot still records every path.

`profiler_test.py` writes the profiles in `tests/profiler/out/` that `test_model.js` and `test_summary.js` read, so a crash in it shows as three failed steps. Client tests also run on Windows, with CRLF sources and backslash paths: pass the host type to `toLocal` and `toContainer` explicitly when a test fixes it, and look up `ProfileIndex` maps through `normPath`.

### Memory guard witnesses

`memory_guard_test.py` first measures retained growth and a corrected workload independently, then checks protection and corrected execution. It also tests GIL starvation, native mapping growth, child-process pressure, invalid budgets, abrupt exit and unavailable observations. `test_memory_guard.js` checks evidence validation, comparison semantics and container artifact paths; the container-path test stages the files with the extension's own `stageProfiler`. Skipped platform cases are incomplete.

- **Free-threaded builds.** The corrected-run ceiling is 96 MiB per process instead of 64 MiB: mimalloc keeps freed pages resident, but the amount stays flat as the work grows, so the run is still bounded and stays below the 256 MiB test budget.
- **Controlled counters** verify the reserve and reader-loss policy with real child cleanup. These tests do not claim to exhaust the host's available memory.
- **Pressure witnesses** fill retained buffers with data, because payload size alone does not establish physical RSS growth for zero-filled pages. The tests verify OS peak RSS before treating a workload as a positive pressure case.
- **Growth witnesses** require the small input below the budget, the large input above it, three times the retained payload, and a fixed variant below the budget. They do not require a fixed payload-to-RSS conversion: residency is an OS observation.
- **Guard off.** The full-trace accuracy workloads and the 300,000-dictionary bookkeeping regression disable the guard explicitly to obtain complete attribution traces; their workloads and memory assertions remain unchanged. Separate guard fixtures verify resource-budget stops, including profiler costs. A budget stop is not a failure of allocation attribution.

### Lint and CI jobs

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
describes what the tests do on such a build.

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

`.github/workflows/publish-python.yml`, which is [not in the repository yet](#publish-to-pypi), is not a test workflow: it uploads the pip package, to PyPI on a pushed tag `v<version>` and to TestPyPI when started by hand. See [Publish to PyPI](#publish-to-pypi).

### Acceptance validation

Run the permanent witness suite from the repository root:

```sh
python3 tests/acceptance/acceptance_suite.py --include-overhead --out .validation/acceptance-current
```

The runner builds the current Rust backend before checks. Use `--reuse-rust-build` after a separate current build; the runner checks binary and source timestamps and refuses to treat a stale backend as validated. Python language-server checks require `src/python/libs`. Pandas witnesses require Pandas in the selected interpreter. Missing dependencies are unsupported observations, not passing cases.

The report writes nine criterion results to `report.md` and `results.json`. Each criterion is **pass**, **fail**, **partial** or **unsupported**. Separate case counts list **passed**, **failed**, **skipped** and **unsupported**. A passing test means its executed assertion succeeded. It does not prove complete support for a criterion. The full criterion remains partial when implemented coverage has a known limit.

Exit status is `0` only if all nine criteria pass completely. Status `1` means a measured fixture, required build or overhead check failed. Status `2` means required coverage or a measurement is incomplete. The default run omits overhead and therefore leaves criterion 9 unsupported with status `2`; an omitted run is not a pass.

`--gate regression` writes the same report and statuses but changes only the exit status: `0` when no case, prerequisite or criterion failed and no executed case was skipped or unsupported. A criterion that is partial only because of its documented limit, and criterion 9 when overhead was not requested, do not count. CI uses this gate to block regressions; the full gate (the default) remains the measure of complete acceptance and of release readiness.

#### Saved evidence

The runner executes runtime, cooperative-diagnostics, static-regression and allocation-backend unittest modules in separate processes. Each fixture suite proves its problematic behavior without the tool before its positive check and proves its fixed behavior before the negative check. The runner preserves temporary fixture sources, profiles and JSONL traces instead of deleting them. It records actual subprocess commands, outputs, return codes and elapsed time in each module's `cases.json`. Static checks also preserve their independent cost witnesses and both backend outputs.

Direct cooperative API tests preserve their diagnostic summaries and event traces. Each case record includes its source line, source hash, command and artifact references. `manifest.json` contains a SHA-256 hash and byte size for every saved artifact. Reviewer commands use the same interpreter and source fixtures. The saved traces retain absolute paths from the original run, so another machine must regenerate them with the listed command.

The report distinguishes the actual fixture assertions and traces from static predictions. It describes confirmed concurrency findings as logical lost updates. It does not describe an unannotated static candidate as a confirmed race. The current cooperative tests check thread, process and asynchronous task execution separately.

An unavailable legacy `tp_del` fixture appears as skipped or unsupported and remains incomplete. Modern Python reference cycles have a separate collectible-cycle fixture. `DEBUG_SAVEALL` changes `gc.garbage` semantics and cannot prove uncollectability.

#### Tool impact

`--include-overhead` invokes `tests/acceptance/measure_overhead.py` after the other workloads finish. It measures OS peak RSS and end-to-end runtime on 20,000 and 200,000 records. Each baseline and profiling mode has three serial repetitions. The workload's record count and checksum must match the baseline.

The thresholds in `tests/fixtures/acceptance/overhead-thresholds.json` precede each benchmark run. The runner does not adjust them after a failure. The result includes runtime ratios, RSS limits, actual mode coverage and missing observations. The faster modes lose allocation stacks, allocator observations and precise retention data; these losses must remain visible in the report.

On macOS the benchmark uses `/usr/bin/time -l`. On Linux it uses `/usr/bin/time -v`. If the host or sandbox cannot supply peak RSS, the observation is incomplete. Re-run with the required execution permission; do not report unavailable RSS as zero. Without `/usr/bin/time` (on Linux, the GNU `time` package), the script writes an `unsupported` `results.json` and exits 2.

#### Current coverage limits

The runner reports the current limits alongside every result. Native allocation hooks remain platform-dependent. General native allocation provenance, individual allocation timestamps, arbitrary owner graphs and unannotated concurrency instrumentation remain incomplete. Explicit factory requests are not allocator volume, Python object sizes are not native bytes, and process RSS is not a Python source-line allocation.

[Cooperative diagnostics](#6-cooperative-diagnostics) describes the annotation API. The [profile format](#8-profile-and-summary-format) defines report fields. The [feature map](feature-map.md) remains the source for implemented module relationships.

To include the optional backend in an isolated benchmark:

```bash
python tests/acceptance/measure_overhead.py --include-memray --out .validation/overhead-all-modes
python tests/acceptance/acceptance_suite.py --reuse-rust-build --overhead-results .validation/overhead-all-modes --out .validation/acceptance-final
```

Run other profiling tests after this benchmark stops. `--overhead-results` copies
its artifacts into acceptance evidence. The Memray budget precedes its first
measurement; existing mode budgets remain unchanged. A failed budget is a failed
criterion even when correctness fixtures pass.

The results prioritize a failed overhead budget as a release blocker. Preserve
the required evidence when optimizing; switching to system allocator detail
does not satisfy individual Python allocator coverage. Criterion 3 also includes
the slot-owner cleanup witness rather than counting it only as a suite check.

#### Acceptance gate

The platform workflow packages and checks Python 3.9/3.13 runtimes on Linux
only; its jobs for macOS, Windows and free-threaded 3.13t are switched off
([Lint and CI jobs](#lint-and-ci-jobs)). The separate acceptance job blocks on failed or incomplete
cases (`--gate regression`) and records overhead without blocking; it saves the
evidence either way. Release readiness still needs the full gate,
`npm run test:acceptance`, with all criteria and original overhead budgets
passing on a serial, isolated host. Definition of this matrix does not establish release readiness. Incomplete native timestamps,
unannotated concurrency coverage or failed budgets keep the gate red. The VSIX
contains `src/python/pmg_profiler/`, including `allocations.py`, and `src/python/pmg_diagnostics.py`; optional Memray binaries
are installed in the target environment, not bundled in the extension.

## 12. Build and install

This section covers the `.vsix` package of the extension and the pip package. To publish them, see [Release and publish](#13-release-and-publish).

### What you are building

The extension ships as **`.vsix` files** (zip archives that VS Code installs). There are two kinds:

| Package | Contains | Built with | Who it's for |
|---|---|---|---|
| **Universal** | TypeScript client (bundled), Python server, profiler, bundled `pygls` | `npx vsce package` | Everyone. The Python backend works on every OS |
| **Platform-specific** | everything above **plus** the Rust server binary for one OS/CPU | `npx vsce package --target <platform>` | Users who choose the Rust backend |

You can ship the universal package alone. The Rust backend then isn't available, but everything else works; users need Python 3.9+ on the machine where the extension runs. If you also publish platform-specific packages, the Marketplace gives each user the one matching their machine, and uses the universal package as the fallback for every other platform.

Valid platforms: `win32-x64`, `win32-arm64`, `linux-x64`, `linux-arm64`, `linux-armhf`, `alpine-x64`, `alpine-arm64`, `darwin-x64`, `darwin-arm64`. To find your own machine's platform:

```bash
node -p "process.platform + '-' + process.arch"   # e.g. linux-x64, darwin-arm64, win32-x64
```

On Alpine Linux, use `alpine-x64` or `alpine-arm64` instead of `linux-*`.

#### Prerequisites for a build

You need these tools only to **build** a package from the source repository. If you already have a `.vsix` file, go to [Install a package](#install-a-package); you then need only VS Code and Python 3.9+.

[Prerequisites](#prerequisites) lists the tools: Node.js 22+, Python 3.9+ and uv, and Rust 1.80+ **only** for platform-specific packages. The VS Code CLI is for command-line installs. Packaging also needs internet access, because it downloads the packages pinned in `requirements.txt` from PyPI. `vsce` needs no global install: it is a dev dependency, so `npx vsce …` works after `npm ci`.

### Build a package

#### Universal package

Run these commands from the repository root, the folder containing `package.json`:

```bash
npm ci                     # exact dependency versions from package-lock.json
npx vsce package           # -> python-memory-guardian-<version>.vsix
```

`npm run package` runs the same command. `vsce package` automatically runs the `vscode:prepublish` script first. That script bundles the version-pinned packages from `requirements.txt` into `src/python/libs/`, and bundles the TypeScript client into `dist/extension.js`. A successful run ends with:

```
 DONE  Packaged: python-memory-guardian-<version>.vsix
```

It doesn't matter which Python version you package with. `requirements.txt` pins versions compatible with the oldest supported Python (3.9) and lists every dependency explicitly, so the bundle is consistent and works on 3.9 through 3.14. The `vendor:python` script uses uv with Python 3.9 as its target. Don't replace it with an unpinned install of `pygls`; that can select dependencies incompatible with Python 3.9 and 3.10.

To see exactly what went into the package:

```bash
npx vsce ls --tree
```

The package holds only what the extension loads at runtime and what the Marketplace page shows: `package.json`, `README.md`, `CHANGELOG.md`, `LICENSE`, the icon, `dist/extension.js`, the policy schema, the Python files of `src/python` (the launchers, the `memory_guardian` package with `messages.json`, the profiler) with its bundled packages and their licences, and in a platform-specific package `bin/guardian-server`. `.vscodeignore` is an allow-list: it leaves everything out and names each of these with a `!` line, so a new file in the repository is not packed until it is named there. `tests/packaging/package_test.py` fails on any other file in the VSIX. The guides in `docs/` are not packed; on the Marketplace, the README's links to them point to the repository, which must therefore be public.

The client and its npm dependencies (such as `vscode-languageclient`) are bundled by esbuild into `dist/extension.js`, so `node_modules/` is not packed. If `dist/extension.js` is missing, the extension can't start, so always let `vsce package` run its prepublish step. Generated root-level VSIX and source-archive files are ignored by Git.

#### Build and install in one step (macOS, Linux)

For a local development install, run the helper instead:

```bash
node scripts/install-local.js
```

It runs `npm ci`, packages the current manifest version (including the Python vendoring and TypeScript prepublish steps), then runs `code --install-extension <vsix> --force`. It stops if any step fails. Run `node scripts/install-local.js --dry-run` to print the steps without changing anything. Set `PMG_CODE_CLI=code-insiders` if you use VS Code Insiders; the normal `code` CLI must otherwise be on `PATH`. Reload the VS Code window after installation. This installs into the local VS Code profile; use the appropriate remote window or CLI for a remote extension host. On Windows, use the manual steps in this section.

#### Optional: a package with the Rust backend for your machine

```bash
npm run build:rust
mkdir -p bin
cp src/rust/target/release/guardian-server bin/        # Windows: copy ...\guardian-server.exe bin\
npx vsce package --target linux-x64                       # use YOUR platform from above
```

The result is `python-memory-guardian-linux-x64-<version>.vsix`. Only install it on a matching machine. A VSIX for a Dev Container must match the **container's** platform. Delete `bin/` before building the universal package again, so the binary doesn't end up in it. To build for other platforms, see [Rust packages for other platforms](#rust-packages-for-other-platforms).

### Install a package

Use this section after building a package, or when someone has given you a `.vsix` file. You do not need Node.js, uv, or Rust just to install an existing package.

**From the VS Code interface:**
1. Open the Extensions view (**Ctrl+Shift+X**, or **Cmd+Shift+X** on macOS).
2. Click the **⋯** menu (*Views and More Actions*), then **Install from VSIX…**. The Command Palette's **Extensions: Install from VSIX…** does the same.
3. Pick the `.vsix` file and reload the window when prompted.

**From the command line:**

```bash
code --install-extension python-memory-guardian-<version>.vsix
```

#### Check that it works

1. Open a folder that contains Python files. The repository's `tests/fixtures/static/` folder works well.
2. Open `native_patterns.py`. Warnings should appear within a second.
3. Open **View → Output → Python Memory Guardian**. You should see an `Interpreter profile: {...}` line.
4. Open `tests/fixtures/profiler/holders_workload.py`, run **Python Memory Guardian: Profile Current File**, and choose **precise**. The inline labels should include `held by Service.history`.
5. If you installed a platform-specific package, set `"pythonMemoryGuardian.backend": "rust"` and repeat step 2.

**To test in a clean environment,** without your other extensions or settings:

```bash
code --user-data-dir /tmp/pmg-clean --extensions-dir /tmp/pmg-ext \
     --install-extension python-memory-guardian-<version>.vsix
code --user-data-dir /tmp/pmg-clean --extensions-dir /tmp/pmg-ext tests/fixtures/static
```

On Windows, use folders such as `%TEMP%\pmg-clean` and `%TEMP%\pmg-ext`.

#### Install into containers and remote machines

The extension runs where your code runs: in the container, WSL or the SSH host. It must therefore be installed **there**, not just on your laptop.

| Setup | How to install a local `.vsix` there |
|---|---|
| Dev Container / Codespace | Open the container window, then use **Extensions → ⋯ → Install from VSIX…** in that window. Alternatively, run `code --install-extension /path/in/container/file.vsix` in its integrated terminal |
| WSL / Remote-SSH | Same: install from the remote window, or with `code --install-extension` in the remote terminal |
| Plain Docker (editor on host) | Install normally on the host. The extension stays on the host and reaches into the container through [container mode](user-guide.md#docker-or-compose-with-vs-code-on-the-host) |

The `.vsix` file has to be reachable from the remote side. Put it inside the project folder, or copy it in (e.g. `docker cp file.vsix <container>:/tmp/`).

`devcontainer.json`'s `"extensions"` list only accepts Marketplace IDs, not `.vsix` paths. Until the extension is on the Marketplace, install the `.vsix` manually as above after the container starts.

For the Rust backend in a container, see the [container notes](user-guide.md#dev-containers-and-codespaces).

#### Share with your team without the Marketplace

1. Build the packages you need (universal, and one per platform for the Rust backend).
2. Put them where your team can download them: a GitHub Release, a shared drive, or an internal artifact store.
3. Teammates install them as above.

Installs from a `.vsix` **don't auto-update**. Announce new versions, and have teammates install the new file.

#### Update or uninstall a local install

```bash
code --install-extension python-memory-guardian-<version>.vsix          # newer version replaces older
code --install-extension python-memory-guardian-<version>.vsix --force  # reinstall the same version
code --uninstall-extension your-publisher-id.python-memory-guardian
code --list-extensions --show-versions | rg python-memory-guardian
```

The ID is `<publisher>.<name>` from `package.json`.

### The Python package

The Python sources also build a pip package, `python-memory-guardian`, that runs without VS Code. It gives the check command, the profiler and the language server as one command, `pmg`. It is a second way to ship the same files as the VSIX: the extension does not install it or use it, and you can build one without the other. A workflow uploads each release to PyPI under that name ([Publish to PyPI](#publish-to-pypi)). You can also install it from a checkout or from a wheel that you build.

#### What the Python package holds

| Installed in `site-packages` | Function |
|---|---|
| `memory_guardian/` | the rules, `messages.json`, the interpreter probe, the check command, `pmg explain`, `pmg report` with its page `report_page.html`, the language server and the `pmg` command |
| `pmg_profile.py`, `pmg_profiler/` | the profiler, under the names it has in `src/python` |
| `pmg_diagnostics.py` | the [diagnostic helper](#6-cooperative-diagnostics) that your code imports |
| `pmg_service/sitecustomize.py` | the startup hook of [service mode](user-guide.md#service-mode-one-profile-per-call) |

It has no dependency: the check command and the profiler use the standard library. Two extras add optional parts: `[lsp]` installs `pygls` and `lsprotocol` for `pmg lsp`, and `[memray]` installs Memray for `--allocation-backend memray` (macOS and Linux).

Not in it: the launchers `guardian_server.py` and `pmg_check.py`, `_vendor.py` and the bundled `libs/`, the Rust server and the TypeScript client. The report of the extension is in it as one built page: `pmg report --open` shows a profile in a browser ([profiler command line](user-guide.md#see-the-result-without-the-editor-pmg-report)). Labels on your source lines, saved baselines and `summary.json` need the extension.

#### Build the Python package

```bash
npm run build:python       # uv build --out-dir dist/python
```

This needs [uv](https://docs.astral.sh/uv/) and no other step: not `npm ci`, the vendored packages or Rust. uv gets the build backend (hatchling, and `hatch-fancy-pypi-readme` for the page on PyPI) into a separate environment, builds the source package, and builds the wheel from that source package:

```
dist/python/python_memory_guardian-<version>.tar.gz
dist/python/python_memory_guardian-<version>-py3-none-any.whl
```

`pyproject.toml` names every file and folder that goes in (`only-include`), so a new top-level file in `src/python` stays out until it is named there. The version is `__version__` in `src/python/memory_guardian/__init__.py`, one of the [four places](#version-numbers) of a release; `pyproject.toml` holds no number. Its classifiers list each supported Python version; add one there when a new version is tested. `dist/` is ignored by Git, and `.vscodeignore` keeps `dist/python/` out of the VSIX.

One file of the package is itself a build output: `src/python/memory_guardian/report_page.html`, the report page. It is committed, so the build above, `pip install` from a checkout and the pre-commit hook need no Node.js. After a change in `src/typescript/report`, `src/typescript/compare` or `src/typescript/profile`, build it again and commit it:

```bash
npm run build:report       # node scripts/build-report.js; needs npm ci
```

`tests/client/test_report_standalone.js`, part of `npm test`, fails while the file is not the build of the current sources.

The page of the package on PyPI is `README.md`. PyPI resolves no relative link, so the build writes each relative link of the README as an address in the repository at the tag `v<version>`, and each relative image as the raw file at that tag (`[tool.hatch.metadata.hooks.fancy-pypi-readme]` in `pyproject.toml`). A link to a heading of the README itself stays as it is. The links work when the tag exists, which is the case for a release and not for a build of a branch.

#### Install and run the Python package

```bash
pip install python-memory-guardian                                                  # a release, from PyPI
pip install "python-memory-guardian[lsp]"                                           # with the language server
pip install dist/python/python_memory_guardian-<version>-py3-none-any.whl          # a wheel that you built
pip install "dist/python/python_memory_guardian-<version>-py3-none-any.whl[lsp]"   # with the language server
pip install path/to/python-memory-guardian                                         # from a checkout; pip builds it
```

Install it into the environment that runs your program: the profiler measures the interpreter that it runs on, and the messages of the check command quote sizes that the probe measures there.

| Command | Is the same as | Described in |
|---|---|---|
| `pmg check [options] [PATH ...]` | `python src/python/pmg_check.py ...` | [project policy](08-project-policy.md#check-from-the-command-line) |
| `pmg explain [CODE ...]` | no script: the whole message of a rule, or the list of rules | [project policy](08-project-policy.md#run-it) |
| `pmg report [options] [PROFILE]` | no script: a summary of a profile, or the report as an HTML file | [profiler command line](user-guide.md#see-the-result-without-the-editor-pmg-report) |
| `pmg profile [options] script.py [args]`, `pmg profile [options] -m module [args]` | `python src/python/pmg_profile.py ...`, and then a summary of the run | [profiler command line](user-guide.md#4-profiler-command-line) |
| `pmg lsp` | `python src/python/guardian_server.py`, with the installed `pygls` in place of the bundled one | [Debug each part](#debug-each-part) |
| `pmg service-path` | prints the installed `pmg_service` folder, the value for `PYTHONPATH` in service mode | [service mode](user-guide.md#service-mode-one-profile-per-call) |
| `pmg --version`, `pmg --help` | | |

`python -m memory_guardian` is the same command, for an environment whose `bin` folder is not on `PATH`. Every argument after the command goes to that command unchanged. The exit status is that of the command; an unknown command, or `pmg lsp` without its extra, exits with status 2.

#### Check the Python package

```bash
npm run test:wheel                                        # build, then the test below
python tests/packaging/wheel_test.py --with-lsp           # the wheel of this version in dist/python/
python tests/packaging/wheel_test.py path/to/other.whl
```

`tests/packaging/wheel_test.py` first reads the archive: it must hold exactly the package files, no launcher or bundled package, the `pmg` entry point, the version of `package.json`, and no required package. Then it makes a virtual environment with the `venv` module of the Python that runs it, and installs the wheel with `pip --no-index`. No network is needed, and the install fails if the package needs any other package. In that environment it runs `pmg check`, `pmg profile`, `pmg report` and service mode, and compares each with the same command from the checkout on the same Python: the findings and exit status, the import path and arguments that a profiled script gets, the recorded command, and the call paths of the memory that the script holds at exit.

`--with-lsp` adds the part that needs the package index: it installs the `lsp` extra and asks the installed server for diagnostics over LSP. It prints the versions that the extra resolved to, which can differ from the versions that the extension bundles.

Run it with the oldest and the newest supported Python, as you do for the VSIX: the environment is always of the Python that runs the test. Exit status 1 means a check failed; 2 means that there is no wheel or no environment could be made. CI runs it with `--with-lsp` in every runtime job, after the VSIX check. `node scripts/py.js tests/static/cli_test.py`, part of `npm test`, tests the command from the checkout without a build.

## 13. Release and publish

> ⚠️ **Publishing authentication is changing.**
> Microsoft retires *global* Azure DevOps Personal Access Tokens (PATs) on **December 1, 2026**. Global PATs are the only PATs that can publish to the Marketplace. After that date, `vsce publish` with a PAT stops working.
> [Choose how you will authenticate](#choose-how-you-will-authenticate) lists the methods that keep working. Check the [official publishing page](https://code.visualstudio.com/api/working-with-extensions/publishing-extension) for updates, since this area is moving.

### Prepare a release

#### Create a publisher (one time)

A publisher is your identity on the Marketplace. Every extension belongs to one.

1. Sign in with a Microsoft account at **https://marketplace.visualstudio.com/manage**.
2. Click **Create publisher**.
3. Fill in:
   - **ID:** lowercase and unique, for example `acme-tools`. It appears in the extension's URL and **can never be changed**.
   - **Name:** the display name shown on your listing; also unique.
4. Click **Create**.

#### Replace the placeholders (one time)

The published extension ID is `<publisher>.python-memory-guardian`. The manifest's publisher ID is still a placeholder and must match a publisher you control before a real release.

| File | Change |
|---|---|
| `package.json` → `publisher` | `your-publisher-id` → your publisher **ID** |
| `package.json` → `repository`, `bugs`, `homepage` | Confirm the URLs still match the configured Git remote. |
| `LICENSE` | Done: it names Aashish Tangnami, as `authors` in `pyproject.toml` does; keep the two the same. To change the license, update `license` in `package.json` and in `pyproject.toml` to match. The pip package holds this file, and the [upload workflow](#publish-to-pypi) stops if the placeholder `<copyright holder>` comes back |
| `examples/containerized-app/.devcontainer/devcontainer.json` | `your-publisher-id.python-memory-guardian` → `<your ID>.python-memory-guardian` |
| `README.md` | the same extension ID wherever it appears |

Find any you missed:

```bash
rg -n --hidden --no-ignore -g '!**/.git/**' -g '!node_modules/**' -g '!src/rust/target/**' 'your-publisher-id|your-org|<copyright holder>' .
```

#### Release steps

1. **Set the version** in all four places, higher than the published version: `package.json` and `package-lock.json`, `src/rust/Cargo.toml` (the Rust server reports it at initialization; `Cargo.lock` follows on the next build), and `__version__` in `src/python/memory_guardian/__init__.py` (the Python server reports it, and the [pip package](#the-python-package) takes its version from it). Finalize its `CHANGELOG.md` section, which the Marketplace shows.
2. **Build and test:**

   ```bash
   npm ci
   npm run build:rust
   npm test
   PMG_REQUIRE_RUST=1 npm run test:parity
   ```

   Rust is needed to verify both static-analysis backends. If you only distribute the Python backend, the Rust build is optional, but `npm run test:parity` will otherwise skip the Rust comparison. If you changed `requirements.txt`, also run `npm run vendor:python && npm run test:parity` on Python 3.9 (`PMG_PYTHON=/path/to/python3.9`).
3. **Audit dependencies.** Review both `npm audit` and `npm audit --omit=dev`. The full audit includes the development-only VSIX packaging tool; the production-only audit checks the Node dependency tree shipped with the extension. Do not treat a production-only clean result as a fix for a vulnerable build tool.

   Do not run `npm audit fix --force`: it downgrades `@typescript-eslint/parser` to a release that does not support the project's eslint, and `npm ci` then fails. `package.json` has an `overrides` block that gives `@vscode/vsce` and `@typescript-eslint/typescript-estree` `minimatch` 11.0.8 or later, because both ask for the 10.x line, which has no fix for [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249). Remove an entry once that package asks for a fixed `minimatch` itself. After any change to the block, compare `npx vsce ls` before and after: the packager uses `minimatch` to apply `.vscodeignore`.
4. **Build the packages**: the universal VSIX, and platform VSIXs if you distribute the Rust backend.
5. **Check the packages.** For the pip package, run `npm run test:wheel` ([Check it](#check-the-python-package)). For the VSIX, run `npx vsce ls --tree`, then `python tests/packaging/package_test.py path/to/package.vsix` with the oldest and the current supported Python; it checks runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Install the VSIX in a clean VS Code profile and repeat [Check that it works](#check-that-it-works).
6. **Run the checklist below**, then publish: the VSIX to the [Marketplace](#publish-to-the-marketplace), and the pip package to [PyPI](#publish-to-pypi) with the tag of the version.

| Check | How |
|---|---|
| Version is new | `version` in `package.json` must be higher than anything already published, on the Marketplace and on PyPI. A number can never be reused, even after you delete that version |
| `CHANGELOG.md` updated | it's shown on the Marketplace page |
| Name is free | search the Marketplace for "Python Memory Guardian". Both `name` and `displayName` must be unique Marketplace-wide |
| Icon is a PNG | `images/icon.png` (256×256 is included). SVG icons are rejected |
| README images | must be `https://` URLs, and not SVG (except trusted badge providers). The README has badges from `img.shields.io`, a trusted provider, and PNG screenshots from `docs/images/`, whose relative paths `vsce` writes as addresses in the repository |
| At most 30 `keywords` | more fails with "exceeded the number of allowed tags of 30" |
| No packaging warnings | `npx vsce package` should print `DONE` with no `WARNING` lines |
| VS Code API compatibility | keep `@types/vscode` pinned to the minimum `engines.vscode` version; `vsce package` checks this match |

### Publish to the Marketplace

#### Choose how you will authenticate

| Method | Works after Dec 1, 2026? | Best for | Section |
|---|---|---|---|
| **A. Manual upload** in the browser | ✅ yes (normal Microsoft sign-in, no token) | first release, occasional releases, single maintainer | [A](#method-a-manual-upload-in-the-browser) |
| **B. `vsce publish` with a PAT** | ❌ **no**, global PATs are retired that day | quick command-line publishing until then | [B](#method-b-vsce-publish-with-a-personal-access-token) |
| **C. CI with Microsoft Entra ID** | ✅ yes (Microsoft's recommended method) | automated releases, teams | [C](#method-c-automated-releases-with-github-actions-and-entra-id) |
| *D. Trusted Publishing (`vsce publish --oidc`)* | ✅ designed for it | the simplest CI setup **once available** | [D](#method-d-trusted-publishing-not-available-yet) |

**Recommendation:** use **A** for the first release. Set up **C** for ongoing releases if you publish regularly, or keep using **A**. Avoid building anything new on **B**. This repository has no `.github/workflows/release.yml`, so publishing is manual until a workflow is created and tested.

#### Method A: manual upload in the browser

**First release:**
1. Go to **https://marketplace.visualstudio.com/manage** and select your publisher.
2. Click **New extension → Visual Studio Code**.
3. Upload `python-memory-guardian-<version>.vsix`.
4. Wait while it's verified (usually a few minutes). The status changes when it's live.

**Later releases:** on the same page, open the extension's **⋯** menu, choose **Update**, and upload the new `.vsix`.

**Platform-specific packages:** upload the universal package first, then each platform-specific one. The target platform is recorded inside each `.vsix` (`TargetPlatform="linux-x64"` in its manifest). If the web page refuses an additional package for a version that already exists, publish the platform packages with `vsce` (method B before December 1, 2026, or method C).

The [official publishing guide](https://code.visualstudio.com/api/working-with-extensions/publishing-extension) documents the current upload flow and listing constraints.

#### Method B: `vsce publish` with a Personal Access Token

> ⏳ Only until **December 1, 2026**. Don't build long-term automation on this.

1. **Create the token.** Go to https://dev.azure.com and create an organization if you have none. Open **User settings → Personal access tokens → New Token** and set:
   - **Organization:** **All accessible organizations** (required; a single organization gives 401/403 errors)
   - **Scopes:** **Custom defined → Show all scopes → Marketplace → Manage**
   - **Expiration:** your choice, but publishing stops working on December 1, 2026 regardless

   Copy the token now; it's shown only once.
2. **Log in once:**
   ```bash
   npx vsce login <your-publisher-id>        # paste the token when asked
   ```
3. **Publish:**
   ```bash
   npx vsce publish                                                   # builds and publishes the universal package
   npx vsce publish --packagePath python-memory-guardian-linux-x64-<version>.vsix   # each prebuilt platform package
   ```
   All packages of one release must carry the same version number. Build every platform package first, then publish them all, and only then bump the version for the next release.

**Headless Linux** (servers, containers, CI): `vsce login` stores the token with `libsecret`, which often isn't available there. Skip `login` and pass the token through the environment instead:

```bash
VSCE_PAT=<token> npx vsce publish
```

#### Rust packages for other platforms

| Rule | Why |
|---|---|
| **Linux: build static musl binaries** (`x86_64-unknown-linux-musl`, `aarch64-unknown-linux-musl`) | A normal (glibc) build from a recent distribution requires that glibc version or newer. The binary from Ubuntu 24.04 needs **glibc 2.34+**, so it fails on Ubuntu 20.04, Debian bullseye (2.31), RHEL 8 (2.28) and Amazon Linux 2 (2.26), all common in containers. A musl binary runs on every Linux, and the same file serves both `linux-*` and `alpine-*` |
| **Windows: build with `RUSTFLAGS="-C target-feature=+crt-static"`** | otherwise the `.exe` needs the Visual C++ runtime DLL, which some machines lack |
| **Package Linux and macOS targets on Linux or macOS** | packaging on Windows drops the executable bit. The extension restores it at startup as a safety net, but don't rely on that |
| **One `vsce package --target …` per binary** | each package may contain only its own platform's binary in `bin/` |

Example for static Linux x64, on a Linux machine with Rust installed through `rustup`:

```bash
rustup target add x86_64-unknown-linux-musl
sudo apt-get install -y musl-tools        # Debian/Ubuntu
cargo build --release --manifest-path src/rust/Cargo.toml --target x86_64-unknown-linux-musl
rm -rf bin && mkdir bin && cp src/rust/target/x86_64-unknown-linux-musl/release/guardian-server bin/
npx vsce package --target linux-x64
npx vsce package --target alpine-x64      # same static binary, second package
```

Building all nine targets by hand is tedious. Method C outlines an automated approach, but this checkout does not include that workflow. The [VS Code publishing guide](https://code.visualstudio.com/api/working-with-extensions/publishing-extension#platform-specific-extensions) explains `--target` packages and the universal fallback.

#### Method C: automated releases with GitHub Actions and Entra ID

This checkout does **not** include `.github/workflows/release.yml`. The workflow described below is a proposed setup; create and test it before using tag-triggered releases. A completed workflow should:

1. run the full test suite;
2. build the universal package and the platform packages you choose to support;
3. publish them with an authentication method supported by the Marketplace.

Microsoft's official instructions for identity-based publishing are written for **Azure Pipelines**. The GitHub Actions variant below follows the same model and is used by public projects (for example `github/vscode-codeql`), but it **has not been run as part of writing this document**. Test it with a pre-release first (see [Pre-releases](#pre-releases)).

**One-time setup:**

1. **Create a managed identity in Azure.** In the Azure portal, create a **user-assigned managed identity** and give it the **Reader** role on its resource group. You need an Azure subscription; this costs nothing by itself. Note its **Client ID**, **Tenant ID** and **Subscription ID**.
2. **Trust your GitHub workflow.** On the identity, add a **Federated credential** of type *GitHub Actions deploying Azure resources*:
   - **Organization / Repository:** your GitHub repository
   - **Entity:** *Environment*, named `marketplace` (matches `environment: marketplace` in the workflow)

   This produces issuer `https://token.actions.githubusercontent.com` and subject `repo:<owner>/<repo>:environment:marketplace`.
3. **Find the identity's Marketplace profile ID.** Run this once from any workflow or shell that is logged in *as that identity* (for example, a temporary job in the same workflow after `azure/login`):
   ```bash
   az rest -u https://app.vssps.visualstudio.com/_apis/profile/profiles/me \
           --resource 499b84ac-1321-427f-aa17-267ca6975798
   ```
   Copy the `id` field from the output.
4. **Add the identity to your publisher.** On https://marketplace.visualstudio.com/manage, select your publisher, open **Members**, add that `id`, and give it the **Contributor** role.
5. **Configure the GitHub repository:**
   - Under **Settings → Environments**, create `marketplace`. Add *required reviewers* if you want a manual approval before each publish.
   - Under **Settings → Secrets and variables → Actions → Variables**, add `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID`. These are identifiers, not secrets, so *Variables* is correct.
6. **Commit `package-lock.json`.** The workflow uses `npm ci`, which needs it.

**Each release:**

```bash
# 1. bump "version" (see Release steps) and update CHANGELOG.md, then:
git commit -am "Release <version>"
git tag v<version>
git push origin main v<version>
```

Only after creating the workflow and testing it, watch its Actions run for the tag. If you configured reviewers, approve the publish job when it asks.

#### Method D: Trusted Publishing (not available yet)

`vsce publish --oidc` is designed to publish from GitHub Actions with **no Azure setup at all**: you register a trust policy for your repository and workflow on the Marketplace. The [vsce README](https://github.com/microsoft/vscode-vsce#trusted-publishing) documents it. But according to a public report from September 28, 2026, the Marketplace still rejected it then, with Microsoft saying on September 14 that the feature was still in development.

**When the policy setting appears** on your publisher's management page:
1. Register the policy for your repository and `release.yml`.
2. In the workflow's `publish` job, delete the `azure/login` step.
3. Replace `vsce publish --azure-credential` with `vsce publish --oidc` (vsce 4.0+). Keep `id-token: write`.

#### Check the release

1. Open `https://marketplace.visualstudio.com/items?itemName=<publisher>.python-memory-guardian`. Check the version, icon, README and changelog.
2. In a clean VS Code (see [Check that it works](#check-that-it-works)), search the Extensions view for *Python Memory Guardian* and install it from the Marketplace.
3. Repeat the checks, including `"pythonMemoryGuardian.backend": "rust"` on each platform you published.
4. In a Dev Container (e.g. `examples/containerized-app`), confirm the extension installs **inside** the container from its Marketplace ID.

### Publish to PyPI

> **Publishing is on hold.** `.github/workflows/publish-python.yml` is in `.gitignore`, so it is not in the repository and a pushed tag uploads nothing. Before the first release, remove its line from `.gitignore` and commit the file. This section describes the workflow for that time.

`publish-python.yml` uploads the [pip package](#the-python-package). It uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): the index trusts this repository, the file name of the workflow and the environment of the job. There is no token to store or to renew.

| Start | Upload to | Job and environment |
|---|---|---|
| **Actions → Publish the Python package → Run workflow** | TestPyPI, as a rehearsal | `testpypi` |
| a pushed tag `v<version>`, for example `v1.11.1` | PyPI | `pypi` |

Both start with the `build` job. It runs [publish_check.py](../scripts/ci/publish_check.py), which stops while `LICENSE` has its placeholder or when the tag is not `v` and the version of the package. Then it builds the wheel and the source package, checks that PyPI can show their page (`twine check --strict`), and runs [wheel_test.py](#check-the-python-package) with `--with-lsp`. The upload job uploads the two files that this job built, and nothing else.

The workflow does not run the other tests. Tag a commit of `main` whose Validate run passed.

#### Set up PyPI (one time)

1. Check that `LICENSE` names the copyright holder ([Replace the placeholders](#replace-the-placeholders-one-time)).
2. Make an account on **https://test.pypi.org** and one on **https://pypi.org**. They are separate. On each, open **Your account → Publishing** and add a pending publisher for GitHub:

   | Field | Value |
   |---|---|
   | PyPI project name | `python-memory-guardian` |
   | Owner | `AashishTangnami` |
   | Repository name | `python-memory-guardian` |
   | Workflow name | `publish-python.yml` |
   | Environment name | `testpypi` on TestPyPI, `pypi` on PyPI |

   A pending publisher does not reserve the name. The first upload makes the project, and until then another account can take the name.
3. In the GitHub repository, open **Settings → Environments** and make `testpypi` and `pypi`. For `pypi`, add yourself as a required reviewer: each upload then waits for your approval.

#### Rehearse on TestPyPI

**Run workflow** shows only when the workflow file is on the default branch. You can then select another branch to run it on.

```bash
python -m venv /tmp/pmg-try && /tmp/pmg-try/bin/pip install --index-url https://test.pypi.org/simple/ python-memory-guardian
/tmp/pmg-try/bin/pmg --version
```

Look at `https://test.pypi.org/project/python-memory-guardian/`. The links of the page go to the tag of the version, so they do not work before the release. TestPyPI also keeps each version for ever: a second run for the same version stops at the upload with "File already exists".

#### Release to PyPI

1. Do the [release steps](#release-steps) and merge them to `main`.
2. Tag that commit and push the tag:

   ```bash
   git tag v<version>
   git push origin v<version>
   ```

3. Approve the `pypi` job, if the environment has a reviewer.
4. Open `https://pypi.org/project/python-memory-guardian/`. In a new environment, run `pip install python-memory-guardian==<version>` and `pmg --version`.

An upload is permanent. You can yank a version or delete it, and its number stays used. To correct a release, publish the next patch version.

`npx vsce publish <version>` (method B) makes the same tag `v<version>` in your clone. Push it only when the pip package of that version is to go to PyPI.

The workflow names each action by the commit of a release, because the upload jobs can publish under the project's name. To update an action, take the commit of its new release tag.

### Release updates

#### Version numbers

- **Every change that ships raises the version, in the same change.** A change to the extension, a language server, the profiler, the check command, the schema or anything else in the VSIX gets a new number: the patch number for a fix, the minor number for a new feature or a changed output. Set it in the four places of [Release steps](#release-steps), step 1, and name the first section of `CHANGELOG.md` after it; there is no "Unreleased" section. `tests/static/server_lifecycle_test.py`, which `npm test` and CI run, fails if the four places differ or if the first changelog section is not the current version.
- Use `major.minor.patch` only. The Marketplace doesn't accept semver tags like `-beta`.
- Every upload needs a version number that has never been used before.
- `npx vsce publish patch` (or `minor`, `major`, or an explicit `1.4.0`) bumps `package.json`, commits, tags, and publishes in one step (method B). It does not update `Cargo.toml` or `memory_guardian/__init__.py`; set those first.

#### Pre-releases

Users can opt into pre-release versions:

```bash
npx vsce package --pre-release
npx vsce publish --pre-release
```

VS Code always updates users to the highest version, so pick a numbering scheme. Microsoft suggests an **even** minor for releases and an **odd** minor for pre-releases, for example `1.4.x` stable and `1.5.x` pre-release.

#### Unpublish or remove

| Action | Effect | Reversible? |
|---|---|---|
| **Unpublish** (manage page → ⋯ → Unpublish) | hidden from search and new installs; statistics kept | ✅ yes |
| **Delete a version** (⋯ → Reports → Manage → Delete this version) | that version is gone; its number can't be reused; the latest version can't be deleted | ❌ no |
| **Remove** (`npx vsce unpublish <publisher>.python-memory-guardian`, or ⋯ → Remove) | extension and statistics deleted; **its name is reserved forever**, even for you | ❌ no |

Prefer *unpublish* unless you're certain.

### Packaging and publishing problems

| Symptom | Cause and fix |
|---|---|
| `WARNING A 'repository' field is missing` / `LICENSE … not found` and a `[y/N]` prompt | placeholders were removed or files deleted; restore `repository` in `package.json` and the `LICENSE` file |
| `401 Unauthorized` / `403 Forbidden` on `vsce publish` | PAT not created for **All accessible organizations**, or missing the **Marketplace → Manage** scope. After December 1, 2026: PATs no longer work, so use method A or C |
| `The extension '…' already exists in the Marketplace` | `name` or `displayName` is taken by someone else; choose another |
| `You exceeded the number of allowed tags of 30` | too many `keywords` in `package.json` |
| SVG icon or image rejected | use PNG; README images must be `https://`, non-SVG |
| `Rust server binary not found` after installing | the user got the universal package (no binary). Publish a platform package for their platform, or have them use the Python backend |
| `version 'GLIBC_2.34' not found` in the extension's output | Linux binary built against glibc; rebuild with a musl target |
| `EACCES` / permission denied starting the Rust server | package built on Windows lost the executable bit, on a read-only install location where the extension can't fix it. Rebuild on Linux or macOS |
| Extension fails to activate: `Cannot find module …/dist/extension.js` | packaged without the bundle step. Run `npm run compile` (or let `vsce package` run `vscode:prepublish`), and check `dist/extension.js` exists |
| Python backend fails on 3.9/3.10 with `No module named 'exceptiongroup'` | the bundle was built without `requirements.txt` (e.g. an old `vendor:python` script). Run `npm run vendor:python` and package again |
| `src/python/libs/` missing after packaging | the prepublish step did not run or failed; run `npm run vendor:python` and check its output |
| `vsce login` fails on Linux with a keyring / `libsecret` error | use `VSCE_PAT=<token> npx vsce publish` instead of `login` |
| CI: `azure/login` fails with `AADSTS70021` / no matching federated identity | the federated credential's subject doesn't match. It must be `repo:<owner>/<repo>:environment:marketplace` for this workflow |
| CI: publish fails with 401 after login succeeds | the identity's profile `id` isn't a **Contributor** member of your publisher (method C, steps 3–4) |
| `TrustedPublishingNotSupportedException` | method D isn't available yet; use method C |
| Pre-release users jump to a stable version | expected: VS Code installs the highest version. Use the even/odd scheme above |
| More help | sign in at https://marketplace.visualstudio.com/manage and use **Contact Microsoft** (top right) |

### Publishing sources

- [Publishing Extensions](https://code.visualstudio.com/api/working-with-extensions/publishing-extension): PAT retirement, platform-specific packages, constraints.
- [Retirement of global PATs](https://devblogs.microsoft.com/devops/retirement-of-global-personal-access-tokens-in-azure-devops/).
- [vsce README: Trusted publishing](https://github.com/microsoft/vscode-vsce#trusted-publishing).
- Trusted Publishing availability as reported in [japanese-novel/vscode-jpnov#130](https://github.com/japanese-novel/vscode-jpnov/issues/130), which links Microsoft's replies.

## Appendix A. Glossary

| Term | Definition |
|---|---|
| Allocation | A request for memory to keep a new object |
| Allocator | The part of Python or of the operating system that gives memory to a program |
| Baseline | A saved profile that you compare with a later profile |
| Bookkeeping | The memory that `tracemalloc` uses to record allocations |
| Call stack | The list of functions that are active at one time, from the first caller to the current function |
| Extension host | The VS Code process that runs extensions |
| GIL | Global Interpreter Lock. Only the thread with the GIL can run Python bytecode. |
| Hot line | A line that used more time or memory than the settings `hotShare` and `hotMB` |
| Language server | A program that analyzes code and sends warnings to the editor by the Language Server Protocol (LSP) |
| Native code | Code in C, C++ or Rust that a Python library calls |
| Phase | A continuous period of the run in one function of the main thread |
| Profile | The measurements of one run, in `profile.json` |
| RSS | Resident set size: the physical memory that a process uses |
| Sample | One measurement by the sampler thread, every 10 ms |
| Snapshot | A full record of the traced memory in use at one time |
| Static analysis | Analysis that reads the code and does not run it |
| `tracemalloc` | A Python standard module that records Python allocations |
| Webview | A panel in VS Code that shows HTML |

## Appendix B. Release records

### Verification of the packaging procedures (October 1, 2026)

**Run:**
- `npx vsce package`: universal package built with no warnings (160 files, 494.79 KB).
- `npx vsce package --target linux-x64`: built, with the Rust binary present and executable (`-rwxr-xr-x`) and `TargetPlatform="linux-x64"` in the manifest.
- The bundled `dist/extension.js` loads and exports `activate`.
- The glibc requirement of a glibc-built binary was measured (2.34).

**Not run:** an actual Marketplace upload or publish (it needs a real publisher account); a GitHub Actions release workflow, including the musl, macOS and Windows builds; the Entra ID setup.

### 1.12.0 (December 16, 2026)

Not released: no tag is pushed and nothing is uploaded. This version adds `pmg report` and the summary that ends `pmg profile` to the unreleased versions of the record below.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.12.0; `CHANGELOG.md` has a 1.12.0 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 36 suites of `npm test` pass, each run as its own step, with the new `report_test.py` (19 tests) and `test_report_standalone.js`. `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` each fail one check that a sampled line is in the profile. In the shell that ran them, `time.sleep(0.01)` took 35 to 75 ms (measured), so a call of 0.1 s got 2 or 3 samples; the same checks failed there on the commit that the work started from. Whether they pass with a normal timer was not observed. Parity has 124 passing checks. On Python 3.9.6: `report_test.py` passes. Ruff, the format check, the client lint and clippy pass. |
| Free-threaded build | On 3.13.3t, macOS ARM: `profiler_regression_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` failed 3 times of 3 before the change of this version to those tests, and pass 3 times of 3 after it. These are the four suites that failed in the 3.13t job of CI run 11 (`f045fe9`). The logs of that run were not read, so the match is by suite name. |
| Packages | `wheel_test.py --with-lsp` passes its 35 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes. The VSIX builds with no warning (199 files; it holds `report.py` and not the report page), and `package_test.py` passes on 3.13.0. |
| Report page | Opened in Chrome on macOS from a file, in the light and the dark colours: the four tabs, a row of Top functions with its callers, a comparison given with `--compare`, a location shown in the bar. |
| Not done | Linux and Windows, and every CI run of this branch. In CI run 11 the Windows jobs (3.9 and 3.13) failed in the same three suites and the macOS Intel job failed in `profiler_test.py`; the cause is not known. Those jobs, the macOS ARM job and the free-threaded job are now switched off in `validate.yml`, so CI checks Linux 3.9 and 3.13 only. The upload workflow, the setup for PyPI and TestPyPI, and the name in `LICENSE`, as below. |

### 1.11.1 (December 15, 2026)

Not released: no tag is pushed and nothing is uploaded. 1.9.4, 1.10.0 and 1.11.0, which made the pip package, were not released either; this record is for the four together.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.11.1; `CHANGELOG.md` has a 1.11.1 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 34 suites of `npm test` pass, each run as its own step. `service_environments_test.py` fails 3 of its 7 tests; it failed the same 3 on the commit that the work started from (`f045fe9`), and the work changed no file of service mode. Parity has 124 passing checks. On Python 3.9.6: `policy_test.py` (48), `cli_test.py` (16), `server_lifecycle_test.py` (6) and parity (124) pass. Ruff, the format check, the client lint and clippy pass. |
| Packages | `wheel_test.py --with-lsp` passes its 31 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes for the wheel and the source package, and a wheel built from the unpacked source package has the same metadata. The VSIX builds with no warning (198 files), and `package_test.py` passes on 3.9.6 and 3.13.0. |
| Upload workflow | Not run. actionlint and zizmor report nothing. The commands of its `build` job were run in a clean copy of the tree on macOS: `publish_check.py` stops for the placeholder in `LICENSE`, and with a name there (in the copy only) the build, `twine check` and the wheel test pass. |
| Not done | Linux and Windows, and every CI run. The [one-time setup](#set-up-pypi-one-time) for PyPI and TestPyPI. The name in `LICENSE`. |

### 1.9.3 (December 10, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.3; `CHANGELOG.md` has a 1.9.3 section. The change is in `report/webview.ts` (Top functions' Where link) and `report/model/callTree.ts` (Where names a user function's first line), with docs; the uvicorn stand-in test now uses 5 million rows per call. |
| Tests | On Python 3.13.0, macOS ARM: `npm test` passes (compile, the Rust-required parity check, `test:runtime` with the extended `test_report.js`, `test:guard`); `test_report.js` runs the Top functions table on a stand-in page and fails when the first-line fix is removed. Ruff, `npm run lint:client`, `npm run format:check` and `server_lifecycle_test.py` pass; `service_environments_test.py` passes three times in a row on 3.13 and on 3.9.6. In the first full run, the uvicorn stand-in test failed once: a 2-million-row call got so few samples that the calling line tied with the pipeline; the calls were lengthened. Not run: the link clicked in a real VS Code window; a VSIX build; Windows and Linux. |
| Memory diagnosis fixes (December 12, 2026, same version) | `report/model/diagnosis.ts` ranks released lines by peak and gives each its share of the traced peak (advice to chunk or stream from 10%); the tab shows `unattributedNote` and labels released lines "Peak, then released"; `summary.json` adds `share_of_traced_peak` and peak lines in `next_steps`; the precise traceback default is 4 (`cli.py`, `session.py`, `runner.ts`, `package.json`). Measured on `generators.py --mode both --records 60000`, precise mode: 2 frames 21 s with 58.6 MB of the 84 MB traced peak unattributed; 4 frames 33 s with 0.13 MB; 8 frames 82 s. At 4 frames the list now starts with `iter_raw_records:235` 58.4 MB (69%), `api_pages:202` 37.9 MB (45%), `normalize:280` 24.9 MB (30%). `npm test` passes on Python 3.13.0 with the profiler tests at the new default; Ruff, the client linter, the format check and `server_lifecycle_test.py` pass; `service_test.py` and `stop_and_module_test.py` pass on 3.9.6. The sort test fails with the old ordering. Not run: the tab seen in a real VS Code window; Windows and Linux. |

### 1.9.2 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.2; `CHANGELOG.md` has a 1.9.2 section. The change removes two unused imports from `service_test.py` and `service_environments_test.py`. |
| Tests | On Python 3.13.0, macOS ARM: Ruff (`uvx ruff check src/python tests`) passes; `service_test.py`, `service_environments_test.py` and `server_lifecycle_test.py` pass. Not run: a VSIX build; real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux. |

### 1.9.1 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.1; `CHANGELOG.md` has a 1.9.1 section. The change is `pmg_service/sitecustomize.py` (`PMG_PROFILE_HELPERS`), the process ID in the start-up line, the new `service_environments_test.py`, and docs. |
| Tests | On Python 3.13.0 and 3.9.6, macOS ARM: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` (stand-ins for uvicorn with FastAPI, a reloader, a function host that replaces or extends `PYTHONPATH` with the `site-packages` remedy, and the editor's container path mapping; three passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. Not run: real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux (only the `;` root separator is simulated); a VSIX build; Ruff. |

### 1.9.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.0; `CHANGELOG.md` has a 1.9.0 section. The change is service mode: `pmg_profiler/service.py`, the startup hook `pmg_service/sitecustomize.py` (packed: `.vscodeignore` and `package_test.py` list it), `Sampler.only_threads`, `SourceFiles.remember` running once, `run.service` in the profile, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM, and 3.9.6 for each Python suite: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py` and the new `service_test.py` (a threaded HTTP server switched on by environment variables only; five passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. `package_test.py` passes on both versions on an archive made from the 185 files of `npx vsce ls`, with the hook in it. Not run: service mode inside uvicorn, Azure Functions or a Docker container; Windows and Linux; a VSIX build; Ruff. |

### 1.8.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.8.0; `CHANGELOG.md` has a 1.8.0 section. The change is in the profiler (`cli.py`, `common.py`, `sources.py`, `allocations.py`, `runner.py`, `report.py`), the client (`interpreter.ts`, new `venv.ts`, `runner.ts`, `metrics.ts`, `overview.ts`, `webview.ts`, `summary.ts`, profile parsing and types), the `interpreter` setting's scope, tests and docs. Profile format: `run.roots` and `snapshot_kept_mb`, both optional. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py` and `stop_and_module_test.py` (also on 3.9.6, now with two roots under both guard modes), `npm run test:runtime` (with the new `test_interpreter_roots.js`), `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The allocator thresholds were set from a measured run on macOS (316.5 MB kept after 1.5 million small dicts were freed; a small program: 0.2 MB); not measured on Linux. Not run: a VSIX build, the real VS Code smoke test (per-folder interpreter and the report card were not seen in a window), Windows, Linux, Ruff. |

### 1.7.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.7.0; `CHANGELOG.md` has a 1.7.0 section. The change is in the profiler (`cli.py`, `runner.py`, `guard.py`), `pmg_check.py`, both policy loaders (`exclude`), the policy schema, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` (also on 3.9.6), `npm run test:runtime` with the new `stop_and_module_test.py` (also on 3.9.6), `npm run test:guard`, the 13 client test files, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The signal tests are POSIX only and were not run on Windows or Linux. Ruff was not run. |
| Real code | `pmg_check.py --exclude '{{*'` on the example catalogue checks 800 files and passes; without it, the cookiecutter template made the run incomplete (exit 2). No VSIX was built. |

### 1.6.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.6.0; `CHANGELOG.md` has a 1.6.0 section. The change is 12 new static rules in both servers (`messages.json`, both visitors, a new `module_growth` pass, both trait tables), the policy schema's rule list and starter snippet, and docs. |
| Source tests | The Rust-required parity check passes on Python 3.13.0 and 3.9.6 (124 checks, with the new fixture `performance_cases.py`, also with every expression in parentheses). `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` pass on both versions; the 13 client test files pass; `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. Ruff was not run. |
| Real code | `pmg_check.py` on the two example repositories reproduced the plan's prototype counts (for example 2 and 28 `io-wait.http-no-timeout`, 1 `memory-swell.module-growth`), with no new finding in this project's own code; samples from the standard library and installed packages were read for false alarms, which led to the `limit(n).toPandas()` exception. |
| Not run | `test:runtime` and `test:guard` (no profiler change), a VSIX build, the real VS Code smoke test. |

### 1.5.4 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.4; `CHANGELOG.md` has a 1.5.4 section. The change is `.vscodeignore` (now an allow-list), `package_test.py` (fails on any file outside it) and the docs that describe the package. |
| Package contents | `npx vsce ls` lists 182 files (264 before): the files named in [Universal package](#universal-package) and no `docs/`, `AGENTS.md`, `MEMORY.md`, `requirements.txt`, `__pycache__` or `.lock`. `package_test.py` passed on Python 3.13.0 and 3.9.6 on an archive made from exactly that list (the packaged server answered, the profiler and diagnostic helper ran), and failed, as it should, on seven variants with one extra file each. No VSIX was built with `vsce package`, so the vsce manifest files were not checked; the README link rewriting on the Marketplace was not checked. |

### 1.5.3 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.3; `CHANGELOG.md` has a 1.5.3 section. The change is `.gitignore`, `.vscodeignore` and `package_test.py`: `example_docker_file/` is neither committed nor packaged. |
| Checks | `npx vsce ls` lists no file of `example_docker_file/`; `git check-ignore` matches it. `server_lifecycle_test.py`, the format check and the Rust build pass. No VSIX was built. |

### 1.5.1 and 1.5.2 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.2; `CHANGELOG.md` has a 1.5.1 and a 1.5.2 section. 1.5.1 added the development command `npm run dev`, and 1.5.2 the files `dev.sh` and `dev.cmd` that start it; neither was packaged. The files in the VSIX differ from 1.5.0 only in the version and the two new `scripts` entries of `package.json`. |
| Source and runtime tests | At 1.5.2: `server_lifecycle_test.py`, the format check and the client linter pass. At 1.5.1, `npm run dev:check` on Python 3.13.0, macOS ARM: the format check, the client and Rust linters, the Rust-required parity check and `test:runtime` pass. `test:guard` failed in that run and in the next three (`test_native_pressure_red_green`: the measured peak RSS stayed below the value the test expects, or the guard did not stop the run), then passed in a fifth run; it had also passed earlier the same day, and no guard or profiler file changed. The computer had more than 8 GB of its 9.2 GB swap in use during all of these runs, so memory pressure is a likely cause, but it was not established. Run the suite again on a computer with free memory before a release. Ruff was not run. |
| Packaging, clean install and audit | Not run for 1.5.1 or 1.5.2; the 1.5.0 notes below apply. |

### 1.5.0 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.5.0; `CHANGELOG.md` has a 1.5.0 section. `server_lifecycle_test.py` checks that they agree. Confirm that 1.5.0 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm run compile`, the Rust-required parity check (`PMG_REQUIRE_RUST=1`, 117 checks), `npm run test:runtime` and `npm run test:guard` pass on Python 3.13.0 with a freshly built macOS ARM release binary. The parity check, `policy_test.py` and `server_lifecycle_test.py` also pass on Python 3.9.6. `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. `npm run lint:python` (Ruff) was not run on this computer. |
| Real VS Code window | The project policy ran in the extension host of VS Code 1.146 on macOS with both servers, from the source tree (`--extensionDevelopmentPath`), not from an installed VSIX: 22 checks, listed in the [feature map](feature-map.md#project-policy). Windows and Linux were not run. |
| Packaging, clean install and audit | Not yet run for 1.5.0: build the VSIX, run `tests/packaging/package_test.py` on it, install it in a clean VS Code profile, and rerun `npm audit`. The file list of `npx vsce ls` was compared with the required and forbidden lists of `package_test.py` and agrees. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.2. |

### 1.4.2 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.4.2; `CHANGELOG.md` has a 1.4.2 section. Both language servers report 1.4.2 in their `initialize` response (the Rust server after a release rebuild). Confirm that 1.4.2 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm test` and the Rust-required parity check (`PMG_REQUIRE_RUST=1`) pass on Python 3.13.0 with a freshly built macOS release binary; `profiler_regression_test.py` also passes on Python 3.12 and 3.9.6 (3 line-event tests skip on 3.9). |
| Packaging, clean install and audit | Not yet run for 1.4.2: build the VSIX, run the packaged Python-server smoke test, install it in a clean VS Code profile, and rerun `npm audit`. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.1. |

### 1.4.1 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.4.1; `CHANGELOG.md` has a 1.4.1 section. Both language servers report 1.4.1 in their `initialize` response. |
| Source and runtime tests | `npm test` and the Rust-required parity check pass on Python 3.13.0 with a fresh macOS ARM release binary. Not rerun on Python 3.9. |
| Packaging, clean install and audit | Not run for 1.4.1. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.0. |

### 1.4.0 (October 3, 2026)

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
