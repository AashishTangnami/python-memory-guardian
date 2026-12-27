# Memory guard

Profiling uses an external supervisor by default. It watches the instrumented process even if the sampler cannot obtain the GIL. `--memory-guard off` runs the target without it; the matching settings are `pythonMemoryGuardian.profile.memoryGuard`, `memoryLimitMiB` and `memoryReserveMiB`.

```sh
pmg profile --memory-limit-mb 512 app.py
pmg profile --memory-guard off app.py
```

Container runs stage the `pmg_profiler` folder, which holds `guard.py`, beside `pmg_profile.py` and use container-side memory observations.

## Budget and reserve

- **What counts.** The RSS budget includes the target, the in-process profiler and capture-analysis memory. It is not a measurement of target-owned Python objects alone. `supervisor_peak_rss_bytes` separately records the supervisor's own OS peak RSS, including report decode; it is not subtracted from the target-process RSS, and it is null when the counter is unavailable.
- **Budget.** The automatic budget is 25% of initially available memory. Linux also considers finite visible cgroup v2 limits and ancestor usage. `--memory-limit-mb` can make the budget smaller; it cannot enlarge it. A budget below 64 MiB refuses execution.
- **Reserve.** The reserve defaults to 512 MiB, bounded to half the initial availability. Available memory is checked again during the run.
- **Missing readings.** An unavailable memory reader refuses to start the target; a reader failure during execution stops the family. cgroup v1 automatic budgeting is unsupported and refuses host-only capacity estimates.

## Monitoring by platform

The supervisor waits 100 ms between checks of RSS and remaining memory; OS observation time adds to that interval. It stops the process family when RSS reaches the budget or available memory reaches the reserve. RSS polling can overshoot, especially for sudden native allocation bursts, so this is not a universal guarantee against system OOM.

| Platform | What is covered |
|---|---|
| POSIX | A separate process group; descendants in that group remain monitored after the root exits. Group RSS may count shared pages more than once. Processes that escape the group are not covered |
| Linux, in addition | `RLIMIT_AS`, set before target execution. The acknowledgement records the applied byte limit in `hard_limit`. It limits each process's virtual address space, not combined family RSS, and can refuse a virtual mapping before RSS reaches the budget |
| Windows | Only the root process |
| macOS and Windows | No equivalent hard limit |

On Linux the child skips `RLIMIT_AS` when its address space already maps half the budget or more (a free-threaded build's mimalloc reserves about 1 GiB at startup). Such a limit would refuse new mappings, the sampler's thread stack first, long before RSS reaches the budget. `hard_limit` is then `null` and only the polled RSS budget applies.

## Stops, exit codes and saved evidence

| Event | What the guard does | Exit code |
|---|---|---|
| Budget, reserve or observation stop | Kills the family | 3 |
| Ctrl+C or SIGTERM on POSIX | Sends SIGINT to the target's process group and keeps polling, with the same budget and reserve, for up to 60 seconds while the target writes its profile. That profile, with its line data, becomes the result, with `stop_reason: "interrupted"`. A second interrupt, a budget or reserve stop, or the end of the 60 seconds kills the family | 130 |
| Ctrl+C on Windows | Sends nothing: a console Ctrl+C reaches the target directly | 130 |

The guard saves `<out>.guard.json` and a profile with `memory_guard`. Without a completed profile, source attribution, Python allocation metrics and exit retention are unavailable, and the remaining RSS evidence has process scope.

- An arbitrary nonzero exit does not prove an OOM. A budget stop does not prove a leak or that the program's behavior is intrinsically unsafe. Comparisons of incomplete guarded runs show context, not optimization verdicts.
- Profiles and cooperative findings record the public invocation as their reproduction command. Internal child arguments stay out of that command; the child receives the public command before it installs the diagnostic recorder.
- Raw capture paths are preserved with unverified integrity, and abrupt termination can leave incomplete binary captures. The supervisor limits report decoding to 8 MiB and preserves larger raw reports instead of loading them into memory.

The tests of the guard are described in [Memory guard witnesses](../contributing/testing.md#memory-guard-witnesses).
