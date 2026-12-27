# Profile and summary formats

The [profiler CLI](../../src/python/pmg_profiler/cli.py#L22) writes `.pmg/profile.json` by default. The [extension’s summary writer](../../src/typescript/summary/writer.ts#L33) writes `summary.json` beside it after loading a profile at that location. Opening a profile at another location can show the report without writing a summary.

Use the [profile JSON Schema](../pmg-profile.schema.json) with a JSON Schema 2020-12 validator to check the documented structure. The writer emits version 3. The [TypeScript parser](../../src/typescript/profile/parse.ts#L7) requires an explicit version and accepts versions 2 and 3. Both allow extra properties. A partial run can omit optional evidence. Preserve the difference between an absent field, an explicit `null` and a measured zero.

**The schema and the runtime parser check different things.** The extension runs its own parser. It checks that stack frame indexes resolve, that observation times are ordered and that confirmed concurrency findings have matching events. The schema alone cannot establish those facts. Conversely, the schema checks producer metadata that the parser passes through, including `run.service`, `frames`, snapshot costs and some Memray capture fields. The [contract tests](../../tests/client/test_contracts.js#L121) show failures in both directions. For example, a precise profile with `"frames": "four"` passes the parser. [`buildSummary`](../../src/typescript/summary/summary.ts#L242) copies the string into `run.traceback_frames`, which violates the [summary schema](../pmg-summary.schema.json).

`memory_guard` optionally records the external supervisor's initial host/container
availability, budget, reserve, root/group RSS peaks, final pressure observation,
process identities, exit code and stop reason. On Linux, `hard_limit` is `RLIMIT_AS`
only after the child acknowledges the applied limit. The [child](../../src/python/pmg_profiler/guard.py#L362)
skips the limit if its address space already exceeds half the proposed limit.
Raw artifacts have unverified integrity. See
[memory guard](../advanced/memory-guard.md) for policy, platform limits and exit codes.
The summary retains this section; stopped or failed guarded runs cannot produce
optimization verdicts in comparisons.

An [interrupted run](../../src/python/pmg_profiler/guard.py#L328) can retain the child's completed measurements, including its exit snapshot. For a budget stop, a failed observation or a missing or unusable child report, the [fallback profile](../../src/python/pmg_profiler/guard.py#L182) contains supervisor observations, empty source tables and no exit snapshot. It can report RSS even in time-only mode. It omits fields such as `cpu_s` and `interval_s`. The tables below describe regular session reports.

Conventions:

- **MB** is 10<sup>6</sup> bytes. **s** is seconds of wall-clock time. The profiler rounds MB values to 3 decimals and most seconds to 4.
- **Mode** tells in which memory modes a field has a value: F = fast, P = precise, O = off (time only). In other modes, the field is `null` or is not present.
- Script paths are normally absolute. A fallback profile for `-m` can contain a module name. [Container mapping](../../src/typescript/container/paths.ts#L72) translates source paths and selected evidence fields to host paths. It preserves `command`, `argv` and `run.roots` from the capture environment.
- If the runtime parser rejects a profile, the extension keeps the previously loaded profile.

## Run fields

| Field | Type | Mode | Contents |
|---|---|---|---|
| `schema` | integer | all | Format version: 3 |
| `script` | string | all | The profiled script |
| `python` | string | all | Python version, for example `"3.13.0"` |
| `run` | object | all | `started_at` (UTC), `platform` (`sys.platform`), `cwd` and `roots` (user code directories). The [CLI](../../src/python/pmg_profiler/backends.py#L97) records the script arguments in `argv` and the profiler invocation in `command`. [Service mode](../../src/python/pmg_profiler/service.py#L88) leaves `argv` empty, records the host command and adds `service` with `name`, `entry`, `call`, `pid`, `thread`, `outcome` (`returned` or `raised` with the exception type), `skipped_concurrent_calls` and `started_unix_s`. A guard fallback sets `started_at` to null and omits `roots` |
| `process_id` | integer | all | PID of the profiled interpreter. Child processes need their own traces |
| `memory_mode` | string | all | `"fast"`, `"precise"` or `"off"` |
| `wall_s` | number | all | Run duration, from the start of the script to its end |
| `cpu_s` | number | all | CPU time of the process, all threads |
| `interval_s` | number | all | Time between samples |
| `samples` | integer | all | Number of samples |
| `gil_split` | boolean | all | Whether the GIL was enabled when the sampler was created. Check `stack_sampling.active` separately for sampled time |
| `per_thread_cpu` | boolean | all | Whether the sampler had a usable CPU clock for at least one thread. Without a thread clock, the [sampler](../../src/python/pmg_profiler/sampler.py#L226) uses process CPU time only for the main thread when at most two frames are in the thread map |
| `sleep_overhead_s` | number | all | The normal delay of the sampler timer, measured before the script started. The profiler removes it from each GIL wait |
| `frames` | integer | P | Traceback depth of `tracemalloc` |
| `trace_function` | object | P | Only with `--trace-function`: `name`, `calls` (traced calls), `traced_s` (traced time) |
| `monitoring` | object | all | Line events (`--monitoring lines`): `requested`, `active`, `reason` (why it is not active), `dropped_line_events` |
| `memory_tracing_lost_s` | number | P | Time at which the script stopped `tracemalloc`. Precise data stops there. `null` if it did not occur |
| `stack_sampling` | object | all | `active` and `reason`. `active` is `false` on a free-threaded build, such as 3.13t: the sampler does not read other threads' frames, so lines have no sampled time (`time_s` and `samples` are 0, `func_line` is absent), `functions` is empty, `stacks` has no samples and every `timeline_stacks` entry is -1 (no phases). Per-line memory, retention and `memory_stacks` are still recorded. Absent in older profiles, which always sampled, and in partial profiles that the memory guard writes |
| `sampler_error` | string | all | An error that stopped the sampler early. `null` if none |
| `memory_attribution` | string | all | `"process-observation"` means sampled memory changes are process-wide. Retained blocks and Memray allocator requests have separate sources of evidence |
| `memory_snapshot_at_exit` | boolean | all | True only for a precise exit snapshot of the entire profiled session. In service mode the session ends when the profiled call finishes. False in fast and time-only modes, after tracing loss and for function-scoped tracing |

## Memory totals

| Field | Type | Mode | Contents |
|---|---|---|---|
| `rss_kind` | string | all | How the profiler read RSS: `"current"` (Linux, macOS, Windows), `"peak"` (only the highest value so far is available), or `null` |
| `rss_start_mb`, `rss_end_mb`, `rss_peak_mb` | number or null | F, P | Process memory (RSS) at the start, end, and highest observation. Null in time-only mode or when the platform reader is unavailable |
| `peak_traced_mb` | number | P | Highest traced Python memory |
| `snapshot_kept_mb` | number | P | The most process memory that one `tracemalloc` snapshot was seen to leave resident: profiler memory, not your program's. Since 1.8.0. The extension subtracts it before it reports memory as kept by the allocator |
| `tracemalloc_peak_mb` | number | P | Largest bookkeeping of `tracemalloc` itself. This is profiler memory, not memory of your program |
| `native_untraced_mb` | number or null | P | The [residual estimate](../../src/python/pmg_profiler/memory.py#L361) uses the highest sampled RSS minus initial RSS, peak traced bytes and tracer bookkeeping. The [reported `rss_peak_mb`](../../src/python/pmg_profiler/report.py#L194) also considers the exit reading. The residual requires current RSS and intact whole-run tracing, and must exceed twice the bookkeeping plus `snapshot_kept_mb`. Otherwise it is `null`. It cannot identify a native allocation or its source line |
| `native_memory` | object | all | `status: "unavailable"`, `reason`, and `rss_residual_mb` (number or null). Native allocation events require a separate allocator backend |
| `unattributed_peak_mb` | number | P | Memory at the peak snapshot whose traceback has no frame of your code |
| `snapshots`, `snapshot_cost_s` | integer, number | all | Count and accumulated snapshot cost. The count includes a final snapshot when taken. [`Profiler.stop`](../../src/python/pmg_profiler/session.py#L74) records `wall_s` before that snapshot and excludes its cost from `snapshot_cost_s`. Both fields are zero outside precise mode |
| `peak_snapshots`, `peak_snapshot_cost_s` | integer, number | all | Count and time of extra peak-capture snapshots. Both fields are zero outside precise mode |

## Timeline

| Field | Type | Mode | Contents |
|---|---|---|---|
| `timeline` | array | all | Up to 300 points `[t_s, traced_mb, rss_mb]` in time order. The [writer](../../src/python/pmg_profiler/report.py#L27) thins by sample index and preserves the endpoint. Elapsed intervals can vary. The reader allows up to 10,000 points. `traced_mb` is 0 outside precise mode |
| `timeline_stacks` | array | all | One index into `stacks.samples` per timeline point for the main thread. A value of `-1` means there is no corresponding recorded stack, including at the final point |
| `memory_observations` | array | all | Up to 600 process observations. Each has `t`, `traced_bytes`, `traced_growth_bytes`, `transient_bytes`, `rss_bytes`, signed `rss_change_bytes`, and `bookkeeping_bytes`. Unavailable byte values are null. These observations have no allocating line, thread or object identity |

## Files and lines

| Field | Type | Contents |
|---|---|---|
| `file_hashes` | object | Path → SHA-1 for reported files whose source could be verified. [`SourceFiles.text_hash`](../../src/python/pmg_profiler/sources.py#L95) decodes the Python source, strips a UTF-8 BOM during decoding, normalizes CRLF to LF and hashes UTF-8 text. The extension compares this hash with the current document before showing labels |
| `files` | object | Path → line number (as a string) → line entry. A line that the profiler did not measure is not present |

Line entry:

| Field | Mode | Contents |
|---|---|---|
| `time_s`, `share` | all | Sampled time on this line, and its part of all sampled time (0 to 1) |
| `python_s`, `native_s`, `system_s` | all | The time split: Python bytecode, C code, and time off the CPU (waits for I/O, sleep, locks) |
| `cpu_unsplit_s` | all | Time the profiler could not split. With a CPU clock this is CPU time. Without one the [sampler](../../src/python/pmg_profiler/sampler.py#L246) charges the entire elapsed interval, which can include waiting |
| `samples` | all | Number of samples on this line |
| `rss_growth_mb`, `rss_release_mb` | all | Compatibility fields: new runs write zero. Earlier runs charged sampled process changes to a line; that does not establish allocating-source provenance, and source labels and summaries no longer use those values |
| `alloc_mb` | legacy | Earlier runs charged sampled net traced growth to the busiest line. New runs omit it. It never measured total allocation volume and is suppressed in source labels, heat and comparisons |
| `peak_mb` | P | Memory from this line that was in use at the peak snapshot (`held` in the labels) |
| `end_mb` | P | Memory from this line that was in use at the last snapshot |
| `transient_peak_mb`, `profiler_mb` | legacy | Earlier sampled process peak/bookkeeping values. New runs omit them; the extension does not assign these process observations to source lines |
| `leak_runs` | P | Number of meaningful rises for a [Python growth candidate](#retention-decisions). Omitted for other lines. The extension checks the saved trend again |
| `held_by` | P | Up to three [possible holders](../../src/python/pmg_profiler/report.py#L78) of retained memory, ranked by sampled matches. Fields include `holder`, `type`, `items` and `matching`. A match alone cannot prove a leak |
| `retention` | P | Lines that reached 1 MiB in any snapshot get `peak_mb`, `snapshots`, `rises`, `releases`, `growth_mb`, `observed_s` and up to 60 `points` of `[t_s, mb]`. Counts include all increases and decreases across the full series, even changes below the growth threshold |
| `func_line` | all | First line of the function that contains this line |
| `scope`, `assigns`, `calls` | all | From the source: the function or class that contains the line (for example `"Service.handle()"`), the names that the line assigns, and up to 4 functions that it calls |
| `line_events` | all | With `--monitoring lines`: how many times the line ran |

### Retention decisions

[`MemoryTracker.leaks`](../../src/python/pmg_profiler/memory.py#L288) needs at least four snapshots and at least 1 MiB held at the end. It checks the last six snapshots, or all available if fewer. A change is meaningful when its magnitude exceeds the larger of 1 KiB and 0.1% of the preceding byte count. The series needs at least three meaningful rises, one in the last three transitions, no meaningful decrease, and net growth of at least the larger of 64 KiB and 1% of the final byte count. [`MemoryTracker.measurements`](../../src/python/pmg_profiler/memory.py#L367) suppresses candidates for lost or function-scoped tracing.

For the whole run, [`isGrowingRetention`](../../src/typescript/profile/metrics.ts#L70) requires a positive `leak_runs` and exit evidence. If the profile has trend points, [`retentionGrowing`](../../src/typescript/profile/metrics.ts#L59) checks up to five saved points in rounded MB and requires a meaningful rise in the last two transitions. For example, with `[0, 1, 2, 3, 3, 3]` MB, Python emits `leak_runs: 3` and the report says `retained`. See the [boundary cases](../../tests/fixtures/contracts/retention-cases.json). Growth alone cannot establish a leak.

For a selected time window, [`diagnoseWindow`](../../src/typescript/report/model/diagnosis.ts#L91) tests only the points inside the window. It can label a trend as growing even without `leak_runs` or exit evidence, as in the [scoped trace test](../../tests/client/test_contracts.js#L140).

## Functions

`functions` maps path → first line of the function (as a string) → function entry. Only lines with an identified enclosing function contribute to these totals.

| Field | Contents |
|---|---|
| `name` | Qualified name, for example `"Service.handle"`. A generator expression is a separate function, for example `"work.<genexpr>"` |
| `end_line` | Last line of the function from the source, or null if unknown |
| `time_s`, `python_s`, `native_s`, `system_s` | Sums of the line values |
| `peak_mb` | Sum in MB of the contributing lines’ `peak_mb` values, or zero outside precise mode |
| `transient_peak_mb` | The [function writer](../../src/python/pmg_profiler/report.py#L111) initializes this field to zero. Current line entries omit transient peaks, so the function value stays zero even when the process has a transient peak |
| `alloc_mb`, `rss_growth_mb`, `profiler_mb` | Legacy process changes without function provenance. Current function entries omit them |

## Call stacks (time)

`stacks` contains sampled call stacks that reached user code. The sampler excludes itself. [Service mode](../../src/python/pmg_profiler/service.py#L113) also excludes other threads that were already running when the call began.

| Field | Contents |
|---|---|
| `frames` | Array of frames. Each frame has `file`, `line`, `name`, `first_line`, and `user` (`true` for your code) |
| `samples` | One entry for each different stack and thread. Fields: `thread` (thread ID), `thread_name`, `frames`, `python_s`, `native_s`, `system_s`, `unsplit_s`, `samples`. `frames` has indexes in `frames`, outermost first, from the outermost frame of your code. Legacy `alloc_bytes` was sampled process growth; the extension suppresses it because it does not identify an allocating thread or stack |
| `dropped_s` | Time of samples that the profiler did not keep, because it already had 50,000 different stacks |
| `depth_limited` | `true` if a stack had more than 128 frames |

## Memory stacks

In precise mode, [`memory_stacks`](../../src/python/pmg_profiler/memory.py#L313) is null until the profiler records allocation stacks. When present, it describes retained blocks at the peak and last observed snapshots. `peak` is the snapshot where your code held the most memory (or `null`). The legacy key `exit` contains the **last observed** snapshot. Check `memory_snapshot_at_exit` before describing it as exit retention. With `--trace-function`, it covers the last traced call; after tracing loss, it precedes loss. Allocation tracebacks do not carry allocating PID, thread or allocation-event timestamps.

| Field | Contents |
|---|---|
| `depth` | Traceback depth |
| `frames` | Array of frames, as in `stacks.frames` |
| `peak`, `exit` | Fields: `t` (snapshot time), `total_bytes`, `other_bytes`, `stacks`. `other_bytes` is the memory in small stacks after the first 20,000. `stacks` has up to 20,000 entries with `frames` (outermost first), `bytes`, and `truncated` (`true` if `tracemalloc` cut the traceback at `depth`) |

## Largest objects

`largest_objects` (fast and precise mode) lists up to 20 objects found by a bounded scan from user module globals. [`Retention.largest_objects`](../../src/python/pmg_profiler/retention.py#L137) rounds each size to three decimal places in MB before comparing it with the 1 MiB threshold.

| Field | Contents |
|---|---|
| `objects` | Fields: `holder` (for example `"global LEAK"`), `type`, `mb`, `items`, `estimated`. `mb` is the size that the object reports with `sys.getsizeof`, with container items one level deep. `estimated` is `true` if PMG calculated the size of a large container from 10,000 of its items |
| `complete` | Whether the bounded scan finished. This is not a complete Python ownership graph |
| `scope`, `max_depth`, `max_nodes`, `visited`, `truncated`, `sizing` | Additive scan scope, budgets, observed nodes, truncation and size-estimate method. Shared referents can appear under multiple owners; do not sum the rows as process memory |

## Garbage collection and cooperative diagnostics

`gc` contains Python callback measurements: `supported`, bounded `events`, `dropped_events`, `total_collections`, `total_pause_s`, `collected`, and `uncollectable`. Each event has elapsed `t`, `duration_s`, `generation`, `collected`, `uncollectable`, `thread`, `process`, and `traced_bytes` (null without active tracing). Counts cover observed collections, not reference-count releases. A high collection rate alone is not a leak finding.

The optional `diagnostics` object has `schema: 1`, `instrumentation: "cooperative"`, `trace_path`, bounded `events` and `findings`, `dropped_events`, `scan_limits`, and per-category `capabilities` with `status` and `reason`. This mode requires explicit workload instrumentation; it does not observe every operation in arbitrary Python code. Events identify elapsed time, process, thread/task actor, source, stack, category and payload. Findings carry category, severity, confidence, evidence status (`measured`, `confirmed`, `potential`, or `projected`), source, workload, evidence, saved trace and reproduction command. Missing commands or source data remain null. Cooperative diagnostics do not capture native allocator events. See the [optional allocator backend](#allocator-backend-fields) for Memray evidence.

## Summary contract

`summary.json` retains the `pmg-summary/1` format and adds process observations, capability states, GC measurements and cooperative diagnostics. Unsupported measurements are **null**, not zero. Source-level `allocated_mb`, `spike_mb`, `native_estimate_mb` and fast-mode `rss_growth_mb` are null because sampling provides no such provenance. Retained snapshot bytes remain source-attributed via tracemalloc.

When a memory stack table exists, `memory_stacks.last_snapshot` contains the last observed table. Otherwise `memory_stacks` is null. Without whole-program exit evidence, the exit table, `totals.held_at_exit_mb` and retention finding exit values are null. For older precise profiles without an exit flag or `memory_attribution`, [`hasExitSnapshot`](../../src/typescript/profile/metrics.ts#L13) assumes exit evidence unless tracing was lost or scoped. The last observed total and time, when available, are `totals.held_at_last_snapshot_mb` and `memory_stacks.last_snapshot.t_s`.

**Known limitation of `share_of_traced_peak`.** [`shareOfPeak`](../../src/typescript/report/model/diagnosis.ts#L17) divides the line's largest snapshot by `tracemalloc_peak_mb` (profiler bookkeeping) and caps the result at 1. A missing or zero denominator gives null. [`buildSummary`](../../src/typescript/summary/summary.ts#L189) rounds the fraction to three decimal places. To compare with the program's traced peak, divide `largest_snapshot_mb` by `totals.peak_traced_mb.value` when that total exists and is positive.

Retention and static findings include category, severity, confidence, workload, source, evidence and reproduction metadata. Static predictions remain potential even when a measured hotspot raises their severity. See the [summary schema](../pmg-summary.schema.json).

## Allocator backend fields

`allocation_backend` is additive in schema 3. Sampled captures have
`available: false` and a reason. Memray provides bounded sites, process and
capture-thread provenance, stack frames with nullable lines, requested bytes,
outstanding blocks, memory snapshots, availability reasons and hashed artifact
metadata. Domain totals are not additive. Per-event timestamps and object counts
are unavailable. See [allocator capture](../advanced/allocator-capture.md). The summary preserves
the section and marks event coverage as partial. Container mapping changes
structured paths while commands and argv retain the capture environment. CLI
runs give binary and JSONL artifacts unique names to preserve earlier evidence.

When sampler RSS is unavailable but Memray records process snapshots, the summary marks RSS coverage partial. Those snapshots remain in the allocator section; sampler totals remain unavailable.
