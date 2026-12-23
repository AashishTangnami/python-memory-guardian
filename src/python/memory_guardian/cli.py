"""
Python Memory Guardian - the `pmg` command of the pip package (also `python -m memory_guardian`).

    pmg check [options] [PATH ...]            the static check; check.py holds it and its options
    pmg explain [CODE ...]                    the whole message of a rule, or the list of rules
    pmg profile [options] script.py [args]    the profiler, pmg_profile.py; ends with a summary of the run
    pmg profile [options] -m module [args]
    pmg report [options] [PROFILE]            that summary again, or the full report as an HTML file
    pmg lsp                                   the language server on stdin and stdout
    pmg service-path                          the folder to put on PYTHONPATH for service profiling
    pmg --version

Every argument after the command goes to that command unchanged, so a profiled script keeps its own
options. This module only selects the command: it holds no analysis and no profiling.

Exit status: that of the command; 2 for a command that does not exist or cannot start.
"""
from __future__ import annotations

import os
import sys

from . import __version__

USAGE = """\
usage: pmg <command> [arguments]

commands:
  check [PATH ...]         check Python files against the static rules and the project policy
  explain [CODE ...]       print the whole message of a rule, or list the rules
  profile script.py [...]  run a script, or -m MODULE, under the profiler; writes .pmg/profile.json
                           and prints a summary of the run
  report [PROFILE]         print that summary again; --open shows the full report in your browser
  lsp                      start the language server on stdin and stdout (needs the lsp extra)
  service-path             print the folder to put on PYTHONPATH for service profiling

  pmg check --help, pmg explain --help, pmg profile --help and pmg report --help list the options
  of those commands.
  pmg --version prints the version.
"""

# The folder that holds this package: site-packages when installed, src/python in a checkout. The
# profiler's files are beside the package there, under their own names (see __init__.py).
HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _fail(message: str) -> int:
    print(f"pmg: {message}", file=sys.stderr)
    return 2


def _check(argv: list[str]) -> int:
    from . import check
    return check.main(argv, prog="pmg check", explain="pmg explain")


def _explain(argv: list[str]) -> int:
    from . import explain
    return explain.main(argv, prog="pmg explain")


def _profile(argv: list[str]) -> int:
    """Run pmg_profile.py as a script on this interpreter, as `python pmg_profile.py ...` does.

    It is not called as a function: the memory guard starts that file again, the profile records it as
    the command to repeat, and each frame between the interpreter and the target counts against the
    traceback depth of precise mode. Started as a script, a profile is the same with and without `pmg`.
    """
    entry = os.path.join(HOME, "pmg_profile.py")
    if not os.path.isfile(entry):
        return _fail(f"the profiler is not installed: no pmg_profile.py in {HOME}")
    command = [sys.executable, entry, *argv]
    # The profiler prints the summary of report.py when the profile is written. PMG_SUMMARY=0 keeps it
    # quiet. pmg_profile.py run by its path, as the extension runs it, prints none.
    os.environ.setdefault("PMG_SUMMARY", "1")
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name != "nt":
        os.execv(sys.executable, command)   # the profiler takes this process: its signals and exit status
    # Windows has no exec that keeps the console, so wait for a child process. Ctrl+C reaches the child
    # too, which then writes its profile; this process only waits for it to end.
    import subprocess
    process = subprocess.Popen(command)
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            continue


def _report(argv: list[str]) -> int:
    from . import report
    return report.main(argv, prog="pmg report")


def _lsp(argv: list[str]) -> int:
    if argv:
        return _fail("lsp takes no arguments")
    try:
        from . import lsp
    except ImportError as error:
        return _fail(f"the language server needs pygls and lsprotocol ({error}); "
                     "install them with: pip install 'python-memory-guardian[lsp]'")
    lsp.main()
    return 0


def _service_path(argv: list[str]) -> int:
    if argv:
        return _fail("service-path takes no arguments")
    folder = os.path.join(HOME, "pmg_service")
    if not os.path.isfile(os.path.join(folder, "sitecustomize.py")):
        return _fail(f"the service hook is not installed: no sitecustomize.py in {folder}")
    print(folder)
    return 0


COMMANDS = {"check": _check, "explain": _explain, "profile": _profile, "report": _report, "lsp": _lsp,
            "service-path": _service_path}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stderr.write(USAGE)
        return 2
    command, rest = argv[0], argv[1:]
    if command in ("-h", "--help", "help"):
        sys.stdout.write(USAGE)
        return 0
    if command in ("-V", "--version"):
        print(f"pmg {__version__}")
        return 0
    if command not in COMMANDS:
        sys.stderr.write(USAGE)
        return _fail(f"unknown command {command!r}")
    return COMMANDS[command](rest)
