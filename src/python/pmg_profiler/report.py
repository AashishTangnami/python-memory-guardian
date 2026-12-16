"""Turn a finished session's measurements into the profile JSON (docs/reference/profile-format.md)."""
from __future__ import annotations

from ._contract import SCHEMA
from .measurements import Measurements, SampledLine, Samples


def build_report(p: Measurements) -> dict:
    """Project a completed run into schema 3 without reading sources or consulting live collectors."""
    memory, samples = p.memory, p.samples
    total = sum(s.python_s + s.native_s + s.system_s + s.cpu_s for s in samples.lines.values()) or 1.0
    files: dict[str, dict] = {}
    funcs: dict[str, dict] = {}
    for loc in p.locations:
        st = samples.lines.get(loc) or SampledLine()
        symbols = p.symbols[loc[0]]
        e = _line_entry(p, loc, st, total, symbols)
        if (st.samples == 0 and loc not in memory.leaks and loc not in p.holders
                and loc not in p.line_events
                and max(e.get("peak_mb", 0), e.get("end_mb", 0), e.get("alloc_mb", 0),
                        e["rss_growth_mb"], e.get('retention', {}).get('peak_mb', 0)) < 0.01):
            continue          # nothing measured on this line: don't pad the report
        files.setdefault(loc[0], {})[str(loc[1])] = e
        if st.func is not None:   # per-function totals: robust to line-level skew
            _add_to_function(funcs, loc, st, e, symbols)
    timeline_points, timeline_keys = p.timeline, p.timeline_keys
    step = max(1, (len(timeline_points) + 298) // 299)
    timeline = list(timeline_points[::step])
    kept_keys = list(timeline_keys[::step])
    if timeline and timeline[-1] != timeline_points[-1]:
        timeline.append(timeline_points[-1])
        kept_keys.append(timeline_keys[-1])
    stack_frames, stack_samples, sample_index = _stack_tables(samples)
    # Caller-only files still need a verified hash for source navigation.
    for frame in stack_frames:
        path = frame['file']
        if frame['user'] and path not in files:
            files[path] = {}
    hashes = {path: digest for path, digest in p.hashes.items() if path in files}
    return {
        **_run_metadata(p),
        **_memory_metadata(p),
        "timeline": [[round(a, 3), round(b, 3), round(c, 3)] for a, b, c in timeline],
        # Per timeline point: index into stacks.samples of the main thread's stack then (-1: none).
        "timeline_stacks": [sample_index.get(k, -1) if k else -1 for k in kept_keys],
        "tracemalloc_peak_mb": round(memory.book_max / 1e6, 3) if p.mode == "precise" else None,
        "file_hashes": hashes, "files": files, "functions": funcs,
        'memory_stacks': memory.stacks,
        'largest_objects': p.largest,
        'stacks': {'frames': stack_frames, 'samples': stack_samples,
                   'dropped_s': round(samples.stack_dropped_s, 6),
                   'depth_limited': samples.stack_depth_limited},
    }


def _line_entry(p: Measurements, loc, st: SampledLine, total, line_symbols) -> dict:
    """One line's row in the report's `files` table."""
    memory = p.memory
    t = st.python_s + st.native_s + st.system_s + st.cpu_s
    e = {"time_s": round(t, 4), "share": round(t / total, 4),
         "python_s": round(st.python_s, 4), "native_s": round(st.native_s, 4),
         "system_s": round(st.system_s, 4), "cpu_unsplit_s": round(st.cpu_s, 4),
         "samples": st.samples,
         "rss_growth_mb": round(st.rss_up / 1e6, 3), "rss_release_mb": round(st.rss_down / 1e6, 3)}
    if loc in p.line_events:
        e['line_events'] = p.line_events[loc]
    if st.func is not None:
        e["func_line"] = st.func[1]
    sym = line_symbols.get(loc[1])
    if sym:
        if sym["scope"]:
            e["scope"] = sym["scope"]
        if sym["assigns"]:
            e["assigns"] = sym["assigns"]
        if sym["calls"]:
            e["calls"] = sym["calls"]
    if loc in p.holders:
        e["held_by"] = sorted(p.holders[loc], key=lambda r: -r["matching"])[:3]
    if p.mode == "precise":
        e["peak_mb"] = round(memory.peak.get(loc, 0) / 1e6, 3)
        e["end_mb"] = round(memory.end.get(loc, 0) / 1e6, 3)
        if loc in memory.leaks:
            e["leak_runs"] = memory.leaks[loc]
        if max((held.get(loc, 0) for _, held, _ in memory.snapshots), default=0) >= 1 << 20:
            trend = [(t, held.get(loc, 0)) for t, held, _ in memory.snapshots]
            # Keep both ends and representative intermediate points.
            indices = sorted({round(i * (len(trend) - 1) / min(59, len(trend) - 1))
                              for i in range(min(60, len(trend)))}) if len(trend) > 1 else [0]
            e['retention'] = {
                'peak_mb': round(max(size for _, size in trend) / 1e6, 3),
                'snapshots': len(trend),
                'rises': sum(b[1] > a[1] for a, b in zip(trend, trend[1:])),
                'releases': sum(b[1] < a[1] for a, b in zip(trend, trend[1:])),
                'growth_mb': round((trend[-1][1] - trend[0][1]) / 1e6, 3),
                'observed_s': round(trend[-1][0] - trend[0][0], 4),
                'points': [[round(trend[i][0], 4), round(trend[i][1] / 1e6, 3)] for i in indices],
            }
    return e


def _add_to_function(funcs, loc, st, e, syms) -> None:
    """Add one line's row to its enclosing function's totals."""
    fname = st.func[0]
    if "." not in fname:
        # Python < 3.11 has no co_qualname: recover "Class.method" from the source.
        # co_firstlineno points at the first decorator, so scan forward to the def.
        for ln in range(st.func[1], st.func[1] + 20):
            sc = (syms.get(ln) or {}).get("scope") or ""
            if sc.endswith("()") and sc[:-2].split(".")[-1] == fname:
                fname = sc[:-2]
                break
    fn = funcs.setdefault(loc[0], {}).setdefault(str(st.func[1]), {
        "name": fname, "time_s": 0.0, "python_s": 0.0, "native_s": 0.0,
        "system_s": 0.0, "peak_mb": 0.0, "transient_peak_mb": 0.0})
    fn['end_line'] = syms.get(st.func[1], {}).get('end_line')
    for k in ("time_s", "python_s", "native_s", "system_s"):
        fn[k] = round(fn[k] + e[k], 4)
    fn["peak_mb"] = round(fn["peak_mb"] + e.get("peak_mb", 0), 3)
    fn["transient_peak_mb"] = max(fn["transient_peak_mb"], e.get("transient_peak_mb", 0))


def _stack_tables(samples: Samples):
    """Turn the sampler's flat stack keys back into frame records."""
    stack_frames: list[dict] = []
    frame_ids: dict[tuple, int] = {}
    stack_samples: list[dict] = []
    sample_index: dict[tuple, int] = {}
    for (ident, name, stack), values in samples.stack_totals.items():
        sample_index[(ident, name, stack)] = len(stack_samples)
        ids = []
        for i in range(0, len(stack), 2):
            file, func, first_line, user = samples.codes[stack[i]]   # not `name`: the thread's
            # Merge by content, not code object: a reloaded function is still one frame.
            key = (file, stack[i + 1], func, first_line, user)
            if key not in frame_ids:
                frame_ids[key] = len(stack_frames)
                stack_frames.append(dict(zip(('file', 'line', 'name', 'first_line', 'user'), key)))
            ids.append(frame_ids[key])
        stack_samples.append({'thread': ident, 'thread_name': name, 'frames': ids,
                              'python_s': round(values[0], 6), 'native_s': round(values[1], 6),
                              'system_s': round(values[2], 6), 'unsplit_s': round(values[3], 6),
                              'samples': values[4],
                              })
    return stack_frames, stack_samples, sample_index


def _run_metadata(p: Measurements) -> dict:
    """How the run was made and what it could measure."""
    samples, memory = p.samples, p.memory
    return {
        "schema": SCHEMA, "script": p.script,
        "python": p.python, "gil_split": samples.split,
        "wall_s": round(p.wall, 4), "cpu_s": round(p.cpu, 4),
        "interval_s": p.interval, "samples": samples.count, "memory_mode": p.mode,
        "stack_sampling": {"active": samples.stacks_reason is None, "reason": samples.stacks_reason},
        "monitoring": p.monitoring,
        "run": p.run,
        "process_id": p.process_id,
        "memory_attribution": "process-observation",
        "memory_snapshot_at_exit": p.memory_snapshot_at_exit,
        "memory_observations": p.memory_observations,
        "gc": p.gc,
        "diagnostics": p.diagnostics,
        "sleep_overhead_s": round(samples.sleep_overhead, 6),
        "rss_kind": samples.rss_kind,
        "per_thread_cpu": samples.per_thread_cpu,
        "snapshot_cost_s": round(memory.snap_cost, 3), "snapshots": len(memory.snapshots),
        "peak_snapshots": memory.peak_snapshots, "peak_snapshot_cost_s": round(memory.peak_snap_cost, 3),
    }


def _memory_metadata(p: Measurements) -> dict:
    """Process-level memory totals."""
    samples, memory = p.samples, p.memory
    peak_idx, residual = memory.peak_index, memory.residual
    snapshots = memory.snapshots
    return {
        # Held at the peak by allocations whose traceback never reached your code
        # (deep library internals, e.g. `import pandas`). Raise --frames to attribute more.
        "unattributed_peak_mb": (round((snapshots[peak_idx][2] or 0) / 1e6, 3)
                                 if snapshots and peak_idx is not None else None),
        "frames": p.frames if p.mode == "precise" else None,
        "memory_tracing_lost_s": (round(memory.memory_tracing_lost_s, 4)
                                  if memory.memory_tracing_lost_s is not None else None),
        "sampler_error": samples.error,
        "trace_function": ({"name": p.trace_function, "calls": p.trace_calls,
                            "traced_s": round(memory.traced_s, 4)} if p.trace_function else None),
        "peak_traced_mb": round(memory.peak_traced / 1e6, 3) if p.mode == "precise" else None,
        # The most RSS that one tracemalloc snapshot was seen to leave resident (profiler memory). The
        # extension subtracts it, with twice the bookkeeping, before it calls RSS "kept by the allocator".
        "snapshot_kept_mb": round(memory.snap_rss_max / 1e6, 3) if p.mode == "precise" else None,
        "rss_start_mb": round(p.rss0 / 1e6, 3) if p.rss0 else None,
        "rss_end_mb": round(p.rss1 / 1e6, 3) if p.rss1 else None,
        "rss_peak_mb": round(max(samples.rss_max, p.rss1 or 0) / 1e6, 3) if samples.rss_kind else None,
        # Process-level native estimate: memory the Python allocator never saw
        # (C extensions, NumPy/Arrow buffers, interpreter). Not attributed per line.
        # Not with --trace-function: Python memory allocated outside the traced calls is untraced,
        # so RSS minus traced memory would count it as native (measured: 219 MB of plain str).
        "native_untraced_mb": round(residual / 1e6, 3) if residual is not None else None,
        "native_memory": {'status': 'unavailable',
                          'reason': 'no native allocator interception; RSS residual is not native allocation evidence',
                          'rss_residual_mb': round(residual / 1e6, 3) if residual is not None else None},
    }
