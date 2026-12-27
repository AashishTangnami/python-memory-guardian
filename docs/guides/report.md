# Read a report

From a terminal, run [`pmg report --open`](../reference/cli/report.md) to explore your last profile in a browser.

In VS Code, reopen the loaded report with **Python Memory Guardian: Open Profile Report** or by clicking the status bar item (`PMG 7.01 s · RSS peak 400 MB (fast)`). For a profile JSON open in the editor, click the **graph icon** in its title bar; the extension validates it and opens the report beside it (unsaved edits are shown as they are). **Open Saved Profile Report** selects any schema-2 or schema-3 profile, including output from the standalone CLI. Older schema-2 profiles load without caller stacks and memory trends.

Source navigation from the report works only while the file still matches the profile.

## Overview

![Run totals and the memory timeline](../images/report-overview.png)

Run duration, CPU and sample counts, Python GC collection counts and pauses, top sampled lines, and process RSS over time (plus retained Python bytes in precise mode; the chart is hidden in time-only mode). Unavailable GC evidence is labelled unavailable. A positive **Process RSS residual** is an uncertain process-level difference, not measured native allocations. RSS can stay high after memory is released and has no allocating-line provenance. Click a verified source line to open it. In precise mode, drag across the chart to narrow **Memory diagnosis** to that time window.

In precise mode, a **Kept by the allocator** card appears when the process still holds at least 50 MB more than at its start, beyond what Python still holds and the profiler's own memory, although Python freed at least 50 MB it had traced. That memory is kept by the memory allocator for reuse, not by your objects. The card says how to lower it: process the data in smaller batches first, and in a long-running Linux service also `MALLOC_ARENA_MAX=2`, jemalloc or recycling workers. `.pmg/summary.json` gives the same advice in `next_steps`.

Every workspace folder counts as your code when you profile, the file's own first. A framework opened as a second folder beside the integration that uses it is then measured line by line instead of being treated as a library.

**Phases** splits the run by what the main thread was doing: contiguous stretches in one function at a chosen depth of its call stack (picked automatically; **Shallower** and **Deeper** change it). Each phase shows its duration, peak traced memory, peak RSS and **new RSS**: process memory the phase needed beyond what earlier phases had already made resident. That is how to compare two variants run in one process: on `generators.py`, both eager phases needed over 300 MB of new RSS and every streaming phase needed none, although total RSS stayed high. A phase's **Memory diagnosis** button narrows the diagnosis to it, and **Focus stacks** limits the Stack Explorer and Top functions to stacks through that function.

## Memory diagnosis

![A peak and the memory released since that snapshot](../images/report-memory-diagnosis.png)

In precise mode the whole-run report groups findings under **Suspected growing retention**, **Retained at end — leak unconfirmed** and **Peak, then released**. Check the trend, possible holders and suggested next steps. A stable plateau after warm-up can keep a line out of the growing group. A time window tests growth within that interval, even when the whole run lacks an exit snapshot. Growth or cycles alone cannot prove a leak. After tracing loss or function-scoped tracing, the last observation can precede the end of the run.

Released lines are ranked by their largest snapshot. **Check the MB values before acting on a peak percentage.** The displayed percentage and the 10% threshold for advice to process data in chunks currently use profiler bookkeeping as the denominator. The [summary reference](../reference/formats.md#summary-contract) explains how to compare a line with the program's traced peak.

When at least 1 MB at the peak has no user frame in its traceback, a note suggests raising `pythonMemoryGuardian.profile.frames`. Both memory modes list objects found by a bounded search. That search can miss references even when it completes.

Profiles with cooperative diagnostics also show capability states and evidence cards with workload, source, confidence, saved trace and reproduction command. A confirmed concurrency conflict requires observed conflicting access; static candidates remain potential. Cooperative coverage only includes explicitly instrumented operations. See the [CLI](../reference/cli/profile.md) for this opt-in mode.

## Stack Explorer

![Call stacks grouped by function](../images/report-stack-explorer.png)

Aggregated Python call stacks, including library frames. Boxes are colored by origin (your code, each installed package, the standard library, Python internals such as the import system) and described in plain words when you hover, for example `_find_and_load · Python import system — loading a module (import)`, with total time, share of the run, and whether the time was spent in the function itself or in what it calls.

- **Measure:** sampled time (all, Python, native, waiting, unclassified), or precise retained bytes at the peak and last observed snapshots. The last table is labelled *Memory held at exit* only when an exit snapshot exists. Total allocation-event volume is unavailable; legacy sampled-growth stacks are suppressed.
- **Direction:** top-down (callers above callees) or bottom-up, where each top box is a function in which time was spent or memory allocated, merged across its call lines, with its callers below.
- **Frames:** group consecutive library or internal frames into one box (default), show every frame, or show only your code with library time counted in your calling function.
- **Thread** and **Find** filter the chart. Click a frame to zoom; Ctrl/Cmd-click opens your source. Calls too narrow to read merge into one striped `+N smaller calls` box, a breadcrumb shows where you are, and **Hottest path** zooms to the most expensive chain.
- **Top functions** below the chart ranks functions by their time summed across all call paths (self, total, memory for your own functions, callers). Select one to see its callers and callees, or to focus the chart on its stacks. For your own functions, **Where** shows the function's first line and is a link: click it to open the function in the editor. It stays plain text for installed packages and the standard library, and for a file that changed since the profile was taken (profile again to open it).

Native timing is an estimate at the Python call site; C/C++ frames are not captured. Across threads, sampled time can exceed the run duration.

## Compare

Answers "did my change help?":

1. Run **Python Memory Guardian: Save Profile as Baseline** (or the tab's **Save this run as a baseline** button). A copy of the loaded profile goes to `.pmg/baselines/<name>.json`, with the git commit and whether the tree had uncommitted changes.
2. Change your code, then profile again with the same workload and mode.
3. In **Compare**, pick the baseline (or any other profile file).

It shows the whole run, each function, memory stacks by allocating function, and lines, as baseline → this run. Functions match by file and name, so moved lines still match. Only changes beyond run-to-run variation are marked better or worse; changes caused by another part of the run (the memory peak moving elsewhere, or memory no longer reused) are marked *context*. The tab warns when the runs differ in Python version, memory mode, traceback depth, sampling interval, platform, script arguments, or traced function. The thresholds are in the [technical document](../concepts/runtime-profiler.md#comparison-of-two-runs).
