"""Run the target: guard and allocation setup, the profiling session, and the final report."""
from __future__ import annotations

import atexit
from importlib.machinery import SourceFileLoader
import importlib.util
import os
import signal
import sys
import threading
import time
import tokenize
import types

from .cli import Options
from .common import check_output_folder, register_helper, write_json_atomic
from .session import Profiler


def address_space_bytes() -> int:
    """Linux: this process's mapped virtual address space (/proc/self/statm), or 0 if unreadable."""
    try:
        with open('/proc/self/statm') as statm:
            return int(statm.readline().split()[0]) * os.sysconf('SC_PAGE_SIZE')
    except (OSError, ValueError, IndexError):
        return 0


class Terminated(BaseException):
    """SIGTERM (for example `docker stop`) while the target runs: stop it and write the profile."""


def _on_sigterm(_signal, _frame):
    raise Terminated


def module_spec(name: str):
    """The spec of the code that `python -m name` runs: the module, or a package's __main__.
    Finding it imports the parent packages, as runpy does."""
    spec = importlib.util.find_spec(name)
    if spec is None:
        raise ImportError(f'No module named {name!r}')
    if spec.submodule_search_locations is not None:
        spec = importlib.util.find_spec(name + '.__main__')
        if spec is None:
            raise ImportError(f'{name!r} is a package and cannot be directly executed')
    if spec.loader is None or spec.origin is None or not hasattr(spec.loader, 'get_code'):
        raise ImportError(f'{name!r} has no Python code to run')
    return spec


def run(options: Options, entry_point: str) -> int:
    """entry_point: the absolute path of pmg_profile.py, which the guard relaunches and the run records."""
    ns, script_args, arguments, fail = options
    module = ns.module
    # With -m, the script is known only after the module is found; the guard reports the module name.
    script = module if module else os.path.abspath(script_args[0])
    out = os.path.abspath(ns.out)  # Target code may change the working directory.
    try:
        check_output_folder(out if not ns._guard_child else ns._guard_output)
    except ValueError as error:
        fail(str(error))
    if ns.memory_guard == 'auto' and not ns._guard_child:
        import subprocess
        from .guard import supervise
        ns.script_args = script_args
        try:
            return supervise(ns, arguments, entry_point, script, out)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            fail('memory guard failed: ' + str(error))
    if ns._guard_child:
        out = os.path.abspath(ns._guard_output)
        if sys.platform.startswith('linux'):
            import resource
            _, hard = resource.getrlimit(resource.RLIMIT_AS)
            limit = min(ns._guard_budget, hard) if hard != resource.RLIM_INFINITY else ns._guard_budget
            # A free-threaded build's mimalloc reserves about 1 GiB of address space at startup. A limit
            # at or near the space already mapped refuses new mappings (the sampler's thread stack first)
            # long before RSS reaches the budget. Below twice that space it is not applied; the polled
            # RSS budget still holds and hard_limit stays null.
            if address_space_bytes() * 2 <= limit:
                resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
                write_json_atomic(out + '.limit.json', {'hard_limit': 'RLIMIT_AS', 'bytes': limit})
    spec = None
    if module:
        sys.path.insert(0, os.getcwd())       # as `python -m` does
        try:
            spec = module_spec(module)
        except (ImportError, ValueError) as error:
            fail(str(error))
        script = os.path.abspath(spec.origin)
    # Only files under a root count as your code: each --root, else the script's folder, or for -m the
    # current folder. Several roots let a framework in one repository and an integration in another
    # both count.
    roots = [os.path.abspath(r) for r in ns.root] if ns.root else [os.getcwd() if module else os.path.dirname(script)]
    capture_id = str(time.time_ns())
    allocations = None
    if ns.allocation_backend == 'memray':
        from .allocations import AllocationRecorder, AllocationBackendUnavailable
        try:
            # Distinct artifacts preserve saved baselines and avoid stale fork
            # captures from a previous invocation with the same output path.
            allocations = AllocationRecorder(out + '.' + capture_id + '.memray',
                                             roots,
                                             trace_python_allocators=ns.allocation_detail == 'full')
        except AllocationBackendUnavailable as error:
            fail(str(error))
    prof = Profiler(roots, ns.interval, ns.memory, ns.frames,
                    ns.monitoring, ns.trace_function.strip() if ns.trace_function else None)
    if ns.diagnostics:
        import pmg_diagnostics  # Load the helper before adding the target's import directory.
        register_helper(pmg_diagnostics.__file__)
    prof.argv = list(script_args[1:])
    prof.command = [sys.executable, entry_point] + arguments
    if ns._guard_child:
        prof.command = ns._guard_command
    sys.argv = [script] + script_args[1:]
    if not module:
        sys.path.insert(0, os.path.dirname(script))
    code = 0
    try:
        # A handler that the target installs later replaces this one, and decides itself.
        signal.signal(signal.SIGTERM, _on_sigterm)
    except (ValueError, OSError):       # not the main thread, or no SIGTERM on this platform
        pass
    if allocations is not None:
        allocations.start()
    prof.start()
    diagnostics = None
    if ns.diagnostics:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        diagnostics = pmg_diagnostics.install(trace_path=out + '.' + capture_id + '.events.jsonl',
                                             workload={'argv': prof.argv, 'script': script,
                                                       'command': prof.command, 'cwd': prof.cwd})
    main_globals = None

    def finish():
        try:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)   # a second SIGTERM must not lose the profile
        except (ValueError, OSError):
            pass
        if diagnostics is not None:
            prof.diagnostics = pmg_diagnostics.uninstall()
        prof.stop(main_globals)
        if allocations is not None:
            allocations.stop()
        os.makedirs(os.path.dirname(out), exist_ok=True)
        report = prof.report(script)
        report['allocation_backend'] = (allocations.report() if allocations is not None else
            {'backend': 'sampled', 'available': False,
             'reason': 'sampling and tracemalloc snapshots do not record allocator request events'})
        if allocations is not None:
            report['native_memory']['reason'] = (
                'RSS residual is not native allocation evidence; optional allocator capture '
                'is reported separately with its coverage and availability.')
        write_json_atomic(out, report)
        sys.stderr.write(f"[pmg] profile written to {out}\n")

    try:
        # Keep the target namespace alive through non-daemon worker shutdown.
        # runpy restores __main__ too early for late worker pickle/module access.
        target_module = types.ModuleType('__main__')
        target_module.__file__ = script
        target_module.__cached__ = None
        if spec is not None:
            # As runpy runs a module as __main__: its spec, its package, its loader's code.
            target_module.__spec__ = spec
            target_module.__package__ = spec.parent
            target_module.__loader__ = spec.loader
            target_code = spec.loader.get_code(spec.name)
        else:
            target_module.__loader__ = SourceFileLoader('__main__', script)
            with tokenize.open(script) as source:
                target_code = compile(source.read(), script, 'exec')
        main_globals = target_module.__dict__
        sys.modules['__main__'] = target_module
        exec(target_code, main_globals)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if e.code is not None and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
    except KeyboardInterrupt:
        code = 130                                    # Ctrl+C: still write what we have
    except Terminated:
        code = 143                                    # SIGTERM (docker stop): the same, with 128 + 15
    except BaseException:
        import traceback
        traceback.print_exc()
        code = 1
    finally:
        # CPython removes these temporary script attributes after top-level code.
        if main_globals is not None:
            main_globals.pop('__file__', None)
            main_globals.pop('__cached__', None)
        if code not in (130, 143) and any(t is not threading.current_thread() and not t.daemon
                               for t in threading.enumerate()):
            # Let Python perform its normal executor/thread shutdown before the
            # final snapshot. Joining here would deadlock idle executor workers,
            # whose shutdown hooks have not run yet. Keep sampling meanwhile.
            atexit.register(finish)
        else:
            finish()
    return code
