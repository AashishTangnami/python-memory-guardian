"""Service mode: one profile per call of a named entry function, inside a long-running process.

Switched on by environment variables, without changing the service's command, through the startup
hook pmg_service/sitecustomize.py:

    PMG_PROFILE=1                       the explicit switch; without it nothing happens
    PMG_PROFILE_OUT=/pmg/profiles       output folder; each profile goes to <out>/<service>/<pid>-<call>.json
    PMG_PROFILE_ENTRY=pkg.module:func   the function whose calls become profiles (Class.method works too)
    PMG_PROFILE_SERVICE=name            label and sub-folder (default: the name of the current folder)
    PMG_PROFILE_MEMORY=fast|precise|off memory mode (default: fast)
    PMG_PROFILE_ROOTS=dir[:dir...]      folders whose files count as your code (default: the current folder);
                                        separated by os.pathsep (`:`, or `;` on Windows)

Each call of the entry function is profiled from the moment it is called until it returns or raises;
the profile is written then, and the process goes on. One call is profiled at a time: a call that starts
while another is being profiled runs unprofiled, and the profile being recorded counts it in
`run.service.skipped_concurrent_calls`. A profile samples the calling thread and the threads that start
during the call; a server that starts a thread per request also puts a concurrent request's thread in it. There is no memory
guard here: a budget stop would end the service.
"""
from __future__ import annotations

import functools
import importlib
import importlib.abc
import importlib.util
import inspect
import os
import sys
import threading
import time

from ._contract import MEMORY_MODES as MODES
from .common import write_json_atomic
from .session import Profiler
from .sources import SourceFiles
from .common import UserFiles


class ServiceConfig:
    def __init__(self, out, module, qualname, service, memory, roots, interval):
        self.out, self.module, self.qualname = out, module, qualname
        self.service, self.memory, self.roots, self.interval = service, memory, roots, interval

    @property
    def entry(self) -> str:
        return f"{self.module}:{self.qualname}"


def config_from_env(env=os.environ) -> ServiceConfig | None:
    """The configuration, or None when service profiling is off. A wrong value raises ValueError."""
    if env.get("PMG_PROFILE") != "1":
        return None
    out, entry = env.get("PMG_PROFILE_OUT", "").strip(), env.get("PMG_PROFILE_ENTRY", "").strip()
    if not out or not entry:
        raise ValueError("PMG_PROFILE=1 needs PMG_PROFILE_OUT (a folder) and PMG_PROFILE_ENTRY (module:function)")
    module, sep, qualname = entry.partition(":")
    if not sep or not module or not qualname or not all(part.isidentifier() for part in
                                                         module.split(".") + qualname.split(".")):
        raise ValueError(f"PMG_PROFILE_ENTRY must be module:function, for example pkg.jobs:run, not {entry!r}")
    memory = env.get("PMG_PROFILE_MEMORY", "fast").strip() or "fast"
    if memory not in MODES:
        raise ValueError(f"PMG_PROFILE_MEMORY must be one of {', '.join(MODES)}, not {memory!r}")
    roots = [os.path.abspath(r) for r in env.get("PMG_PROFILE_ROOTS", "").split(os.pathsep) if r.strip()] \
        or [os.getcwd()]
    service = env.get("PMG_PROFILE_SERVICE", "").strip() or os.path.basename(os.getcwd()) or "service"
    if not service.replace("-", "").replace("_", "").replace(".", "").isalnum():
        raise ValueError(f"PMG_PROFILE_SERVICE may use letters, digits, '-', '_' and '.', not {service!r}")
    return ServiceConfig(os.path.abspath(out), module, qualname, service, memory, roots, 0.01)


class CallProfiler:
    """Profiles calls of one function, one at a time, and writes a profile for each."""

    def __init__(self, config: ServiceConfig):
        self.config = config
        self.lock = threading.Lock()
        self.calls = 0             # calls profiled so far
        self.skipped = 0           # calls that started while the current one was being profiled
        self.sources = None        # one source inventory, shared by every call
        self.folder = os.path.join(config.out, config.service)

    def _session(self):
        prof = Profiler(self.config.roots, self.config.interval, self.config.memory)
        if self.sources is None:
            self.sources = SourceFiles(UserFiles(self.config.roots))
        prof.sources = self.sources
        prof.command = [sys.executable] + sys.argv
        return prof

    def _write(self, prof, target, started, outcome, skipped):
        """Called with the lock held."""
        self.calls += 1
        prof.service = {"name": self.config.service, "entry": self.config.entry, "call": self.calls,
                        "pid": os.getpid(), "thread": threading.current_thread().name,
                        "outcome": outcome, "skipped_concurrent_calls": skipped,
                        "started_unix_s": round(started, 3)}
        script = inspect.getsourcefile(target) or getattr(target, "__module__", "") or self.config.entry
        report = prof.report(os.path.abspath(script) if os.path.isfile(script) else script)
        path = os.path.join(self.folder, f"{os.getpid()}-{self.calls}.json")
        os.makedirs(self.folder, exist_ok=True)
        write_json_atomic(path, report)
        sys.stderr.write(f"[pmg] profile of {self.config.entry} call {self.calls} ({outcome}) written to {path}\n")

    def begin(self):
        """Start a session for this call, or None when another call is being profiled."""
        if not self.lock.acquire(blocking=False):
            self.skipped += 1
            return None
        self.skipped = 0        # from here on, a call that starts counts for this profile
        try:
            prof = self._session()
            # Sample the calling thread and threads that start during the call (a pipeline's worker
            # pool), not the threads that were already waiting, such as the server's own.
            caller, before = threading.get_ident(), {t.ident for t in threading.enumerate()}
            prof.sampler.only_threads = lambda ident: ident == caller or ident not in before
            prof.start()
        except BaseException:
            self.lock.release()
            raise
        return prof, time.time()

    def end(self, state, target, outcome):
        prof, started = state
        try:
            prof.stop(None)
            skipped = self.skipped        # calls that started while this one was profiled
            self._write(prof, target, started, outcome, skipped)
        except Exception as error:          # never break the service over its profile
            sys.stderr.write(f"[pmg] profile of {self.config.entry} not written: {error!r}\n")
        finally:
            self.lock.release()

    def wrap(self, target):
        if getattr(target, "__pmg_profiled__", False):
            return target
        if inspect.iscoroutinefunction(target):
            @functools.wraps(target)
            async def profiled(*args, **kwargs):
                state = self.begin()
                if state is None:
                    return await target(*args, **kwargs)
                outcome = "returned"
                try:
                    return await target(*args, **kwargs)
                except BaseException as error:
                    outcome = "raised " + type(error).__name__
                    raise
                finally:
                    self.end(state, target, outcome)
        else:
            @functools.wraps(target)
            def profiled(*args, **kwargs):
                state = self.begin()
                if state is None:
                    return target(*args, **kwargs)
                outcome = "returned"
                try:
                    return target(*args, **kwargs)
                except BaseException as error:
                    outcome = "raised " + type(error).__name__
                    raise
                finally:
                    self.end(state, target, outcome)
        profiled.__pmg_profiled__ = True
        return profiled


def _patch(module, config: ServiceConfig, profiler: CallProfiler) -> bool:
    """Replace the entry function in its module (or class) with the profiled one. False if absent."""
    *owners, name = config.qualname.split(".")
    holder = module
    for owner in owners:
        holder = getattr(holder, owner, None)
        if holder is None:
            return False
    target = getattr(holder, name, None)
    if target is None or not callable(target):
        return False
    raw = inspect.getattr_static(holder, name)
    if isinstance(raw, (staticmethod, classmethod)):
        setattr(holder, name, type(raw)(profiler.wrap(raw.__func__)))
    else:
        setattr(holder, name, profiler.wrap(raw))
    return True


class _PatchAfterImport(importlib.abc.MetaPathFinder):
    """Finds nothing itself: when the entry module is imported, patches it right after it has run."""

    def __init__(self, config: ServiceConfig, profiler: CallProfiler):
        self.config, self.profiler = config, profiler

    def find_spec(self, name, path=None, target=None):
        if name != self.config.module:
            return None
        sys.meta_path.remove(self)            # let the normal finders find it
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return None
        loader = spec.loader
        exec_module = loader.exec_module
        config, profiler, finder = self.config, self.profiler, self

        def patched_exec(module):
            exec_module(module)
            if _patch(module, config, profiler):
                sys.stderr.write(f"[pmg] profiling calls of {config.entry}\n")
            else:
                sys.stderr.write(f"[pmg] {config.entry}: no such function in {name}; nothing is profiled\n")
            if finder in sys.meta_path:
                sys.meta_path.remove(finder)

        loader.exec_module = patched_exec
        return spec


def install(config: ServiceConfig) -> CallProfiler:
    """Profile calls of the entry function: now if its module is loaded, else as soon as it is."""
    profiler = CallProfiler(config)
    # The process ID tells which process has the hook: a process manager that starts workers with an
    # environment of its own can load it in itself and not in its workers.
    sys.stderr.write(f"[pmg] service profiling is on in process {os.getpid()} (PMG_PROFILE=1): {config.entry}, "
                     f"{config.memory} mode, profiles in {os.path.join(config.out, config.service)}\n")
    module = sys.modules.get(config.module)
    if module is not None:
        if not _patch(module, config, profiler):
            sys.stderr.write(f"[pmg] {config.entry}: no such function in {config.module}; nothing is profiled\n")
    else:
        sys.meta_path.insert(0, _PatchAfterImport(config, profiler))
    return profiler
