# Runtime profiler

## How a profile starts

The command **Profile Current File** starts `src/python/pmg_profile.py` as a VS Code task, with your interpreter and the arguments that you type. The profiler runs your script in its own process, as `python yourfile.py` does. At the end, it writes `.pmg/profile.json`, and the extension loads it.

The CLI executes the script in a persistent target `__main__` namespace. That namespace stays available until the non-daemon workers finish. A temporary `runpy` namespace restores the profiler module too early, which breaks class lookup and pickle in late workers. The global dictionary of the target also stays available for the owner scan at exit, after an exception too. As in CPython, the temporary `__file__` and `__cached__` attributes are removed after the top-level code ends.

The [quick start](../getting-started/vscode.md) and [using the extension](../guides/vscode.md#profile-a-script) give the steps. The profiler can also run from a terminal: see the [command line reference](../reference/cli/profile.md).

## Memory modes

The memory mode controls what the profiler measures. [Using the extension](../guides/vscode.md#profile-a-script) compares the modes. All modes [measure time](#how-the-profiler-measures-time). Fast mode [reads the process memory](#how-fast-mode-measures-memory). Precise mode [traces Python allocations](#how-precise-mode-measures-memory), for the full run or for [one function](#precise-mode-for-one-function). Time-only mode measures no memory per line.

## How the profiler measures time

A sampler thread wakes every 10 ms. At each wake, it finds the current line of your code in each thread. It adds the time since the last sample to that line.

The profiler divides the time into three types:

- **System time.** The thread did not use the CPU. For example, it waited for a file, the network or a lock.
- **Native time.** The thread used the CPU in C code, for example in NumPy or in a compression library.
- **Python time.** The thread used the CPU to run Python bytecode.

To find native time, the profiler measures how long its own thread waits for the GIL. A long wait tells that C code held the GIL. A wait near zero, with CPU use, tells that C code released the GIL. Before the script starts, the profiler measures the normal delay of the timer, and it removes this delay from each wait. The profiler thread can also lose the GIL while it records a sample, before it sleeps again. Then it waits for the full C call, for example `sorted()`. The profiler adds this wait too: the wall time of its work, less two times its own CPU time and four switch intervals. Normal changes of the GIL with Python code are shorter than this limit, so they do not change the result. On a Python build without a GIL, the profiler cannot divide CPU time. It shows "unsplit" time.

The time split also needs a CPU clock for each thread. Linux has this clock. macOS and Windows do not have it. On these systems, the profiler uses the CPU time of the process for the main thread, and other threads get "unsplit" time. The profile field `per_thread_cpu` tells which case applies.

Each sample also records the full call stack of each thread. The Stack Explorer uses these stacks.

## How fast mode measures memory

At each sample, the profiler reads the resident set size (RSS) of the process. RSS is the resident memory that the process uses. The profile records changes at process scope. A sample cannot identify the allocator, object, thread or Python line that caused a change.

The profiler reads RSS from `/proc/self/statm` on Linux, from `task_info` on macOS, and from `GetProcessMemoryInfo` (the working set) on Windows. On Windows, the profiler and the memory guard each load their own instance of the system libraries (`ctypes.WinDLL`, not the shared `ctypes.windll`). Thus the argument types that one of them sets do not change the calls of the other, or the calls of your program. On other Unix systems, only the peak RSS (`ru_maxrss`) is available. Then RSS can only increase in the report.

RSS has two limits:

- The operating system adds memory to RSS when a program first writes to it. Thus the increase can show on a line that writes the data, not on the line that made the object.
- RSS seldom decreases. The Python allocator keeps a memory block (an arena of 1 MiB) until the program releases all objects in it. Thus memory that a program releases often stays in RSS, and two equal runs can show different RSS.

A different allocator does not solve this. With `PYTHONMALLOC=malloc`, one million small objects took approximately 33% more time to make. After the program released all of them, RSS did not decrease. With the default allocator, RSS decreased almost to the start value. This test used macOS and CPython 3.13.

## How precise mode measures memory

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

Python omits the flag if the script stops `tracemalloc` or the trace covers only one function. For the whole run, the report also requires evidence at exit. It applies a [second test](../reference/formats.md#retention-decisions) to the saved trend points when available.

This is a recent-growth candidate. It does not prove unwanted retention. A plateau removes old warmup increases from the decision. A confirmed retention issue needs a declared cleanup point or repeated-operation evidence; the explicit [diagnostic API](../advanced/diagnostics.md) can supply that evidence.

The owner search starts at user module globals. It follows builtin containers and ordinary user instance attributes. It does not invoke properties or inspect live frames. Paths can include nested keys, such as `global owner.state['storage']['history']`. Depth, node, item and time limits are explicit. This search cannot inspect every reference in the interpreter.

**Largest objects at the end.** In fast and precise mode, the profiler lists bounded user-root objects. Sizes use `sys.getsizeof` plus immediate container items, with extrapolation past the item limit. These footprints can overlap parent and child rows. Do not sum them as exclusive allocation bytes. Native storage absent from a library's `__sizeof__` is unavailable. A completed bounded scan is not a complete ownership graph.

## Native memory estimate

`tracemalloc` cannot see all memory that C extensions get directly from the operating system. Precise mode can expose a process RSS residual:

> RSS residual ≈ highest sampled RSS − RSS at start − traced peak − largest tracer bookkeeping

The bookkeeping is the memory that `tracemalloc` itself uses to record each allocation. It is large. For 300,000 small dictionaries, it was 72 MB, and the data was 81 MB.

The peaks can occur at different times. Arenas, resident free pages and profiler memory can contribute to the residual. It is not a measured native allocation. PMG never assigns it to a Python line. It is unavailable after lost or scoped traces, or when RSS is unavailable.

A snapshot copies every trace record into memory that `tracemalloc` does not trace and does not count as bookkeeping. The allocator can keep that memory resident after the snapshot. Thus PMG measures it. At the sample after each snapshot, PMG records the RSS change less the traced growth and the bookkeeping growth. The limit of this value is 2.5 times the bookkeeping at that snapshot. On macOS, 300,000 small dictionaries kept 25 to 66 MB; there is no measurement on Linux. PMG exposes a positive residual only above twice the largest tracer bookkeeping plus the largest snapshot memory that RSS kept. A smaller residual is ambiguous and is `null`, not zero. A reported residual still includes the snapshot memory. Native growth in the interval after a snapshot can increase the limit, by at most 2.5 times the bookkeeping at that snapshot; such a run reports `null` for a residual that is below the limit. The optional allocator backend provides separate native allocator evidence where its hooks work; see [allocator evidence](../advanced/allocator-capture.md).

**Memory kept by the allocator.** After Python frees objects, the memory allocator keeps much of the memory for reuse. `pymalloc` releases an arena only when every block in it is free, and the C library's heap keeps freed pages too. Thus process memory can stay high when no Python object holds it. In precise mode PMG calculates:

> kept ≈ RSS at end − RSS at start − traced memory at exit − 2 × largest tracer bookkeeping − snapshot memory

If the kept value is 50 MB or more, Python freed 50 MB or more of its traced peak, and Python holds at most half of the kept value at exit, the report shows the kept value and advice. On macOS with Python 3.13, a program that built and freed 1.5 million small dictionaries kept 316.5 MB by this calculation. There is no measurement on Linux. The value is a process observation. It has no allocating line.

## Allocation by call path

Memory call paths come from snapshot allocation tracebacks, with the selected `--frames` depth. Sampled time stacks can reach 128 frames, but they cannot establish allocation provenance. A worker allocation must not appear as an allocation by a waiting main thread. Allocator events, when enabled, have their own thread identity and call paths.

GC callbacks record collection count, generation, pause duration, collected objects and uncollectable objects. Events have process/thread identities and timestamps. Where tracing is active, they also have observed traced bytes. These are process observations and can include profiler effects. High collection activity alone does not create a leak finding. Collectible cycles remain separate from unwanted retention.

## Phases

At each point on the memory timeline, the profiler records the call stack of the main thread. The report uses these stacks to divide the run into **phases**. A phase is a continuous period in which the main thread was in the same function, at one depth of its stack.

For each phase, the report shows:

- Its duration.
- Its peak traced memory (precise mode).
- Its peak RSS.
- Its **new RSS**: the RSS that the phase needed above the highest RSS of all earlier phases.

New RSS solves a problem of RSS. When two variants run in one process, the second variant can use memory that the first variant released. Its RSS stays high, but its new RSS is zero. On `generators.py`, the eager phases needed +147 MB and +262 MB of new RSS. All streaming phases needed 0 MB.

## Precise mode for one function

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

## Comparison of two runs

The Compare tab compares a run with a saved baseline. [Using the extension](../guides/report.md#compare) gives the steps.

PMG matches functions by file and name. Thus a line number can change. A change is "better" or "worse" only if it is larger than the normal difference between two equal runs. PMG measured this difference on three equal runs per mode:

| Value | A change must be larger than |
|---|---|
| Time | The statistical error of the sample count, and at least 10% |
| Traced memory | 1 MB, and at least 15% |
| RSS and native estimate | 10 MB, and at least 20% |

Some changes come from a different part of the run. For example, the peak can move to a different function. PMG marks these changes as "context", not as "better" or "worse". PMG also gives a warning when the two runs used a different Python version, mode, traceback depth, arguments or traced function.
