"""
Python Memory Guardian - static check from the command line, for CI and pre-commit hooks.

    python src/python/pmg_check.py [--policy FILE] [--fail-on LEVEL] [--format text|json]
                                   [--exclude GLOB ...] [PATH ...]

Runs the same analysis as the Python language server (rules/) on each PATH: a Python file, or a
folder searched for *.py. Without a PATH it checks the current folder. Each file is checked under
the project policy of the nearest .memory-guardian.json in its folder or a parent folder, or under
--policy FILE for every file. --exclude GLOB, and the policy's `exclude` list, leave files out: a
pattern matches the path relative to the folder searched (for a policy, the folder of the policy
file), or the name of any folder or file in that path.

It needs Python 3.9 or later and nothing else: keep this file beside probe.py, _vendor.py,
messages.json and the rules folder (a copy of src/python is enough).

Exit status:
  0  no finding at or above --fail-on (default: error)
  1  at least one finding at or above --fail-on
  2  a policy file has a problem, a path does not exist, or a file could not be read or parsed
     (the other files are still analysed and printed)
"""
from __future__ import annotations

import argparse
import ast
import enum
import fnmatch
import json
import os
import pathlib
import sys
import tokenize
import types

import _vendor  # noqa: F401  (must come first: puts src/python/libs on sys.path)


def _plain_lsp_types() -> None:
    """Stand-ins for the six lsprotocol types that rules/ builds.

    The language server needs pygls and lsprotocol, which ship in src/python/libs of the extension.
    This command only reads the fields of the diagnostics, so in a copy of src/python without that
    folder (a git checkout, a CI job) it runs on these records and needs no package.
    tests/static/policy_test.py requires the same output both ways."""
    class DiagnosticSeverity(enum.IntEnum):
        Error = 1
        Warning = 2
        Information = 3
        Hint = 4

    class Record:
        def __init__(self, **fields):
            self.__dict__.update(fields)

    module = types.ModuleType("lsprotocol.types")
    module.DiagnosticSeverity = DiagnosticSeverity
    for name in ("Position", "Range", "Location", "DiagnosticRelatedInformation", "Diagnostic"):
        setattr(module, name, type(name, (Record,), {}))
    package = types.ModuleType("lsprotocol")
    package.types = module
    sys.modules["lsprotocol"], sys.modules["lsprotocol.types"] = package, module


try:
    import lsprotocol.types  # noqa: F401  (the bundled copy, or one installed for this Python)
except ImportError:
    _plain_lsp_types()

import probe  # noqa: E402
import rules  # noqa: E402
from rules.analyze import split_lines  # noqa: E402

POLICY_FILE = ".memory-guardian.json"
SKIPPED_FOLDERS = {"node_modules", "venv", "__pycache__"}
LEVEL_OF = {1: "error", 2: "warning", 3: "info", 4: "hint"}
RANK = {"hint": 0, "info": 1, "warning": 2, "error": 3}


def excluded(path: str, base: str, patterns) -> bool:
    """`path`, relative to the folder `base`, or the name of a folder or file in that relative path,
    matches one of the glob `patterns` (case follows the platform, as fnmatch does)."""
    if not patterns:
        return False
    relative = os.path.relpath(os.path.abspath(path), os.path.abspath(base)).replace(os.sep, "/")
    if relative.startswith("../"):
        relative = os.path.abspath(path).replace(os.sep, "/")
    names = [name for name in relative.split("/") if name]
    return any(fnmatch.fnmatch(relative, pattern) or any(fnmatch.fnmatch(name, pattern) for name in names)
               for pattern in patterns)


def python_files(paths: list[str], trouble: list[str], exclude=()) -> list[str]:
    """Every file to analyse, sorted. A path that does not exist is reported in `trouble`. A file or
    folder that matches `exclude` (relative to the PATH it was found under; a named file relative to
    the current folder) is left out."""
    found: dict[str, str] = {}      # the real path -> the first spelling given, so a file is analysed once

    def add(file: str) -> None:
        found.setdefault(os.path.normcase(os.path.realpath(file)), os.path.normpath(file))

    def unlisted(error: OSError) -> None:   # a folder that cannot be listed must not pass as "no findings"
        trouble.append(f"{error.filename}: not analysed ({error.strerror})")

    for path in paths:
        if os.path.isdir(path):
            for folder, folders, names in os.walk(path, onerror=unlisted):
                folders[:] = [f for f in folders if not f.startswith(".") and f not in SKIPPED_FOLDERS
                              and not excluded(os.path.join(folder, f), path, exclude)]
                for name in names:
                    if name.endswith(".py") and not excluded(os.path.join(folder, name), path, exclude):
                        add(os.path.join(folder, name))
        elif os.path.isfile(path):
            if not excluded(path, os.getcwd(), exclude):
                add(path)                   # a file that is named is analysed whatever its name
        else:
            trouble.append(f"{path}: not analysed (no such file or folder)")
    return sorted(found.values())


class Policies:
    """Policy files, each loaded and reported once."""

    def __init__(self, fixed: str | None, trouble: list[str]):
        self.fixed, self.trouble = fixed, trouble
        self.loaded: dict[str, rules.policy.Policy] = {}
        self.nearest: dict[str, str | None] = {}

    def load(self, path: str) -> rules.policy.Policy:
        if path not in self.loaded:
            try:
                with open(path, encoding="utf-8-sig") as f:    # the editor accepts a byte order mark too
                    policy, problems = rules.policy.load(f.read())
            except (OSError, UnicodeDecodeError) as error:
                policy, problems = rules.policy.EMPTY, [f"the file cannot be read ({error})"]
            self.trouble.extend(f"{path}: {problem}" for problem in problems)
            self.loaded[path] = policy
        return self.loaded[path]

    def find(self, folder: str) -> str | None:
        """The nearest policy file in `folder` or a parent folder."""
        if folder not in self.nearest:
            candidate = os.path.join(folder, POLICY_FILE)
            parent = os.path.dirname(folder)
            self.nearest[folder] = candidate if os.path.isfile(candidate) else (
                None if parent == folder else self.find(parent))
        return self.nearest[folder]

    def of(self, file: str) -> rules.policy.Policy:
        return self.load(self.path_of(file)) if self.path_of(file) else rules.policy.EMPTY

    def path_of(self, file: str) -> str | None:
        """The policy file that applies to `file`, or None."""
        return self.fixed if self.fixed is not None else self.find(os.path.dirname(os.path.abspath(file)))

    def excludes(self, file: str) -> bool:
        """The policy that applies to `file` lists it in `exclude`, relative to the policy's folder."""
        path = self.path_of(file)
        return bool(path) and excluded(file, os.path.dirname(os.path.abspath(path)), self.load(path).exclude)


def unparsed(source: str) -> str:
    """Why `rules.analyze` returned no result for `source`."""
    try:
        ast.parse(source)
    except SyntaxError as error:
        return f"syntax error{'' if error.lineno is None else f' at line {error.lineno}'}: {error.msg}"
    except ValueError as error:
        return str(error)
    except RecursionError:
        pass
    return "an expression is nested too deeply"


def check(file: str, facts: dict, policy, trouble: list[str]) -> list[dict]:
    """The findings of one file as plain rows; a file that cannot be analysed adds to `trouble`."""
    try:
        with tokenize.open(file) as f:      # honours a coding cookie and a byte order mark
            source = f.read()
        diagnostics = rules.analyze(source, pathlib.Path(os.path.abspath(file)).as_uri(), facts, policy)
        reason = unparsed(source) if diagnostics is None else ""
    except Exception as error:              # unreadable or undecodable
        diagnostics, reason = None, str(error) or type(error).__name__
    if diagnostics is None:
        trouble.append(f"{file}: not analysed ({reason})")
        return []
    lines = split_lines(source)

    def column(position) -> int:
        """1-based column in characters; the analysis counts UTF-16 units, as the editor does."""
        units = lines[position.line].encode("utf-16-le")[:2 * position.character]
        return len(units.decode("utf-16-le", errors="ignore")) + 1

    return [{"path": file, "line": d.range.start.line + 1, "column": column(d.range.start),
             "end_line": d.range.end.line + 1, "end_column": column(d.range.end),
             "level": LEVEL_OF[int(d.severity)], "code": d.code, "message": d.message}
            for d in diagnostics]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pmg_check.py", description="Static memory and concurrency checks under the project policy.")
    parser.add_argument("--policy", metavar="FILE",
                        help=f"policy file for every path (default: the nearest {POLICY_FILE} of each file)")
    parser.add_argument("--fail-on", choices=sorted(RANK, key=RANK.get), default="error", metavar="LEVEL",
                        help="lowest level that fails the run: hint, info, warning or error (default: error)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                        help="leave out files and folders that match (repeatable); the policy's `exclude` list applies too")
    parser.add_argument("paths", nargs="*", metavar="PATH", default=["."],
                        help="a Python file, or a folder searched for *.py (default: the current folder)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a console that cannot encode a message must not end the run
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    try:
        facts = probe.probe()
    except Exception:  # messages go neutral, as in the language server
        facts = {}
    trouble: list[str] = []
    policies = Policies(args.policy, trouble)
    if args.policy is not None:     # also an empty value, such as an unset variable in a CI script
        policies.load(args.policy)  # report its problems even when no file is analysed
    rows = []
    candidates = python_files(args.paths, trouble, args.exclude)
    files = [file for file in candidates if not policies.excludes(file)]
    for file in files:
        rows.extend(check(file, facts, policies.of(file), trouble))
    left_out = len(candidates) - len(files)
    failing = sum(RANK[row["level"]] >= RANK[args.fail_on] for row in rows)

    if args.format == "json":
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:            # one line per finding: a project's own message may hold line breaks
            print("{path}:{line}:{column}: {level} {code} ".format(**row) + " ".join(row["message"].splitlines()))
    sys.stdout.flush()              # in a log that joins both streams, the findings come first
    for line in trouble:
        print(line, file=sys.stderr)
    # The last line says what the exit status means: findings below --fail-on are printed and pass.
    counts = [(level, sum(row["level"] == level for row in rows)) for level in sorted(RANK, key=RANK.get, reverse=True)]
    found = ", ".join(f"{level} {count}" for level, count in counts if count) or "none"
    if trouble:
        result = f"not complete, {len(trouble)} problem{'s' * (len(trouble) != 1)} above"
    elif failing:
        result = f"fail, {failing} at or above {args.fail_on}"
    else:
        result = "pass" if not rows else f"pass, none at or above {args.fail_on}"
    note = f" Excluded by the policy: {left_out}." if left_out else ""
    print(f"Files checked: {len(files)}.{note} Findings: {found}. Result: {result}.", file=sys.stderr)
    if trouble:
        return 2
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
