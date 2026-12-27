# Read inline labels and warnings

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

## How a profile changes warnings

- A **hot** line (at least 5% of sampled runtime, at least 50 MB retained at the peak snapshot, or suspected growing retention; see `hotShare` and `hotMB`) is raised one severity level. A measured hotspot does not change a static prediction into a confirmed issue. Process RSS, native residuals and legacy sampled allocation growth do not determine source memory heat.
- A **cold** line is lowered to a hint, but only if it sits outside every function that was sampled. A line can run between samples, so "no samples" alone is never treated as cheap.
- A warning that is reported once for several places, such as `ram-fragmentation.no-slots` for a class created in several loops, moves to the hottest of them.
- A finding whose level a [project policy](../08-project-policy.md#levels) set keeps that level. The measured evidence is still added to its message.
- If you **edit a file** after profiling it, its profile is ignored for that file (the status bar shows *PMG profile stale — re-run*), because line numbers would be wrong. Undoing the edit restores it. Re-run the profile after changing code.

## Run summary

The extension writes **`.pmg/summary.json`** when it loads a valid `.pmg/profile.json`. Opening a profile at another path does not generate a summary for it. It contains run details, process observations, retained snapshot evidence, GC metrics, cooperative diagnostics when enabled, source freshness, comparisons and next steps. Findings carry category, severity, confidence, workload, source and reproduction metadata. Each section states its method and limits. Unsupported observations remain null and capability states explain why. Last observed bytes are separate from exit bytes; exit comparisons are omitted without an exit snapshot. The summary follows `pmg-summary/1`, described by the [summary schema](../pmg-summary.schema.json) and [profile contract](../reference/formats.md#summary-contract). Editor changes can refresh the summary. Deleting the most recently loaded run profile also removes its summary if possible. The extension skips cleanup when `.pmg` is a symbolic link. The standalone profiler writes the profile and diagnostic trace; the extension writes the summary.
