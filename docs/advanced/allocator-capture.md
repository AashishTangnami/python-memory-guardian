# Allocator capture

The default `sampled` backend uses no optional dependency. It records process observations and, in precise mode, `tracemalloc` snapshots. Allocator request events are unavailable in this backend.

To capture them, install `memray==1.20.0` in the target Python on Linux or macOS (inside the container for a container run) and select the backend:

```bash
pmg profile --allocation-backend memray --memory fast --out .pmg/profile.json app.py
```

The editor settings are `pythonMemoryGuardian.profile.allocationBackend` and `pythonMemoryGuardian.profile.allocationDetail`. An unavailable selected backend fails before target execution; it does not silently fall back.

The CLI starts Memray before target execution and stops it before trace analysis. Container runs stage both helper modules beside the profiler.

## What a capture holds

`allocation_backend` contains capture metadata, hashed artifact paths, bounded sites, Python and native stacks, thread identity, requested bytes, outstanding blocks and timestamped memory snapshots. Source roles distinguish an allocating Python frame from a traced user call site for a native request. RSS and `tracemalloc` data remain separate, and the report and summary preserve these distinctions.

`--allocation-detail full`, the default, retains both the Python and the system allocator layer. `--allocation-detail system` disables individual Python allocator interception: it preserves system allocator requests and native call stacks, and reports mark Python allocator event coverage as unavailable. This tradeoff does not change the timing or memory mode or turn outstanding blocks into leaks.

## How to interpret it

- Python allocator, system allocator and interpreter arena totals can overlap. Do not add them.
- Requests are not object counts, and a capture does not establish Python object identity.
- Outstanding blocks at capture end do not prove a leak.
- Memray thread IDs are capture IDs, not OS thread IDs.
- Individual allocation timestamps are unavailable; event sequence and capture times are available.
- Native hooks have partial coverage: direct function pointers and custom allocators can bypass them. Native symbol lookup depends on libraries on the capture machine.
- Fork traces are separate; spawned interpreters need their own capture.
- Report notes identify allocator and cooperative-observer overhead. Cross-run comparisons warn when capture availability, Python allocator detail or cooperative diagnostics differ. Verify timing changes with an uninstrumented run.

Instrumentation frames have profiler scope even when the helper lives outside the target root. Installed-package and virtual-environment frames inside a workspace do not become target frames; the next captured user call site can provide provenance. Conservative profiler scope can include a factory called through the diagnostic helper. Its captured stack remains available for review.

## Files, limits and cost

Trace names are unique per run. A symbolic link at the capture file's name is removed before capture starts, so Memray never writes through it. Fork traces use names that Memray chooses, which the profiler does not check.

The summary limits sites, frames, snapshots and capture files. The reader skips free-event enumeration and aggregates domain and scope request totals from stored sites once. Overflow still contributes exact request totals, but `summary_complete` is false. The site lists of all capture files together are also limited to 4 MiB of JSON (`limits.max_site_summary_bytes`), so a guarded run stays below the 8 MiB report limit of the [memory guard](memory-guard.md); symbolized native stacks made a two-line script's report 9.2 MiB. The largest sites across all files stay, ranked by requested bytes, so one capture cannot crowd out a fork child's. The other sites move to the omitted totals of their file, and `summary_complete` is false.

The backend trace and reader internals have additional costs outside these bounds. Full capture can produce large artifacts; measure its cost on the intended workload. See the [Memray API](https://bloomberg.github.io/memray/api.html) for backend semantics.

`tests/profiler/allocation_backend_test.py` proves independent positive and corrected witnesses before capture assertions. Missing optional dependencies are incomplete, never passing acceptance cases.
