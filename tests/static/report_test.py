"""`pmg report` (memory_guardian/report.py) and the summary that `pmg profile` prints when a run ends.

The summary is checked on profiles written here, whose every number is known, on the profiles of the
contract fixtures, and on real runs. The HTML file is checked as text: what is in it and that nothing
of a profile can end its script element. tests/client/test_report_standalone.js runs the page's host.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src" / "python"
sys.path.insert(0, str(SOURCE))

from memory_guardian import report  # noqa: E402

ENVIRONMENT = dict({key: value for key, value in os.environ.items() if key != "PMG_SUMMARY"},
                   PYTHONPATH=str(SOURCE), PYTHONUTF8="1")
CONTRACT_PROFILES = json.loads((ROOT / "tests" / "fixtures" / "contracts" / "profiles.json").read_text(encoding="utf-8"))["profiles"]
HINT = "  The full report (memory over time, call stacks, memory diagnosis, comparison): "
PROGRAM = """\
import time


def work(n):
    return sum(i * i for i in range(n))


print("result", work(200000))
time.sleep(0.6)     # many sampling intervals, also where a 10 ms timer takes 50 ms or more (seen on macOS)
"""


def run(command, cwd=None, extra=None):
    done = subprocess.run([str(part) for part in command], cwd=cwd, env=dict(ENVIRONMENT, **(extra or {})), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=180)
    return done.returncode, done.stdout, done.stderr


def pmg(*arguments, cwd=None, extra=None):
    return run([sys.executable, "-m", "memory_guardian", *arguments], cwd, extra)


class Project(unittest.TestCase):
    """A folder with one source file and a profile of it, written by the test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.app = self.root / "app.py"
        self.source = "def load(n):\n    rows = [str(i) for i in range(n)]\n    return rows\n\n\nload(10)\n"
        self.app.write_text(self.source, encoding="utf-8")

    def profile(self, **changes):
        app = str(self.app)
        line = lambda **fields: dict({"time_s": 0.0, "share": 0.0, "samples": 0}, **fields)  # noqa: E731
        profile = {
            "schema": 3, "script": app, "python": "3.13.0", "gil_split": True, "wall_s": 2.5, "cpu_s": 1.25, "samples": 200,
            "memory_mode": "precise", "memory_snapshot_at_exit": True,
            "rss_start_mb": 20.0, "rss_peak_mb": 1500.0, "rss_end_mb": 90.04, "peak_traced_mb": 64.0,
            "file_hashes": {app: hashlib.sha1(self.source.encode("utf-8")).hexdigest()},
            "files": {app: {"2": line(time_s=1.5, share=0.75, peak_mb=60.0, end_mb=0.0),
                            "3": line(time_s=0.004, share=0.002, peak_mb=0.05, end_mb=0.05),
                            "6": line(time_s=0.496, share=0.248, peak_mb=4.0, end_mb=4.0, leak_runs=3)}},
            "functions": {app: {"1": {"name": "load", "time_s": 1.504, "end_line": 3},
                                "6": {"name": "<module>", "time_s": 0.496, "end_line": 6}}},
            "largest_objects": {"objects": [{"holder": "global CACHE", "type": "dict", "mb": 4.0, "items": 12, "estimated": False}]},
            "run": {"cwd": str(self.root)},
        }
        profile.update(changes)
        return profile

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        return path


class Summary(Project):
    def test_every_line_of_the_summary_of_a_precise_run(self):
        lines = report.summary(self.profile(), base=str(self.root))
        self.assertEqual(lines, [
            "Python Memory Guardian: app.py",
            "  2.50 s (CPU 1.25 s), 200 samples, Python 3.13.0, memory mode precise",
            "  Process memory (RSS): 20.0 MB at the start, 1.50 GB at the peak, 90.0 MB at the end",
            "  Python allocations at their peak (tracemalloc): 64.0 MB",
            "",
            "  Time by function of your code (with the library calls that its lines make)",
            "    load      app.py:1  1.50 s  75%",
            "    <module>  app.py:6  496 ms  25%",
            "",
            "  Time by line",
            "    app.py:2  1.50 s  75%  rows = [str(i) for i in range(n)]",
            "    app.py:6  496 ms  25%  load(10)",
            "    app.py:3  4.0 ms   0%  return rows",
            "",
            "  Memory by line: held at the snapshot where your code held the most, and at the end of the run",
            "                 peak     end",
            "    app.py:2  60.0 MB       0  rows = [str(i) for i in range(n)]",
            "    app.py:6   4.0 MB  4.0 MB  growth candidate: load(10)",
            "",
            "  Largest objects reachable from the module globals of your code",
            "    global CACHE  4.0 MB  dict, 12 items",
            "",
            HINT + "pmg report --open",
        ])

    def test_a_value_that_the_profile_does_not_hold_is_left_out_and_never_zero(self):
        """The partial profile that the memory guard writes has no CPU time, no samples and empty tables."""
        partial = {"schema": 3, "script": "job", "files": {}, "functions": {}, "memory_mode": "fast", "wall_s": 3.0, "rss_peak_mb": 800.0,
                   "cpu_s": None, "rss_start_mb": None, "memory_guard": {"status": "stopped", "stop_reason": "budget exceeded"}}
        lines = report.summary(partial)
        self.assertEqual(lines[:3], ["Python Memory Guardian: job", "  3.00 s, memory mode fast", "  Process memory (RSS): 800.0 MB at the peak"])
        text = "\n".join(lines)
        self.assertNotIn("Time by", text)
        self.assertNotIn("Memory by line", text)
        last = "\n".join(report.summary(self.profile(memory_snapshot_at_exit=False), base=str(self.root)))
        self.assertIn("and at the last snapshot\n                 peak    last\n", last)
        self.assertIn("    The memory guard stopped the run (budget exceeded): the profile is incomplete", text)
        self.assertEqual(report.summary({"schema": 3, "files": {}}), ["Python Memory Guardian: profile", "", HINT + "pmg report --open"])
        # time only: no reading of process memory, so no line for it, and no line of zeros
        off = report.summary(self.profile(memory_mode="off", rss_start_mb=None, rss_peak_mb=None, rss_end_mb=None, peak_traced_mb=None,
                                          largest_objects=None), base=str(self.root))
        self.assertEqual(off[:3], ["Python Memory Guardian: app.py", "  2.50 s (CPU 1.25 s), 200 samples, Python 3.13.0, memory mode off", ""])
        self.assertNotIn("Process memory", "\n".join(off))
        self.assertNotIn("tracemalloc", "\n".join(off))

    def test_the_notes_say_what_limits_the_run(self):
        notes = lambda **changes: report.notes(self.profile(**changes))  # noqa: E731
        self.assertEqual(notes(), [])
        self.assertEqual(notes(memory_mode="fast"), ["Memory per line was not measured: add --memory precise (slower) to see which lines hold memory."])
        self.assertEqual(notes(memory_mode="off"), ["Memory was not measured (--memory off)."])
        self.assertEqual(notes(stack_sampling={"active": False, "reason": "free-threaded build"}),
                         ["Time per line and per function was not sampled (free-threaded build)."])
        self.assertEqual(notes(stack_sampling={"active": True, "reason": None}), [])
        self.assertIn("exit status 3", notes(memory_guard={"status": "completed", "child_exit_code": 3})[0])
        self.assertEqual(notes(memory_guard={"status": "completed", "child_exit_code": 0}), [])
        self.assertIn("stopped tracemalloc at 1.50 s", notes(memory_tracing_lost_s=1.5)[0])
        self.assertIn("12.5 MB at the peak was allocated in library code", notes(unattributed_peak_mb=12.5)[0])
        self.assertEqual(notes(unattributed_peak_mb=0.0), [])
        self.assertIn("Sampling stopped early (boom)", notes(sampler_error="boom")[0])

    def test_the_source_of_a_line_is_shown_only_while_the_file_is_what_was_profiled(self):
        profile = self.profile()
        self.assertIn("rows = [str(i) for i in range(n)]", "\n".join(report.summary(profile, base=str(self.root))))
        self.app.write_text("# edited\n" + self.source, encoding="utf-8")
        changed = "\n".join(report.summary(profile, base=str(self.root)))
        self.assertIn("    app.py:2  1.50 s  75%\n", changed)
        self.assertNotIn("rows =", changed)
        self.assertNotIn("# edited", changed)
        self.app.unlink()
        self.assertIn("    app.py:2  1.50 s  75%\n", "\n".join(report.summary(profile, base=str(self.root))))

    def test_the_hash_is_the_one_of_the_profiler_for_crlf_a_bom_and_a_declared_encoding(self):
        from pmg_profiler.sources import SourceFiles
        for source in (b"x = 1\r\ny = 2\r\n", b"\xef\xbb\xbfx = 1\n", "# -*- coding: latin-1 -*-\nname = 'caf\xe9'\n".encode("latin-1")):
            self.assertEqual(report.text_hash(source), SourceFiles.text_hash(source), source)

    def test_top_rows_and_a_long_source_line(self):
        long_line = "value = " + " + ".join(f"term_{i}" for i in range(40))
        self.source = long_line + "\n" + "\n".join(f"x{i} = {i}" for i in range(12)) + "\n"
        self.app.write_text(self.source, encoding="utf-8")
        files = {str(self.app): {str(n): {"time_s": 1.0 / n, "share": 0.1} for n in range(1, 13)}}
        lines = report.summary(self.profile(files=files, functions={}, memory_mode="fast", largest_objects=None), top=3, base=str(self.root))
        rows = lines[lines.index("  Time by line") + 1:lines.index("", lines.index("  Time by line"))]
        self.assertEqual([row.split()[0] for row in rows], ["app.py:1", "app.py:2", "app.py:3"])
        self.assertTrue(rows[0].endswith("...") and len(rows[0]) == report.WIDTH, rows[0])
        self.assertTrue(all(len(line) <= report.WIDTH for line in lines[:-1]))

    def test_every_profile_of_the_contract_fixtures_has_a_summary(self):
        """Old, partial, scoped and interrupted profiles: whatever the page reads, the summary reads."""
        for name, profile in CONTRACT_PROFILES.items():
            with self.subTest(name):
                lines = report.summary(profile)
                self.assertTrue(lines[0].startswith("Python Memory Guardian: ") and lines[-1].startswith(HINT), lines)
                self.assertNotRegex("\n".join(lines), r"\bNone\b|\bnan\b")


def embedded(html):
    """What report.py put into a page: the text of its data element."""
    (text,) = re.findall(r'<script type="application/json" id="pmg-data" nonce="[0-9a-f]{36}">(.*?)</script>', html, re.S)
    return json.loads(text)


class Page(Project):

    def test_the_page_holds_the_profile_text_the_freshness_of_each_file_and_the_baseline(self):
        profile = self.profile()
        other = str(self.root / "gone.py")
        profile["files"][other] = {}
        text = json.dumps(profile)
        html = report.page(text, profile, ("old.json", "{}"))
        data = embedded(html)
        self.assertEqual(data, {"profile": text, "freshness": {str(self.app): True, other: False}, "baseline": {"label": "old.json", "text": "{}"}})
        self.assertIsNone(embedded(report.page(text, profile))["baseline"])
        self.app.write_text("changed = True\n", encoding="utf-8")
        self.assertEqual(embedded(report.page(text, profile))["freshness"][str(self.app)], False)

    def test_no_placeholder_is_left_and_each_file_has_its_own_nonce(self):
        text = json.dumps(self.profile())
        first, second = report.page(text, self.profile()), report.page(text, self.profile())
        nonces = [set(re.findall(r'nonce[-=]"?([0-9a-f]{36})', html)) for html in (first, second)]
        self.assertEqual([len(found) for found in nonces], [1, 1])
        self.assertNotEqual(nonces[0], nonces[1])
        for html in (first, second):
            self.assertNotIn("__PMG_", html)
            (nonce,) = set(re.findall(r'nonce[-=]"?([0-9a-f]{36})', html))
            self.assertIn(f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}';", html)
            self.assertEqual(len(re.findall(r"<script\b", html)), html.count(f'nonce="{nonce}"'), "every script element has the nonce")

    def test_nothing_in_a_profile_can_end_the_script_element_or_fill_a_placeholder(self):
        hostile = '</script><script>alert(1)</script><!-- __PMG_NONCE__ __PMG_DATA__ & \u2028'
        profile = self.profile(script=hostile)
        text = json.dumps(profile, ensure_ascii=False)
        html = report.page(text, profile, (hostile, text))
        self.assertEqual(len(re.findall(r"<script\b", html)), 3, "the data, the host and the page: no element more")
        self.assertNotIn("alert(1)</script>", html)
        data = embedded(html)
        self.assertEqual(json.loads(data["profile"])["script"], hostile)
        self.assertEqual(data["baseline"]["label"], hostile)

    def test_the_page_loads_nothing_from_a_network(self):
        html = report.page(json.dumps(self.profile()), self.profile())
        self.assertEqual(re.findall(r'<(?:link|img|iframe|script[^>]*\bsrc)\b', html), [])
        self.assertNotRegex(html.split('id="pmg-data"')[0], r'(?:src|href)="https?:')


class Command(Project):
    def test_the_summary_of_the_default_profile_and_of_a_named_one(self):
        self.write(".pmg/profile.json", self.profile())
        self.write("runs/night.json", self.profile(wall_s=9.0))
        status, out, err = pmg("report", cwd=self.root)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(out.splitlines(), report.summary(self.profile(), base=str(self.root)))
        status, out, err = pmg("report", "runs/night.json", "--top", "1", cwd=self.root)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("  9.00 s (CPU 1.25 s)", out)
        self.assertEqual(out.splitlines()[-1], HINT + "pmg report --open runs/night.json")
        self.assertEqual(len(re.findall(r"(?m)^    app\.py:\d+ +\S+ m?s", out)), 1, out)

    def test_what_is_not_a_profile_ends_with_status_2_and_one_line(self):
        self.write("text.json", "not json")
        self.write("other.json", {"schema": 1, "files": {}})
        self.write("list.json", [1, 2])
        for arguments, expected in ((("report",), "pmg report: no profile at " + os.path.join(".pmg", "profile.json") + "; `pmg profile script.py` writes one"),
                                    (("report", "text.json"), "pmg report: text.json is not JSON: "),
                                    (("report", "other.json"), "pmg report: other.json is not a profile of schema 2 or 3"),
                                    (("report", "list.json"), "pmg report: list.json is not a profile of schema 2 or 3")):
            status, out, err = pmg(*arguments, cwd=self.root)
            self.assertEqual((status, out), (2, ""), arguments)
            self.assertTrue(err.startswith(expected) and err.count("\n") == 1, err)
        self.write(".pmg/profile.json", self.profile())
        for arguments in (("--compare", "other.json"), ("--out", "x.html"), ("--top", "0")):
            status, out, err = pmg("report", *arguments, cwd=self.root)
            self.assertEqual((status, out), (2, ""), arguments)
            self.assertIn("pmg report: error: ", err)
        status, out, err = pmg("report", "--html", "--compare", "other.json", cwd=self.root)
        self.assertEqual((status, out, err), (2, "", "pmg report: other.json is not a profile of schema 2 or 3\n"))
        self.assertFalse((self.root / ".pmg" / "report.html").exists(), "no page without its baseline")

    def test_html_writes_the_page_beside_the_profile_or_where_out_says(self):
        self.write(".pmg/profile.json", self.profile())
        self.write("old.json", self.profile(wall_s=5.0))
        status, out, err = pmg("report", "--html", cwd=self.root)
        page = self.root / ".pmg" / "report.html"
        self.assertEqual((status, out, err), (0, "", f"[pmg] report written to {page}\n"))
        html = page.read_text(encoding="utf-8")
        self.assertTrue(html.startswith("<!DOCTYPE html>") and '"wall_s\\": 2.5' in html, html[:200])
        status, out, err = pmg("report", "--html", "--compare", "old.json", "-o", "site/run.html", cwd=self.root)
        self.assertEqual((status, out), (0, ""))
        data = embedded((self.root / "site" / "run.html").read_text(encoding="utf-8"))
        self.assertEqual((data["baseline"]["label"], json.loads(data["baseline"]["text"])["wall_s"]), ("old.json", 5.0))

    @unittest.skipIf(os.name == "nt", "the stand-in browser is a shell command")
    def test_open_writes_the_page_and_gives_its_address_to_the_browser(self):
        self.write(".pmg/profile.json", self.profile())
        recorder = self.write("browser.py", "import sys\nopen(sys.argv[1], 'w').write(sys.argv[2])\n")
        seen = self.root / "opened.txt"
        # The command must run: after a browser of BROWSER that fails, Python goes on to the real one.
        browser = " ".join(shlex.quote(str(part)) for part in (sys.executable, recorder, seen)) + " %s"
        status, out, err = pmg("report", "--open", cwd=self.root, extra={"BROWSER": browser})
        self.assertEqual((status, out), (0, ""))
        self.assertEqual(seen.read_text(), (self.root / ".pmg" / "report.html").as_uri())
        self.assertEqual(err.count("\n"), 1, err)


class AfterARun(unittest.TestCase):
    """`pmg profile` ends with the summary. The script run by its path, as the extension runs it, prints none."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "job.py").write_text(PROGRAM, encoding="utf-8")

    def summary_of(self, err):
        lines = err.splitlines()
        return lines[lines.index("Python Memory Guardian: job.py"):] if "Python Memory Guardian: job.py" in lines else None

    def test_with_and_without_the_guard_the_summary_follows_the_profile_on_standard_error(self):
        for arguments, profile in (((), Path(".pmg") / "profile.json"), (("--memory-guard", "off", "--out", "out/p.json"), Path("out") / "p.json")):
            with self.subTest(arguments):
                status, out, err = pmg("profile", *arguments, "job.py", cwd=self.root)
                self.assertEqual((status, out), (0, "result 2666646666700000\n"), err)
                shown = self.summary_of(err)
                self.assertIsNotNone(shown, err)
                written = [line for line in err.splitlines() if "profile written to" in line]
                self.assertLess(err.index(written[-1]), err.index("Python Memory Guardian: job.py"), "after the last line of the profiler")
                self.assertEqual(err.count("Python Memory Guardian: job.py"), 1, "once, not also by the guarded child")
                self.assertEqual(shown[-1], HINT + "pmg report --open" + ("" if not arguments else f" {profile}"))
                self.assertTrue(any(re.fullmatch(r"    job\.py:\d+ +\S+ m?s +\d+%  .+", line) for line in shown), shown)
                # the same lines as `pmg report` prints for that profile afterwards
                again = pmg("report", *([] if not arguments else [profile]), cwd=self.root)
                self.assertEqual((again[0], again[1].splitlines(), again[2]), (0, shown, ""))

    def test_the_variable_turns_it_off_and_the_script_by_its_path_prints_none(self):
        status, out, err = pmg("profile", "job.py", cwd=self.root, extra={"PMG_SUMMARY": "0"})
        self.assertEqual((status, self.summary_of(err)), (0, None), err)
        status, out, err = run([sys.executable, SOURCE / "pmg_profile.py", "job.py"], self.root)
        self.assertEqual((status, self.summary_of(err)), (0, None), err)
        self.assertIn("profile written to", err)

    def test_the_hint_names_the_profile_from_the_folder_of_the_start_when_the_program_changes_folder(self):
        (self.root / "sub").mkdir()
        (self.root / "job.py").write_text("import os\nos.chdir('sub')\n" + PROGRAM, encoding="utf-8")
        status, out, err = pmg("profile", "--memory-guard", "off", "--out", "out/p.json", "job.py", cwd=self.root)
        shown = self.summary_of(err)
        self.assertEqual((status, shown and shown[-1]), (0, HINT + "pmg report --open " + os.path.join("out", "p.json")), err)

    def test_a_summary_that_fails_is_one_line_and_the_run_keeps_its_result(self):
        """The profile is written before the summary. Here report.py of another folder comes first and fails."""
        shadow = self.root / "shadow" / "memory_guardian"
        shadow.mkdir(parents=True)
        (shadow / "__init__.py").write_text("", encoding="utf-8")
        (shadow / "report.py").write_text("def after_run(out):\n    raise RuntimeError('no table')\n", encoding="utf-8")
        status, out, err = run([sys.executable, SOURCE / "pmg_profile.py", "--memory-guard", "off", "job.py"], self.root,
                               {"PMG_SUMMARY": "1", "PYTHONPATH": os.pathsep.join([str(shadow.parent), str(SOURCE)])})
        self.assertEqual((status, out), (0, "result 2666646666700000\n"), err)
        self.assertEqual(err.splitlines()[-1], "[pmg] no summary of the run: no table")
        self.assertTrue((self.root / ".pmg" / "profile.json").is_file())


if __name__ == "__main__":
    unittest.main()
