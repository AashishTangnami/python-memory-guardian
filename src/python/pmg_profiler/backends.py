"""CLI capture lifecycle. Optional allocation events supplement the standard profiler."""
from __future__ import annotations

import os
import time
from typing import Protocol

from .cli import Options
from .common import register_helper
from .session import Profiler


class AllocationCapture(Protocol):
    """Start before sampling, stop after the last snapshot, then read the capture."""
    def start(self): ...
    def stop(self): ...
    def report(self) -> dict: ...


class Capture:
    def __init__(self, profiler: Profiler, allocations: AllocationCapture | None, diagnostics, prefix: str):
        self.profiler = profiler
        self.allocations = allocations
        self.diagnostics = diagnostics
        self.prefix = prefix

    def start(self, script: str) -> None:
        if self.allocations is not None:
            self.allocations.start()
        try:
            self.profiler.start()
        except BaseException:
            if self.allocations is not None:
                self.allocations.stop()
            raise
        if self.diagnostics is not None:
            p = self.profiler
            try:
                os.makedirs(os.path.dirname(self.prefix), exist_ok=True)
                self.diagnostics.install(trace_path=self.prefix + '.events.jsonl',
                                         workload={'argv': p.argv, 'script': script,
                                                   'command': p.command, 'cwd': p.cwd})
            except BaseException:
                # Installation might have failed because another recorder owns the process.
                self._stop_profilers(None)
                raise

    def _stop_profilers(self, main_globals):
        try:
            self.profiler.stop(main_globals)
        finally:
            if self.allocations is not None:
                self.allocations.stop()

    def stop(self, main_globals) -> None:
        try:
            if self.diagnostics is not None:
                self.profiler.diagnostics = self.diagnostics.uninstall()
        finally:
            self._stop_profilers(main_globals)

    def report(self, script: str) -> dict:
        report = self.profiler.report(script)
        if self.allocations is None:
            report['allocation_backend'] = {
                'backend': 'sampled', 'available': False,
                'reason': 'sampling and tracemalloc snapshots do not record allocator request events',
            }
        else:
            report['allocation_backend'] = self.allocations.report()
            report['native_memory']['reason'] = (
                'RSS residual is not native allocation evidence; optional allocator capture '
                'is reported separately with its coverage and availability.')
        return report


def prepare_capture(options: Options, roots: list[str], out: str, command: list[str]) -> Capture:
    """Load requested helpers before the script's import directory is installed."""
    ns = options.namespace
    # Each launch owns distinct files, including the extra captures that a fork can produce.
    prefix = out + '.' + str(time.time_ns())
    allocations = None
    if ns.allocation_backend == 'memray':
        from .allocations import AllocationBackendUnavailable, AllocationRecorder
        try:
            allocations = AllocationRecorder(prefix + '.memray', roots,
                                             trace_python_allocators=ns.allocation_detail == 'full')
        except AllocationBackendUnavailable as error:
            options.error(str(error))
    profiler = Profiler(roots, ns.interval, ns.memory, ns.frames, ns.monitoring,
                        ns.trace_function.strip() if ns.trace_function else None)
    diagnostics = None
    if ns.diagnostics:
        import pmg_diagnostics
        register_helper(pmg_diagnostics.__file__)
        diagnostics = pmg_diagnostics
    profiler.argv = list(options.script_args[1:])
    profiler.command = command
    return Capture(profiler, allocations, diagnostics, prefix)
