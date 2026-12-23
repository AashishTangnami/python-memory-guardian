"""The `pmg` command (memory_guardian/cli.py), run from the checkout as `python -m memory_guardian`.

The command only selects check, explain, profile, report, lsp or service-path. These tests check that selection, that
every argument reaches the selected command unchanged, and that the profiler started through `pmg` is
the same process as `python pmg_profile.py`. The installed command is the same function; a test of the
built wheel is separate.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src" / "python"
FIXTURES = ROOT / "tests" / "fixtures" / "static"
ENVIRONMENT = dict(os.environ, PYTHONPATH=str(SOURCE), PYTHONUTF8="1")
HINT = "Each line is a summary. --format full prints the whole message of each finding."
HINT_OF_PMG = HINT[:-1] + "; pmg explain CODE explains one rule."
MESSAGES = json.loads((SOURCE / "memory_guardian" / "messages.json").read_text(encoding="utf-8"))
CODES = [code for code in MESSAGES if not code.startswith("_")]


def run(command, cwd=None, env=ENVIRONMENT):
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)
    return done.returncode, done.stdout, done.stderr


def pmg(*arguments, cwd=None):
    return run([sys.executable, "-m", "memory_guardian", *arguments], cwd)


class Command(unittest.TestCase):
    def test_the_version_is_the_one_of_the_manifest(self):
        manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        for flag in ("--version", "-V"):
            self.assertEqual(pmg(flag), (0, f"pmg {manifest}\n", ""))

    def test_without_a_command_or_with_an_unknown_one_it_prints_the_usage_and_exits_with_two(self):
        status, out, err = pmg()
        self.assertEqual((status, out), (2, ""))
        self.assertTrue(err.startswith("usage: pmg <command> [arguments]"), err)
        status, out, err = pmg("chek", "x.py")
        self.assertEqual((status, out), (2, ""))
        self.assertEqual(err.splitlines()[-1], "pmg: unknown command 'chek'")
        for flag in ("--help", "-h", "help"):
            status, out, err = pmg(flag)
            self.assertEqual((status, err), (0, ""))
            for name in ("check", "explain", "profile", "report", "lsp", "service-path"):
                self.assertRegex(out, rf"(?m)^  {name}\b")

    def test_check_is_the_check_command(self):
        """The same rows, result line and exit status as pmg_check.py, for every exit status."""
        def both(*arguments):
            results = []
            for command in ([sys.executable, "-m", "memory_guardian", "check"], [sys.executable, str(SOURCE / "pmg_check.py")]):
                status, out, err = run(command + list(arguments), cwd=FIXTURES)
                # a size that the probe measures can differ by a byte between the two starts, and only
                # `pmg check` can name the explain command in the hint that follows concise findings
                results.append((status, re.sub(r"\d+ B\b", "N B", out), err.replace(HINT_OF_PMG, HINT)))
            self.assertEqual(results[0], results[1])
            return results[0]

        self.assertEqual(both("--format", "json", "sample.py")[0], 0)
        self.assertEqual(both("--format", "full", "sample.py")[0], 0)
        status, out, err = both("--fail-on", "warning", "sample.py")
        self.assertEqual(status, 1)
        self.assertIn(HINT, err)
        status, out, err = both("sample.py", "absent.py")
        self.assertEqual(status, 2)
        self.assertIn("absent.py: not analysed (no such file or folder)", err)

    def test_check_names_itself_in_its_usage_and_the_explain_command_in_its_hint(self):
        status, out, err = pmg("check", "--help")
        self.assertEqual(status, 0)
        self.assertTrue(out.startswith("usage: pmg check "), out)
        status, out, err = pmg("check", "sample.py", cwd=FIXTURES)
        self.assertEqual(err.splitlines()[-2], HINT_OF_PMG)
        self.assertTrue(all(re.fullmatch(r"sample\.py:\d+:\d+: (error|warning|info|hint): .+  \[[a-z.-]+\]", line)
                            for line in out.splitlines()), out)
        status, out, err = pmg("check", "--fail-on", "fatal")
        self.assertEqual(status, 2)
        self.assertTrue(err.startswith("usage: pmg check "), err)

    def test_service_path_prints_the_folder_of_the_startup_hook(self):
        status, out, err = pmg("service-path")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(Path(out.strip()), SOURCE / "pmg_service")
        self.assertTrue((Path(out.strip()) / "sitecustomize.py").is_file())
        self.assertEqual(pmg("service-path", "extra")[0], 2)

    def test_lsp_without_its_packages_says_how_to_install_them(self):
        """-S and -I: no site-packages and no PYTHONPATH, so neither an installed nor the bundled pygls."""
        program = ("import sys; sys.path.insert(0, sys.argv[1]); from memory_guardian.cli import main; "
                   "sys.exit(main(['lsp']))")
        status, out, err = run([sys.executable, "-I", "-S", "-c", program, str(SOURCE)])
        self.assertEqual((status, out), (2, ""))
        self.assertIn("pip install 'python-memory-guardian[lsp]'", err)
        self.assertEqual(pmg("lsp", "--stdio")[0], 2, "lsp takes no arguments")


class Explain(unittest.TestCase):
    def test_every_rule_has_a_short_text_that_fits_one_line_and_needs_no_probe(self):
        """The concise line of the check command is this text. It may use the names that a finding
        takes from the code, which the whole message uses too, and no fact of the interpreter."""
        for code in CODES:
            entry = MESSAGES[code]
            short = entry.get("short", "")
            self.assertTrue(short and short == short.strip() and "\n" not in short and len(short) <= 130, code)
            self.assertFalse(short.endswith("."), f"{code}: the code follows the text on the line, so no full stop")
            names = set(re.findall(r"\{([a-z0-9_]+)\}", short))
            self.assertLessEqual(names, {"name", "call", "use", "func"} & set(re.findall(r"\{([a-z0-9_]+)\}", entry["neutral"])), code)

    def test_every_finding_of_the_rule_fixtures_has_a_complete_summary(self):
        status, out, err = pmg("check", "--format", "json", ".", cwd=FIXTURES)
        rows = json.loads(out)
        self.assertGreater(len(rows), 100)
        seen = {row["code"] for row in rows}
        self.assertGreater(len(seen & set(CODES)), 30, "the fixtures reach most rules")
        for row in rows:
            self.assertNotRegex(row["summary"], r"\{[a-z0-9_]+\}", row)
            self.assertNotIn("\n", row["summary"])
            if row["code"] in MESSAGES:
                self.assertLess(len(row["summary"]), len(row["message"]), row)
                # the scope and subject before the dash are the same in both texts
                self.assertEqual(row["summary"].rpartition(" \u2014 ")[0], row["message"].partition(" \u2014 ")[0]
                                 if " \u2014 " in row["summary"] else "", row)

    def test_without_a_code_it_lists_every_rule_and_a_group_lists_its_rules(self):
        status, out, err = pmg("explain")
        self.assertEqual(status, 0)
        self.assertEqual([line.split()[0] for line in out.splitlines()], CODES)
        self.assertEqual(out.splitlines()[0].split(None, 1)[1], MESSAGES[CODES[0]]["short"])
        self.assertIn(f"{len(CODES)} rules.", err)
        status, out, err = pmg("explain", "io-wait")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual([line.split()[0] for line in out.splitlines()], [code for code in CODES if code.startswith("io-wait.")])

    def test_a_code_prints_the_short_text_the_whole_message_and_how_to_change_it(self):
        status, out, err = pmg("explain", "heap-inflation", "memory-swell.list-once")
        self.assertEqual((status, err), (0, ""))
        first, second = out.split("\n\nmemory-swell.list-once\n")
        self.assertTrue(first.startswith("heap-inflation\n  " + MESSAGES["heap-inflation"]["short"] + "\n"), first)
        # the sized text of this interpreter, wrapped: its words in order
        words = " ".join(first.split())
        self.assertIn("Heap Inflation candidate (CPython " + ".".join(map(str, sys.version_info[:3])) + ")", words)
        self.assertIn("Use cursor iteration or bounded fetchmany() when one-pass access suffices.", words)
        self.assertLessEqual(max(map(len, first.split("\n\n")[1].splitlines())), 100, "the message is wrapped")
        self.assertIn("Evidence strength: syntactic. Fix safety: manual.", first)
        self.assertIn("# memory-guardian: ignore[heap-inflation] the reason", first)
        self.assertIn('"rules": {"heap-inflation": "off"} in .memory-guardian.json', first)
        self.assertIn("{call}, {name}, {use}: taken from the code of each finding.", second)
        self.assertIn("Evidence strength: structural. Fix safety: maybe-incorrect.", second)

    def test_a_declared_rule_and_an_unknown_code(self):
        status, out, err = pmg("explain", "policy.subprocess-timeout")
        self.assertEqual((status, err), (0, ""))
        self.assertIn(".memory-guardian.json", out)
        status, out, err = pmg("explain", "heap-inflaton", "nope")
        self.assertEqual((status, out), (2, ""))
        self.assertEqual(err.splitlines(), ["pmg explain: unknown rule or group `heap-inflaton`; did you mean heap-inflation, text-inflation?",
                                            "pmg explain: unknown rule or group `nope`", "pmg explain without a code lists every rule."])

    def test_the_suppression_comment_and_policy_entry_that_explain_prints_do_work(self):
        """The two lines are advice to copy, so they must be the syntax that the analysis reads."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "a.py").write_text("def load(cur):\n    return cur.fetchall()\n", encoding="utf-8")
            self.assertEqual(len(pmg("check", "a.py", cwd=root)[1].splitlines()), 1)
            (root / "a.py").write_text("def load(cur):\n    return cur.fetchall()  # memory-guardian: ignore[heap-inflation] the reason\n", encoding="utf-8")
            self.assertEqual(pmg("check", "a.py", cwd=root)[1], "")
            (root / "a.py").write_text("def load(cur):\n    return cur.fetchall()\n", encoding="utf-8")
            (root / ".memory-guardian.json").write_text('{"rules": {"heap-inflation": "off"}}', encoding="utf-8")
            self.assertEqual(pmg("check", "a.py", cwd=root), (0, "", "Files checked: 1. Findings: none. Result: pass.\n"))


class Profile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.script = self.root / "job.py"
        self.script.write_text("import json, sys\nprint(json.dumps({'argv': sys.argv[1:], 'path': sys.path}))\n"
                               "sys.exit(7)\n", encoding="utf-8")

    def test_profile_is_the_profiler_and_passes_every_argument_on(self):
        out_file = self.root / "out" / "profile.json"
        # --frames and -m are options of the profiler too: after the script they belong to the script.
        status, out, err = pmg("profile", "--memory", "off", "--memory-guard", "off", "--out", str(out_file),
                               str(self.script), "--frames", "9", "-m", "x", "--", "last", cwd=self.root)
        self.assertEqual(status, 7, err)                    # the exit status of the script
        self.assertEqual(json.loads(out)["argv"], ["--frames", "9", "-m", "x", "--", "last"])
        profile = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(profile["script"], str(self.script))
        self.assertEqual(profile["run"]["argv"], ["--frames", "9", "-m", "x", "--", "last"])
        # The command to repeat the run is the profiler's own file on this interpreter, not `pmg`.
        self.assertEqual(profile["run"]["command"][:2], [sys.executable, str(SOURCE / "pmg_profile.py")])

    def test_profile_reports_a_usage_error_of_the_profiler(self):
        status, out, err = pmg("profile", "--interval", "0", str(self.script))
        self.assertEqual((status, out), (2, ""))
        self.assertIn("--interval must be finite and positive", err)

    def paths(self, command, env):
        status, out, err = run(command + [str(self.script)], cwd=self.root, env=env)
        self.assertEqual(status, 7, err)
        return json.loads(out)["path"]

    def test_the_program_sees_the_import_path_that_plain_python_gives_it(self):
        """Installed, pmg_profile.py is in site-packages, a folder that is on sys.path already. The copy that
        Python puts first for the file it runs must go, or that folder comes before the standard library.
        PYTHONPATH stands in for site-packages here: it also puts the profiler's folder on the path."""
        guarded = [sys.executable, str(SOURCE / "pmg_profile.py"), "--memory", "off", "--out", str(self.root / "p.json")]
        expected = self.paths([sys.executable], ENVIRONMENT)
        self.assertEqual(expected.count(str(SOURCE)), 1)
        self.assertEqual(self.paths(guarded + ["--memory-guard", "off"], ENVIRONMENT), expected)
        self.assertEqual(self.paths(guarded, ENVIRONMENT), expected, "the guard starts the same file again")

    def test_from_a_checkout_the_program_can_still_import_the_diagnostic_helper(self):
        """Without PYTHONPATH the profiler's folder is on the path once, and it stays there."""
        plain = {key: value for key, value in ENVIRONMENT.items() if key != "PYTHONPATH"}
        profiler = [sys.executable, str(SOURCE / "pmg_profile.py"), "--memory", "off", "--memory-guard", "off",
                    "--out", str(self.root / "p.json")]
        path = self.paths(profiler, plain)
        self.assertEqual(path[:2], [str(self.root), str(SOURCE)])
        self.assertEqual(path[2:], self.paths([sys.executable], plain)[1:])


if __name__ == "__main__":
    unittest.main()
