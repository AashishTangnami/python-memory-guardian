"""Completed measurements for one report. No threads, code objects, file readers or backend handles."""
from __future__ import annotations

from typing import NamedTuple

Location = tuple[str, int]
StackKey = tuple[str, str, tuple[int, ...]]


class SampledLine(NamedTuple):
    python_s: float = 0.0
    native_s: float = 0.0
    system_s: float = 0.0
    cpu_s: float = 0.0
    samples: int = 0
    rss_up: int = 0
    rss_down: int = 0
    func: tuple[str, int] | None = None


class Samples(NamedTuple):
    lines: dict[Location, SampledLine]
    codes: tuple[tuple[str, str, int, bool], ...]
    stack_totals: dict[StackKey, tuple[float, float, float, float, int]]
    stack_dropped_s: float
    stack_depth_limited: bool
    stacks_reason: str | None
    split: bool
    per_thread_cpu: bool
    sleep_overhead: float
    count: int
    rss_kind: str | None
    rss_max: int
    error: str | None

    def user_stack_files(self):
        """Only frames in a retained stack can introduce caller-only files."""
        for _, _, stack in self.stack_totals:
            for i in stack[::2]:
                path, _, _, user = self.codes[i]
                if user:
                    yield path


class MemoryMeasurements(NamedTuple):
    snapshots: tuple[tuple[float, dict[Location, int], int], ...]
    peak_index: int | None
    leaks: dict[Location, int]
    residual: float | None
    book_max: int
    peak_traced: int
    snap_rss_max: int
    snap_cost: float
    peak_snapshots: int
    peak_snap_cost: float
    memory_tracing_lost_s: float | None
    traced_s: float
    stacks: dict | None

    @property
    def peak(self):
        return self.snapshots[self.peak_index][1] if self.peak_index is not None else {}

    @property
    def end(self):
        return self.snapshots[-1][1] if self.snapshots else {}

    def locations(self, lines, events):
        """Include intermediate retention peaks, even for lines absent at peak and exit."""
        retained = {loc for _, held, _ in self.snapshots for loc, size in held.items() if size >= 1 << 20}
        return tuple(set(lines) | set(self.peak) | set(self.end) | retained | set(events))


class Measurements(NamedTuple):
    """Detached data from a stopped session, including verified source evidence for this report."""
    script: str
    python: str
    process_id: int
    run: dict
    wall: float
    cpu: float
    interval: float
    mode: str
    frames: int
    rss0: int | None
    rss1: int | None
    trace_function: str | None
    trace_calls: int
    memory_snapshot_at_exit: bool
    samples: Samples
    memory: MemoryMeasurements
    monitoring: dict
    line_events: dict[Location, int]
    locations: tuple[Location, ...]
    symbols: dict[str, dict]
    hashes: dict[str, str]
    timeline: tuple[tuple[float, float, float], ...]
    timeline_keys: tuple[StackKey | None, ...]
    memory_observations: list
    holders: dict
    largest: dict | None
    gc: dict
    diagnostics: dict | None
