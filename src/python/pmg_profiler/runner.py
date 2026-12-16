"""Process orchestration for the profiler CLI. Keep exec here to preserve traceback depth."""
from __future__ import annotations

import atexit
import os
import signal
import sys
import threading

from .backends import prepare_capture
from .cli import Options
from .common import check_output_folder, print_summary, write_json_atomic
from .target import resolve_target


class Terminated(BaseException):
    """SIGTERM (for example `docker stop`) while the target runs: stop it and write the profile."""


def _on_sigterm(_signal, _frame):
    raise Terminated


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
            from .guard import apply_child_limit
            apply_child_limit(out, ns._guard_budget)

    try:
        target = resolve_target(script, module, ns.root)
    except (ImportError, ValueError) as error:
        fail(str(error))
    command = ns._guard_command if ns._guard_child else [sys.executable, entry_point] + arguments
    capture = prepare_capture(options, target.roots, out, command)
    target.install_arguments(script_args[1:])
    code = 0
    try:
        # A handler that the target installs later replaces this one, and decides itself.
        signal.signal(signal.SIGTERM, _on_sigterm)
    except (ValueError, OSError):       # not the main thread, or no SIGTERM on this platform
        pass
    capture.start(target.script)
    main_globals = None

    def finish():
        try:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)   # a second SIGTERM must not lose the profile
        except (ValueError, OSError):
            pass
        capture.stop(main_globals)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write_json_atomic(out, capture.report(target.script))
        sys.stderr.write(f"[pmg] profile written to {out}\n")
        if not ns._guard_child:         # a guarded run: the supervisor prints it, for the final profile
            print_summary(out)

    try:
        # No wrapper around exec: launcher frames consume the target's tracemalloc depth.
        target_code, main_globals = target.load_main()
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
