"""Command-line parsing and validation. No profiling happens here."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Callable, NamedTuple

from ._contract import ALLOCATION_BACKENDS, MEMORY_MODES, MONITORING_MODES


class Options(NamedTuple):
    namespace: argparse.Namespace
    script_args: list          # the target script and its own arguments
    arguments: list            # this process's arguments, as given; the guard relaunches with them
    error: Callable[[str], None]


def parse_args(argv=None) -> Options:
    ap = argparse.ArgumentParser(prog="pmg_profile")
    ap.add_argument("--out", default=os.path.join(".pmg", "profile.json"))
    ap.add_argument("--root", action="append", default=None, metavar="DIR",
                    help="only files under this folder count as your code; repeat it for several folders "
                         "(default: the script's folder, or the current folder with -m)")
    ap.add_argument("--interval", type=float, default=0.01)
    ap.add_argument("--memory", choices=MEMORY_MODES, default="fast")
    ap.add_argument("--frames", type=int, default=4, help="precise mode traceback depth (cost grows with depth)")
    ap.add_argument("--monitoring", choices=MONITORING_MODES, default="off",
                    help="optional Python 3.12+ line-event coverage; timing still uses sampling")
    ap.add_argument('--diagnostics', action='store_true',
                    help='enable explicit pmg_diagnostics workload/access evidence and a JSONL trace')
    ap.add_argument('--allocation-backend', choices=ALLOCATION_BACKENDS, default='sampled',
                    help='optional allocator request capture; memray must be installed in the target interpreter')
    ap.add_argument('--allocation-detail', choices=('full', 'system'), default='full',
                    help='system omits individual Python allocator requests to reduce capture cost')
    ap.add_argument('--memory-guard', choices=('auto', 'off'), default='auto',
                    help='external RSS watchdog and system-memory reserve (default: auto)')
    ap.add_argument('--memory-limit-mb', type=float, default=0,
                    help='optional smaller process-family memory budget in MiB; zero uses automatic headroom')
    ap.add_argument('--memory-reserve-mb', type=float, default=512,
                    help='system headroom in MiB, bounded to half initial available memory')
    ap.add_argument('--_guard-child', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--_guard-output', help=argparse.SUPPRESS)
    ap.add_argument('--_guard-budget', type=int, help=argparse.SUPPRESS)
    ap.add_argument('--_guard-command', type=json.loads, help=argparse.SUPPRESS)
    ap.add_argument("-m", dest="module", default=None, metavar="MODULE",
                    help="run a module as `python -m MODULE` does; the arguments after it are the module's")
    ap.add_argument("--trace-function", default=None, metavar="NAME",
                    help="precise mode only while functions with this name (or qualified name) run; Python 3.12+")
    # One REMAINDER positional preserves a target's own '--' separator.
    ap.add_argument("script_args", nargs=argparse.REMAINDER, metavar="script [args...]")
    given = list(sys.argv[1:] if argv is None else argv)
    own, module_args = split_module(ap, given)
    ns = ap.parse_args(own)
    script_args = ns.script_args[1:] if ns.script_args[:1] == ['--'] else ns.script_args
    if module_args is not None:
        script_args = module_args
    if ns.module is not None:
        if not ns.module.strip() or ns.module.startswith('-'):
            ap.error('-m needs a module name')
        # The runner sees [module, args...] as it sees [script, args...].
        script_args = [ns.module] + script_args
    elif not script_args:
        ap.error('a script or -m MODULE is required')
    if not 0 < ns.interval < float('inf'):
        ap.error('--interval must be finite and positive')
    if not 1 <= ns.frames <= 64:
        ap.error('--frames must be between 1 and 64')
    if not 0 <= ns.memory_limit_mb < float('inf') or not 0 < ns.memory_reserve_mb < float('inf'):
        ap.error('memory limit must be finite and nonnegative; memory reserve must be finite and positive')
    if ns.trace_function is not None:
        if ns.memory != 'precise':
            ap.error('--trace-function needs --memory precise')
        if not hasattr(sys, 'monitoring'):
            ap.error('--trace-function needs Python 3.12+ (sys.monitoring)')
        if not ns.trace_function.strip():
            ap.error('--trace-function needs a function name')
    if ns._guard_child:
        if not ns._guard_output or ns._guard_budget is None or ns._guard_budget < 64 * (1 << 20):
            ap.error('invalid internal guard arguments')
        if not isinstance(ns._guard_command, list) or not all(isinstance(arg, str) for arg in ns._guard_command):
            ap.error('invalid internal guard command')
    return Options(ns, script_args, given, ap.error)


def split_module(ap: argparse.ArgumentParser, argv: list):
    """As `python -m`: every argument after `-m MODULE` belongs to the module, also one that starts with
    `-`. Returns (the profiler's own arguments with `-m MODULE`, the module's arguments), or (argv, None)
    without `-m` before the script."""
    takes_value = {name for action in ap._actions for name in action.option_strings if action.nargs != 0}
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == '-m' and i + 1 < len(argv):
            return argv[:i + 2], argv[i + 2:]
        if token.startswith('-m') and not token.startswith('--') and len(token) > 2:
            return argv[:i + 1], argv[i + 1:]            # -mMODULE
        if token == '--' or not token.startswith('-'):
            break                                         # the script: the rest is its own
        i += 2 if token in takes_value else 1             # `--out FILE`; `--out=FILE` is one token
    return argv, None
