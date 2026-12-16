"""
Python Memory Guardian - `pmg report`: read a profile that `pmg profile` wrote, without an editor.

    pmg report [PROFILE]            a summary on the terminal: the run, time by function and by line,
                                    memory, and what limits the measurement
    pmg report --html [PROFILE]     the full report as one HTML file, report.html beside the profile
    pmg report --open [PROFILE]     write that file and open it in the default browser
    pmg report --html --compare OLD.json    the Compare tab of the page shows the change from OLD.json

PROFILE is .pmg/profile.json when it is not given. `pmg profile` prints the same summary on standard
error when the run ends (PMG_SUMMARY=0 turns that off).

The HTML file is the report of the VS Code extension: report_page.html, which scripts/build-report.js
builds from src/typescript/report, with the profile put into it. The page computes every view from
that profile in the browser and loads nothing from a network. A location in your code is shown as
text to open in your editor, and only for a file that is still the text that was profiled.

The summary reads the documented fields of the profile (docs/reference/profile-format.md) and nothing
else. A value that the profile does not hold is left out, never shown as zero.

Exit status: 0; 2 when the profile cannot be read or is not a profile, and for a usage error.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import sys
import tokenize

DEFAULT_PROFILE = os.path.join(".pmg", "profile.json")
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_page.html")
SCHEMAS = (2, 3)            # the versions that the page reads (src/typescript/contracts.ts)
WIDTH = 100                 # of a summary line; a source line is cut to fit


class ReportError(Exception):
    """The profile, or the baseline, cannot be used. The text is for the user."""


def load(path: str) -> tuple[str, dict]:
    """The text of a profile and its content, or ReportError."""
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except FileNotFoundError:
        raise ReportError(f"no profile at {path}; `pmg profile script.py` writes one") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ReportError(f"cannot read {path}: {error}") from None
    try:
        profile = json.loads(text)
    except ValueError as error:
        raise ReportError(f"{path} is not JSON: {error}") from None
    if not isinstance(profile, dict) or profile.get("schema") not in SCHEMAS or not isinstance(profile.get("files"), dict):
        raise ReportError(f"{path} is not a profile of schema {' or '.join(map(str, SCHEMAS))}")
    return text, profile


# ---- the source of a measured file

def text_hash(source: bytes) -> str:
    """The hash that the profiler stores for a file (pmg_profiler/sources.py, SourceFiles.text_hash)."""
    encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
    return hashlib.sha1(source.decode(encoding).replace("\r\n", "\n").encode("utf-8")).hexdigest()


class Sources:
    """The lines of each measured file, only while the file is still the text that was profiled."""

    def __init__(self, profile: dict):
        hashes = profile.get("file_hashes")
        self.hashes = hashes if isinstance(hashes, dict) else {}
        self.lines: dict[str, list[str] | None] = {}

    def of(self, path: str) -> list[str] | None:
        if path not in self.lines:
            self.lines[path] = None
            try:
                with open(path, "rb") as file:
                    source = file.read()
                if self.hashes.get(path) == text_hash(source):
                    encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
                    self.lines[path] = source.decode(encoding).splitlines()
            except (OSError, SyntaxError, ValueError, LookupError):     # gone, or not readable as Python source
                pass
        return self.lines[path]

    def fresh(self, path: str) -> bool:
        return self.of(path) is not None

    def line(self, path: str, number: int) -> str:
        lines = self.of(path)
        return lines[number - 1].strip() if lines and 0 < number <= len(lines) else ""


# ---- the summary

def number(value) -> float | None:
    """A measured number, or None for a value that is absent, null or not a finite number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value in (float("inf"), float("-inf")):
        return None
    return float(value)


def seconds(value: float) -> str:
    return f"{value:.2f} s" if value >= 1 else f"{value * 1000:.0f} ms" if value >= 0.01 else f"{value * 1000:.1f} ms"


def megabytes(value: float) -> str:
    if not value:
        return "0"
    return f"{value / 1000:.2f} GB" if value >= 1000 else f"{value:.1f} MB" if value >= 0.1 else f"{value * 1000:.0f} KB"


def shown(path: str, base: str | None = None) -> str:
    """A path as the summary prints it: from `base` (default: the current folder) when the file is below it."""
    try:
        relative = os.path.relpath(path, base or os.getcwd())
    except ValueError:              # another drive on Windows
        return path
    return path if relative.startswith("..") else relative


def table(rows: list[tuple], right: tuple[int, ...] = ()) -> list[str]:
    """Rows as aligned columns. The last column is free text, cut to the width of a line."""
    if not rows:
        return []
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    lines = []
    for row in rows:
        cells = [cell.rjust(width) if i in right else cell.ljust(width) for i, (cell, width) in enumerate(zip(row, widths))]
        line = "    " + "  ".join(cells + [row[-1]])
        lines.append((line if len(line) <= WIDTH else line[:WIDTH - 3] + "...").rstrip())
    return lines


def line_entries(profile: dict):
    """(path, line number, entry) of every measured line."""
    for path, lines in profile["files"].items():
        if isinstance(lines, dict):
            for line, entry in lines.items():
                if isinstance(entry, dict) and line.isdigit():
                    yield path, int(line), entry


def notes(profile: dict) -> list[str]:
    """What limits this run's measurements, from the fields that say so."""
    found = []
    guard = profile.get("memory_guard")
    guard = guard if isinstance(guard, dict) else {}
    if guard.get("status") == "stopped":
        found.append(f"The memory guard stopped the run ({guard.get('stop_reason')}): the profile is incomplete, "
                     "and this alone is not a confirmed leak.")
    elif guard.get("status") == "completed" and guard.get("child_exit_code") not in (0, None):
        found.append(f"The program ended with exit status {guard['child_exit_code']}.")
    sampling = profile.get("stack_sampling")
    if isinstance(sampling, dict) and sampling.get("active") is False:
        found.append(f"Time per line and per function was not sampled ({sampling.get('reason') or 'unavailable'}).")
    if profile.get("sampler_error"):
        found.append(f"Sampling stopped early ({profile['sampler_error']}): later timing is missing.")
    lost = number(profile.get("memory_tracing_lost_s"))
    if lost is not None:
        found.append(f"The program stopped tracemalloc at {seconds(lost)}: memory per line covers only the run before that.")
    unattributed = number(profile.get("unattributed_peak_mb"))
    if unattributed:
        found.append(f"{megabytes(unattributed)} at the peak was allocated in library code with no line of yours "
                     "in the recorded traceback (--frames sets its depth).")
    mode = profile.get("memory_mode")
    if mode == "fast":
        found.append("Memory per line was not measured: add --memory precise (slower) to see which lines hold memory.")
    elif mode == "off":
        found.append("Memory was not measured (--memory off).")
    return found


def summary(profile: dict, top: int = 5, command: str = "pmg report --open", base: str | None = None) -> list[str]:
    """The lines of the terminal summary. `command`: what shows this profile as the full report.
    `base`: the folder that paths are shown from (default: the current folder)."""
    sources = Sources(profile)
    at = lambda path: shown(path, base)   # noqa: E731
    out = [f"Python Memory Guardian: {at(profile['script']) if isinstance(profile.get('script'), str) else 'profile'}"]

    run = []
    wall, cpu = number(profile.get("wall_s")), number(profile.get("cpu_s"))
    if wall is not None:
        run.append(seconds(wall) + (f" (CPU {seconds(cpu)})" if cpu is not None else ""))
    if number(profile.get("samples")) is not None:
        run.append(f"{int(profile['samples'])} samples")
    if isinstance(profile.get("python"), str):
        run.append(f"Python {profile['python']}")
    if isinstance(profile.get("memory_mode"), str):
        run.append(f"memory mode {profile['memory_mode']}")
    if run:
        out.append("  " + ", ".join(run))
    start, peak, end = (number(profile.get(key)) for key in ("rss_start_mb", "rss_peak_mb", "rss_end_mb"))
    if peak is not None:
        parts = ([f"{megabytes(start)} at the start"] if start is not None else []) + [f"{megabytes(peak)} at the peak"] \
            + ([f"{megabytes(end)} at the end"] if end is not None else [])
        out.append("  Process memory (RSS): " + ", ".join(parts))
    traced = number(profile.get("peak_traced_mb"))
    if traced is not None:
        out.append(f"  Python allocations at their peak (tracemalloc): {megabytes(traced)}")

    entries = list(line_entries(profile))
    sampled = sum(number(entry.get("time_s")) or 0 for _, _, entry in entries)
    share = lambda value: f"{value / sampled * 100:.0f}%" if sampled else ""   # noqa: E731

    functions = []
    for path, rows in (profile.get("functions") or {}).items():
        if isinstance(rows, dict):
            for first, entry in rows.items():
                time = number(entry.get("time_s")) if isinstance(entry, dict) else None
                if time and first.isdigit():
                    functions.append((time, str(entry.get("name") or "?"), path, int(first)))
    functions.sort(key=lambda row: (-row[0], row[2], row[3]))
    if functions:
        out += ["", "  Time by function of your code (with the library calls that its lines make)"]
        out += table([(name, f"{at(path)}:{first}", seconds(time), share(time), "")
                      for time, name, path, first in functions[:top]], right=(2, 3))

    by_time = sorted(((number(entry.get("time_s")) or 0, path, line) for path, line, entry in entries), key=lambda row: (-row[0], row[1], row[2]))
    by_time = [row for row in by_time if row[0] > 0]
    if by_time:
        out += ["", "  Time by line"]
        out += table([(f"{at(path)}:{line}", seconds(time), share(time), sources.line(path, line))
                      for time, path, line in by_time[:top]], right=(1, 2))

    if profile.get("memory_mode") == "precise":
        at_exit = profile.get("memory_snapshot_at_exit") is True
        held = sorted(((number(entry.get("peak_mb")) or 0, path, line, entry) for path, line, entry in entries), key=lambda row: (-row[0], row[1], row[2]))
        held = [row for row in held if row[0] >= 0.1]
        if held:
            out += ["", "  Memory by line: held at the snapshot where your code held the most, and at the "
                    + ("end of the run" if at_exit else "last snapshot")]
            rows = [("", "peak", "end" if at_exit else "last", "")]
            for peak_mb, path, line, entry in held[:top]:
                end_mb = number(entry.get("end_mb"))
                rows.append((f"{at(path)}:{line}", megabytes(peak_mb), megabytes(end_mb) if end_mb is not None else "",
                             ("growth candidate: " if number(entry.get("leak_runs")) else "") + sources.line(path, line)))
            out += table(rows, right=(1, 2))

    largest = profile.get("largest_objects")
    objects = [(size, item) for item in (largest.get("objects") if isinstance(largest, dict) else None) or [] if isinstance(item, dict)
               for size in [number(item.get("mb"))] if size is not None]
    if objects:
        out += ["", "  Largest objects reachable from the module globals of your code"]
        out += table([(str(item.get("holder")), megabytes(size) + (" (estimated)" if item.get("estimated") else ""),
                       f"{item.get('type')}, {item.get('items')} items") for size, item in objects[:min(top, 3)]], right=(1,))

    found = notes(profile)
    if found:
        out += ["", "  Notes"] + ["    " + note for note in found]
    out += ["", f"  The full report (memory over time, call stacks, memory diagnosis, comparison): {command}"]
    return out


# ---- the page

def page(text: str, profile: dict, baseline: tuple[str, str] | None = None) -> str:
    """The HTML report of `text`, the text of a profile. `baseline`: (name to show, text of the other profile)."""
    try:
        with open(PAGE, encoding="utf-8") as file:
            template = file.read()
    except OSError as error:
        raise ReportError(f"the report page is not installed ({error})") from None
    sources = Sources(profile)
    data = {"profile": text, "freshness": {path: sources.fresh(path) for path in profile["files"]},
            "baseline": {"label": baseline[0], "text": baseline[1]} if baseline else None}
    # Inside a script element: no character that can end the element or start markup.
    embedded = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return template.replace("__PMG_NONCE__", secrets.token_hex(18)).replace("__PMG_DATA__", embedded, 1)


# ---- the command

def after_run(out: str) -> None:
    """The summary of a profile that was just written, on standard error. The profiler calls this when
    PMG_SUMMARY is 1 (pmg_profiler/common.py), which `pmg profile` sets."""
    _, profile = load(out)
    # The folder that the user started the run in: the program can have changed the current one.
    run = profile.get("run")
    base = run["cwd"] if isinstance(run, dict) and isinstance(run.get("cwd"), str) else os.getcwd()
    where = shown(os.path.abspath(out), base)
    command = "pmg report --open" + ("" if where == DEFAULT_PROFILE else f' "{where}"' if " " in where else f" {where}")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(errors="backslashreplace")
    sys.stderr.write("\n" + "\n".join(summary(profile, command=command, base=base)) + "\n")


def main(argv: list[str] | None = None, prog: str = "pmg report") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Show a profile that `pmg profile` wrote: a summary on the terminal, or the full report as an HTML file.")
    parser.add_argument("profile", nargs="?", default=DEFAULT_PROFILE, metavar="PROFILE",
                        help=f"the profile to read (default: {DEFAULT_PROFILE})")
    parser.add_argument("--html", action="store_true", help="write the full report as one HTML file")
    parser.add_argument("--open", action="store_true", help="write the HTML file and open it in the default browser")
    parser.add_argument("-o", "--out", metavar="FILE", help="where --html and --open write (default: report.html beside the profile)")
    parser.add_argument("--compare", metavar="BASELINE", help="with --html or --open: a profile of an earlier run, for the Compare tab")
    parser.add_argument("--top", type=int, default=5, metavar="N", help="rows per table of the summary (default: 5)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a console that cannot encode a source line must not end the run
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    html = args.html or args.open
    if (args.out or args.compare) and not html:
        parser.error("--out and --compare need --html or --open")
    if args.top < 1:
        parser.error("--top must be 1 or more")
    try:
        text, profile = load(args.profile)
        if not html:
            print("\n".join(summary(profile, args.top, f"{prog} --open" + ("" if args.profile == DEFAULT_PROFILE else f" {args.profile}"))))
            return 0
        baseline = (os.path.basename(args.compare), load(args.compare)[0]) if args.compare else None
        out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.profile)), "report.html")
        content = page(text, profile, baseline)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            with open(out, "w", encoding="utf-8", newline="\n") as file:
                file.write(content)
        except OSError as error:
            raise ReportError(f"cannot write {out}: {error}") from None
    except ReportError as error:
        print(f"{prog}: {error}", file=sys.stderr)
        return 2
    print(f"[pmg] report written to {os.path.abspath(out)}", file=sys.stderr)
    if args.open:
        import webbrowser
        from pathlib import Path
        if not webbrowser.open(Path(out).resolve().as_uri()):
            print("[pmg] no browser could be started; open the file yourself", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
