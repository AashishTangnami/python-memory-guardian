# Accuracy, cost and limits

## How to read the results

These rules prevent incorrect conclusions:

1. **Do not compare times from precise mode.** `tracemalloc` makes allocation-heavy code much slower. Measure time in fast mode.
2. **Do not use RSS to find what keeps memory.** RSS stays high after the program releases memory. Use `held` memory and Memory diagnosis.
3. **Look at the caller, not only the line.** In a generator pipeline, `held` memory shows on the line that made the object, not on the line that keeps it. In the Stack Explorer, use the measure **Memory at peak snapshot** to see the callers.
4. **"Held at peak" is one moment.** If you fix the code that made the peak, the peak moves. Then a different function shows more held memory, but its code did not change.
5. **A suspected leak is not proof.** Run the same workload for a longer time. A leak continues to grow. A cache stops at a limit.
6. **One run is not sufficient for small changes.** Two equal runs can differ by 10% or more. Use the Compare tab: it shows when a change is within this normal difference.
7. **Read the method and the limits.** Each card in the report tells how PMG measured the value. Each section of `summary.json` also tells this.

## Cost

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

## Limits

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
- Container mode is necessary only for Docker or Docker Compose when the editor runs on the host computer. Dev Containers, Codespaces, WSL and Remote-SSH run the extension inside the environment. They do not need container mode. See [Containers and remote machines](../guides/containers.md).

## Comparison with Scalene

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

## Measurement record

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
