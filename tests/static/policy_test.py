"""Project policy on the Python side: loading, suppression comments, levels, selection, pmg_check.py.

Run: python3 tests/static/policy_test.py
Both servers are compared on the same fixtures by tests/static/parity_test.py (policy_checks).
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "static"
CHECK = ROOT / "src" / "python" / "pmg_check.py"
sys.path.insert(0, str(ROOT / "src" / "python"))
from memory_guardian import rules
from memory_guardian.rules import policy

BAD_LEVEL = "level must be one of off, hint, info, warning, error"


def shape(line):
    """[location, level, code] of a line in the check command's concise format."""
    head, code = line.rsplit("  [", 1)
    location, level = head.split(" ")[:2]
    return [location, level.rstrip(":"), code.rstrip("]")]
FETCHALL = "def load(cur):\n    rows = cur.fetchall()\n    return rows\n"
TEXTS = json.loads((ROOT / "src" / "python" / "memory_guardian" / "messages.json").read_text(encoding="utf-8"))["_policy"]


def load(value):
    return policy.load(value if isinstance(value, str) else json.dumps(value))


class Loading(unittest.TestCase):
    def test_invalid_fixture_reports_every_problem_in_order_and_keeps_the_rest(self):
        loaded, problems = policy.load((FIXTURES / "policy_invalid.policy.json").read_text(encoding="utf-8"))
        expected = json.loads((FIXTURES / "policy_invalid.problems.json").read_text(encoding="utf-8"))
        self.assertEqual(problems, expected)
        # `ok-one` was first used by an item that was dropped, so a later item may use it.
        self.assertEqual(sorted(loaded.declared), ["policy.good", "policy.kept", "policy.ok-one"])
        self.assertEqual({call: [rule.id for rule in found] for call, found in loaded.by_call.items()},
                         {"pkg.kept": ["kept"], "pkg.reuse": ["ok-one"], "pkg.fn": ["good"]})
        self.assertEqual(loaded.blocking_calls, {"ok.name"})
        self.assertEqual(loaded.exclude, ("templates/*",))
        self.assertEqual(loaded.unbounded_queues, frozenset())
        self.assertEqual(loaded.levels, {"memory-swell": "info", "policy.kept": "error"})
        self.assertEqual(loaded.forbid, {"heap-inflation"})
        self.assertFalse(loaded.require_reason)

    def test_valid_fixture_has_no_problem(self):
        loaded, problems = policy.load((FIXTURES / "policy_cases.policy.json").read_text(encoding="utf-8"))
        self.assertEqual(problems, [])
        self.assertTrue(loaded.require_reason)
        self.assertEqual(loaded.forbid, {"heap-inflation", "policy.requests-timeout"})
        self.assertEqual([rule.id for rule in loaded.by_call["mycorp.db.raw"]], ["no-raw-sql"])
        self.assertEqual(loaded.by_call["mycorp.db.query"][0].arguments, ("limit", "offset"))

    def test_the_editor_schema_lists_every_rule_and_group_and_accepts_the_fixture(self):
        # The schema gives completion in the editor; the loaders decide what is valid. A rule added
        # to messages.json must be added to the schema's list, and nothing else may be listed.
        schema = json.loads((ROOT / "schemas" / "memory-guardian-policy.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(set(schema["properties"]["rules"]["properties"]), policy.BUILT_IN_SELECTORS)
        self.assertEqual(set(schema["properties"]) - {"$schema"},
                         {"version", "rules", "suppression", "names", "disallowed_calls", "required_arguments", "exclude"})
        self.assertEqual(set(schema["definitions"]["level"]["enum"]), set(policy.LEVELS))

    def test_an_empty_object_is_the_empty_policy(self):
        self.assertEqual(load({}), (policy.EMPTY, []))

    def test_text_that_is_not_a_json_object(self):
        for text in ("", "{", '{"rules": ', '{"version": NaN}', '{"version": Infinity}', "{'rules': {}}",
                     "\ufeff{}", '{"rules": {},}'):
            self.assertEqual(policy.load(text), (policy.EMPTY, ["the file is not valid JSON"]), text)
        for text in ("[]", '["rules"]', '"text"', "1", "null", "true"):
            self.assertEqual(policy.load(text), (policy.EMPTY, ["the top level must be an object"]), text)

    def test_json_that_the_rust_parser_rejects_is_rejected_here_too(self):
        # Measured on the Rust server (serde_json): a lone surrogate escape, a number outside the
        # float range and a 128th level of nesting are errors. The json module accepts all three.
        not_json = (policy.EMPTY, ["the file is not valid JSON"])
        nested = lambda depth: '{"x": ' + "[" * depth + "]" * depth + "}"   # depth lists inside the top-level object
        for text in ('{"x": "\\ude00"}', '{"\\ud800": 1}', '{"x": ["\\ud800A"]}', '{"x": 1e999}', '{"x": -1.8e308}',
                     '{"x": 1' + "0" * 309 + "}", nested(127), nested(5000),
                     '{"x": ' + '{"k": ' * 127 + "1" + "}" * 127 + "}"):
            self.assertEqual(policy.load(text), not_json, text[:40])
        for text in ('{"x": "\\ud83d\\ude00"}', '{"x": 1.7976931348623157e308}', '{"x": 1' + "0" * 308 + "}",
                     '{"x": 1e-999}', nested(126)):
            self.assertEqual(policy.load(text), (policy.EMPTY, ["unknown key `x`"]), text[:40])

    def test_version_must_be_the_integer_one(self):
        self.assertEqual(load({"version": 1})[1], [])
        for text in ('{"version": 1.0}', '{"version": true}', '{"version": "1"}', '{"version": null}',
                     '{"version": 2}', '{"version": 0}'):
            self.assertEqual(policy.load(text)[1], ["`version` must be 1"], text)

    def test_wrong_container_types(self):
        self.assertEqual(load({"disallowed_calls": {}, "required_arguments": "x", "names": [], "rules": [],
                               "suppression": 1})[1],
                         ["`disallowed_calls` must be a list", "`required_arguments` must be a list",
                          "`names` must be an object", "`rules` must be an object", "`suppression` must be an object"])
        self.assertEqual(load({"suppression": {"forbid": "heap-inflation"}})[1],
                         ["`suppression.forbid` must be a list of rule codes or groups"])
        self.assertEqual(load({"rules": {"heap-inflation": None, "memory-swell": ["off"]}})[1],
                         [f"`rules.heap-inflation`: {BAD_LEVEL}", f"`rules.memory-swell`: {BAD_LEVEL}"])

    def test_selectors_name_codes_groups_and_declared_rules(self):
        loaded, problems = load({
            "disallowed_calls": [{"id": "a", "call": "x.y"}],
            "rules": {"heap-inflation": "off", "single-thread-stall": "error", "policy": "hint",
                      "policy.a": "info", "policy.b": "info", "memory": "off", "Heap-Inflation": "off"},
            "suppression": {"forbid": ["policy", "policy.a", "task-retention", "policy.b"]}})
        self.assertEqual(problems, ["`rules`: unknown rule or group `Heap-Inflation`",
                                    "`rules`: unknown rule or group `memory`",
                                    "`rules`: unknown rule or group `policy.b`",
                                    "`suppression.forbid`: unknown rule or group `policy.b`"])
        self.assertEqual(loaded.forbid, {"policy", "policy.a", "task-retention"})

    def test_names_ids_and_arguments_are_ascii(self):
        problems = load({
            "disallowed_calls": [{"id": "-a", "call": "x"}, {"id": "", "call": "x"}, {"id": "a_b", "call": "x"},
                                 {"id": "ok", "call": "pkg..fn"}, {"id": "ok", "call": ".fn"},
                                 {"id": "ok", "call": "café.fn"}, {"id": "ok", "call": "pkg.fn\n"},
                                 {"id": "0-9-a", "call": "_a._b9"}],
            "required_arguments": [{"id": "r", "call": "x", "arguments": ["a", 1]},
                                   {"id": "r", "call": "x", "arguments": "a"},
                                   {"id": "r", "call": "x", "arguments": ["a.b"]},
                                   {"id": "r", "call": "x"},
                                   {"id": "r", "call": "x", "arguments": ["_a", "b9"]}]})[1]
        bad_id = "must be lowercase letters, digits and hyphens"
        bad_call = "must be a dotted name such as `package.function`"
        bad_arguments = "must be a non-empty list of argument names"
        self.assertEqual(problems, [
            f"`disallowed_calls[0].id` {bad_id}", f"`disallowed_calls[1].id` {bad_id}",
            f"`disallowed_calls[2].id` {bad_id}", f"`disallowed_calls[3].call` {bad_call}",
            f"`disallowed_calls[4].call` {bad_call}", f"`disallowed_calls[5].call` {bad_call}",
            f"`disallowed_calls[6].call` {bad_call}",
            f"`required_arguments[0].arguments` {bad_arguments}", f"`required_arguments[1].arguments` {bad_arguments}",
            f"`required_arguments[2].arguments` {bad_arguments}", f"`required_arguments[3].arguments` {bad_arguments}"])

    def test_no_shape_makes_load_raise(self):
        odd = [None, True, 1, 1.5, "x", [], [1], {}, {"a": 1}, [[]], {"id": []}, [{"id": {}, "call": [], "level": {}}]]
        for key in ("version", "rules", "suppression", "names", "disallowed_calls", "required_arguments"):
            for value in odd:
                for wrapped in (value, {"require_reason": value, "forbid": value}, {"forbid": [value]},
                                {"blocking_calls": value, "unbounded_queues": [value]}, {"heap-inflation": value},
                                [{"id": value, "call": value, "arguments": value, "message": value, "level": value}],
                                [{"id": "a", "call": "b.c", "arguments": [value]}]):
                    loaded, problems = load({key: wrapped})
                    self.assertIsInstance(loaded, policy.Policy)
                    self.assertTrue(all(isinstance(problem, str) for problem in problems))


class Starter(unittest.TestCase):
    def test_the_starter_snippet_of_the_schema_is_a_policy_without_problems(self):
        """The editor offers it in an empty .memory-guardian.json; it must load as it is inserted."""
        schema = json.loads((ROOT / "schemas" / "memory-guardian-policy.schema.json").read_text(encoding="utf-8"))
        snippets = schema["defaultSnippets"]
        self.assertEqual([snippet["label"] for snippet in snippets], ["Starter policy"])
        for snippet in snippets:
            text = re.sub(r"\$\{\d+:([^}]*)\}", r"\1", json.dumps(snippet["body"]))   # ${1:value} -> value
            self.assertNotIn("${", text)
            loaded, problems = policy.load(text)
            self.assertEqual(problems, [])
            self.assertEqual((loaded.levels, loaded.require_reason, sorted(loaded.declared)),
                             ({"heap-inflation": "error"}, True, ["policy.subprocess-timeout"]))
            found = rules.analyze("import subprocess\nsubprocess.run(cmd)\nrows = cur.fetchall()\n", "file:///a.py", {},
                                  loaded)
            self.assertEqual([(d.code, int(d.severity)) for d in found],
                             [("policy.subprocess-timeout", 2), ("heap-inflation", 1)])


class SuppressionComments(unittest.TestCase):
    def test_parse(self):
        marker = "x = f()  # memory-guardian: ignore"
        for line, expected in (
                ("x = f()  # a comment", None),
                (marker, (None, False)),
                (marker + "   \t", (None, False)),
                (marker + " cursor is small", (None, True)),
                (marker + "d", (None, True)),
                (marker + " [heap-inflation]", (None, True)),              # brackets must follow at once
                (marker + "[heap-inflation]", (["heap-inflation"], False)),
                (marker + "[heap-inflation] \t ", (["heap-inflation"], False)),
                (marker + "[heap-inflation] why", (["heap-inflation"], True)),
                (marker + "[ a ,\tb,, c.d ]x", (["a", "b", "c.d"], True)),
                (marker + "[]", ([], False)),
                (marker + "[ , ] because", ([], True)),
                (marker + "[a, b", (["a", "b"], False)),                  # no `]`: no reason
                (marker + "[a] ] x", (["a"], True)),
                (marker + "[a] ", (["a"], True)),                    # only spaces and tabs are trimmed
                (marker + " # memory-guardian: ignore[a]", (None, True)),  # the first marker decides
        ):
            self.assertEqual(policy.parse_suppression(line), expected, line)

    def test_what_a_comment_does_to_a_finding(self):
        bare, reasoned = "# memory-guardian: ignore", "# memory-guardian: ignore small input"
        named = "# memory-guardian: ignore[memory-swell.list-copy, heap-inflation] small input"
        grouped = "# memory-guardian: ignore[memory-swell]"
        needs_reason, forbidden = TEXTS["suppression-needs-reason"], TEXTS["suppression-forbidden"]
        empty = policy.EMPTY
        strict = load({"suppression": {"require_reason": True, "forbid": ["heap-inflation", "single-thread-stall"]}})[0]
        for used, code, line, expected in (
                (empty, "heap-inflation", bare, True),
                (empty, "heap-inflation", named, True),
                (empty, "memory-swell.list-arg", named, ""),
                (empty, "memory-swell.list-arg", grouped, True),
                (empty, "memory-swell", grouped, True),
                (empty, "heap-inflation", "# memory-guardian: ignore[]", ""),
                (empty, "heap-inflation", "# no marker", ""),
                (strict, "memory-swell.list-copy", bare, needs_reason),
                (strict, "memory-swell.list-copy", grouped, needs_reason),
                (strict, "memory-swell.list-copy", reasoned, True),
                (strict, "memory-swell.list-copy", named, True),
                (strict, "pointer-chasing", named, ""),
                (strict, "heap-inflation", bare, forbidden),               # forbidden is checked first
                (strict, "heap-inflation", named, forbidden),
                (strict, "single-thread-stall.async-blocking", reasoned, forbidden),
        ):
            self.assertEqual(used.suppressed(code, line), expected, (code, line))


class Levels(unittest.TestCase):
    def test_exact_code_then_group_then_default(self):
        loaded = load({"rules": {"memory-swell": "hint", "memory-swell.list-arg": "off", "heap-inflation": "error"}})[0]
        self.assertEqual([loaded.level(code) for code in (
            "memory-swell.list-arg", "memory-swell.list-copy", "heap-inflation", "pointer-chasing")],
            ["off", "hint", "error", None])
        self.assertIsNone(policy.EMPTY.level("heap-inflation"))

    def test_declared_rule_levels(self):
        rule = {"call": "pkg.fn"}
        base = {"disallowed_calls": [dict(rule, id="plain"), dict(rule, id="own", level="hint")]}
        self.assertEqual([load(base)[0].level(code) for code in ("policy.plain", "policy.own")], ["warning", "hint"])
        grouped = load(dict(base, rules={"policy": "info"}))[0]
        self.assertEqual([grouped.level(code) for code in ("policy.plain", "policy.own")], ["info", "info"])
        exact = load(dict(base, rules={"policy": "info", "policy.own": "off"}))[0]
        self.assertEqual([exact.level(code) for code in ("policy.plain", "policy.own")], ["info", "off"])


class Analysis(unittest.TestCase):
    def test_rules_and_checker_do_not_load_server_dependencies(self):
        # Use the real checkout, where bundled packages may be present, in a fresh interpreter.
        program = """
import sys
from dataclasses import asdict
sys.path.insert(0, sys.argv[1])
before = sys.path.copy()
from memory_guardian import rules
import pmg_check
diagnostic, = rules.analyze("rows = cur.fetchall()")
assert isinstance(diagnostic, rules.Diagnostic)
assert asdict(diagnostic)["range"]["start"] == {"line": 0, "character": 11}
assert sys.path == before, sys.path
assert "memory_guardian.check" in sys.modules
unexpected = {"_vendor", "lsprotocol", "pygls", "guardian_server", "memory_guardian.lsp"} & sys.modules.keys()
assert not unexpected, unexpected
"""
        subprocess.run([sys.executable, "-I", "-S", "-c", program, str(CHECK.parent)], check=True, timeout=30)

    def rows(self, source, loaded=None, uri="file:///t.py"):
        diagnostics = rules.analyze(source, uri, {}, loaded)
        return [(d.range.start.line, d.code, int(d.severity), d.data["level_source"], d.message) for d in diagnostics]

    def test_no_policy_and_the_empty_policy_are_the_same(self):
        source = FETCHALL + "more = cur.fetchall()  # memory-guardian: ignore\n"
        without = rules.analyze(source, "file:///t.py", {})
        self.assertEqual(without, rules.analyze(source, "file:///t.py", {}, policy.EMPTY))
        self.assertEqual(without, rules.analyze(source, "file:///t.py", {}, load({})[0]))
        self.assertEqual([(d.range.start.line, d.code, int(d.severity)) for d in without], [(1, "heap-inflation", 2)])
        data = without[0].data
        self.assertEqual((data["schema_version"], data["severity"], data["level_source"]), (3, 2, "default"))

    def test_levels_change_severity_and_off_removes(self):
        self.assertEqual(self.rows(FETCHALL, load({"rules": {"heap-inflation": "off"}})[0]), [])
        for level, severity in (("error", 1), ("warning", 2), ("info", 3), ("hint", 4)):
            (row,) = self.rows(FETCHALL, load({"rules": {"heap-inflation": level}})[0])
            self.assertEqual(row[:4], (1, "heap-inflation", severity, "policy"))
        diagnostics = rules.analyze(FETCHALL, "file:///t.py", {}, load({"rules": {"heap-inflation": "hint"}})[0])
        self.assertEqual(diagnostics[0].data["severity"], 4)

    def test_codes_in_brackets_work_without_a_policy(self):
        source = ("def load(cur, out):\n"
                  "    for row in list(cur.fetchall()):  # memory-guardian: ignore[heap-inflation]\n"
                  "        out.append(row)\n")
        self.assertEqual([row[1] for row in self.rows(source)], ["memory-swell.list-copy"])
        self.assertEqual(self.rows(source.replace("[heap-inflation]", "[heap-inflation, memory-swell]")), [])
        self.assertEqual(self.rows(source.replace("[heap-inflation]", "")), [])

    def test_a_form_feed_or_line_separator_does_not_move_the_suppression_comment(self):
        # str.splitlines splits on these characters and `ast` does not, so every later line was read
        # one line off: the finding on `a` was reported and the one on `b` suppressed.
        for extra in ("\x0c\n", "s = 'a\u2028b'\n", "# section \x0b break\n", "t = '\x85\x1c'\n"):
            source = ("import x\n" + extra + "def f(cur):\n"
                      "    a = cur.fetchall()  # memory-guardian: ignore reason\n"
                      "    b = cur.fetchall()\n")
            (found,) = rules.analyze(source, "file:///t.py", {})
            self.assertEqual((found.range.start.line, found.range.start.character, found.range.end.character),
                             (4, 12, 20), repr(extra))

    def test_calls_in_annotations_and_decorators(self):
        loaded = load({"disallowed_calls": [{"id": "no-depends", "call": "fastapi.Depends"},
                                            {"id": "no-lru", "call": "functools.lru_cache"}],
                       "required_arguments": [{"id": "field-desc", "call": "pydantic.Field",
                                               "arguments": ["description"]}]})[0]
        source = ("import functools\n"
                  "from typing import Annotated\n"
                  "from fastapi import Depends\n"
                  "from pydantic import BaseModel, Field\n"
                  "def endpoint(db: Annotated[int, Depends(open)], *rest: Depends(), key: Depends() = 1, **more: Depends()):\n"
                  "    return db\n"
                  "class M(BaseModel):\n"
                  "    x: Annotated[int, Field(gt=0)]\n"
                  "    y: Annotated[int, Field(gt=0)] = 1\n"
                  "    z: int = Field(gt=0)\n"
                  "@functools.lru_cache(maxsize=None)\n"
                  "def cached(v):\n"
                  "    return v\n")
        rows = self.rows(source, loaded)
        self.assertEqual([(row[0], row[1]) for row in rows],
                         [(4, "policy.no-depends")] * 4
                         + [(7, "policy.field-desc"), (8, "policy.field-desc"), (9, "policy.field-desc"),
                            # Two findings start at the decorator: the declared rule is published first,
                            # as in the Rust server (the parity test compares the order too).
                            (10, "policy.no-lru"), (10, "memory-swell.unbounded-cache")])

    def test_off_wins_over_a_forbidden_suppression(self):
        loaded = load({"rules": {"heap-inflation": "off"}, "suppression": {"forbid": ["heap-inflation"]}})[0]
        self.assertEqual(self.rows(FETCHALL.replace("fetchall()", "fetchall()  # memory-guardian: ignore"), loaded), [])

    def test_rejected_suppression_is_said_in_the_message(self):
        strict = load({"suppression": {"require_reason": True, "forbid": ["memory-swell"]}})[0]
        source = ("def load(cur, out):\n"
                  "    for row in list(cur.fetchall()):  # memory-guardian: ignore\n"
                  "        out.append(row)\n")
        by_code = {row[1]: row[4] for row in self.rows(source, strict)}
        self.assertTrue(by_code["heap-inflation"].endswith(TEXTS["suppression-needs-reason"]))
        self.assertTrue(by_code["memory-swell.list-copy"].endswith(TEXTS["suppression-forbidden"]))
        plain = {row[1]: row[4] for row in self.rows(source.replace("  # memory-guardian: ignore", ""), strict)}
        self.assertEqual(by_code["heap-inflation"], plain["heap-inflation"] + TEXTS["suppression-needs-reason"])

    def test_declared_rules(self):
        loaded = load({
            "rules": {"io-wait": "off"},     # the built-in io-wait.http-no-timeout would also report these calls
            "disallowed_calls": [{"id": "no-eval", "call": "eval", "level": "error"},
                                 {"id": "also-eval", "call": "eval", "message": "Second {rule}."}],
            "required_arguments": [{"id": "timeout", "call": "requests.get", "arguments": ["timeout", "verify"]},
                                   {"id": "off", "call": "requests.get", "arguments": ["x"], "level": "off"}]})[0]
        source = ("import requests\n"
                  "from requests import get\n"
                  "def run(options, requests_like):\n"
                  "    eval('1')\n"
                  "    requests.get('u', verify=True)\n"
                  "    get('u', timeout=1, verify=False)\n"
                  "    get('u', **options)\n"
                  "    requests_like.get('u')\n"
                  "    requests.post('u')\n")
        self.assertEqual(self.rows(source, loaded), [
            (3, "policy.no-eval", 1, "policy", "run() — Project policy `no-eval`: eval() is not allowed in this project."),
            (3, "policy.also-eval", 2, "policy", "run() — Project policy `also-eval`: Second {rule}."),
            (4, "policy.timeout", 2, "policy",
             "run() — Project policy `timeout`: requests.get() must pass `timeout=`."),
        ])
        (diagnostic,) = rules.analyze("import requests\nrequests.get('u')\n", "file:///t.py", {}, loaded)
        self.assertEqual(diagnostic.message, "Project policy `timeout`: requests.get() must pass `timeout=`, `verify=`.")
        self.assertEqual((diagnostic.range.start.character, diagnostic.range.end.character), (0, 12))
        self.assertEqual((diagnostic.data["evidence"]["strength"], diagnostic.data["fix_safety"]), ("syntactic", "manual"))
        self.assertIsNone(diagnostic.related_information)

    def test_name_lists_extend_two_rules(self):
        loaded = load({"names": {"blocking_calls": ["mycorp.http.fetch"], "unbounded_queues": ["mycorp.q.Work"]}})[0]
        source = ("from mycorp.http import fetch\n"
                  "from mycorp.q import Work\n"
                  "jobs = Work()\n"
                  "sized = Work(5)\n"
                  "async def handler(url):\n"
                  "    return fetch(url)\n"
                  "def plain(url):\n"
                  "    return fetch(url)\n")
        self.assertEqual(self.rows(source), [])
        self.assertEqual([row[:4] for row in self.rows(source, loaded)],
                         [(2, "memory-swell.unbounded-queue", 3, "default"),
                          (5, "single-thread-stall.async-blocking", 2, "default")])


class Selection(unittest.TestCase):
    def test_entries_of_another_shape_are_skipped(self):
        good = {"uri": "file:///repo/", "path": "repo/.memory-guardian.json", "text": "{"}
        for options in (None, {}, "x", 3, [None, 1, "x", [], {}, {"uri": 1, "path": "p", "text": "{}"},
                                         {"uri": "u", "path": "p"}, {"uri": "u", "path": None, "text": "{}"}]):
            self.assertEqual(policy.from_options(options), [])
        (entry,) = policy.from_options([None, good])
        self.assertEqual((entry.uri, entry.path, entry.problems), ("file:///repo", good["path"], ["the file is not valid JSON"]))
        self.assertEqual(policy.notice(entry),
                         "Python Memory Guardian policy repo/.memory-guardian.json: the file is not valid JSON")

    def test_the_nearest_folder_wins(self):
        def entry(uri, level):
            return {"uri": uri, "path": uri, "text": json.dumps({"rules": {"heap-inflation": level}})}
        entries = policy.from_options([entry("file:///repo", "hint"), entry("file:///repo/pkg///", "error"),
                                       entry("file:///repo/pkg", "info")])
        for uri, level in (("file:///repo/a.py", "hint"), ("file:///repo/pkg/a.py", "error"),
                           ("file:///repo/pkg/deep/a.py", "error"), ("file:///repo/pkgs/a.py", "hint"),
                           ("file:///repo", "hint"), ("file:///repository/a.py", None),
                           ("file:///other/a.py", None), ("untitled:Untitled-1", None)):
            self.assertEqual(policy.select(entries, uri).level("heap-inflation"), level, uri)
        self.assertIs(policy.select([], "file:///repo/a.py"), policy.EMPTY)


class CommandLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
        return path

    def check(self, *arguments, command=None):
        """(exit status, lines on stdout, lines on stderr without the last two). The last line of
        stderr, which states the result, is kept in `self.result` (None after a usage error). The hint
        before it, printed after findings in the concise format, is kept in `self.hint` (else None)."""
        run = subprocess.run(command or [sys.executable, str(CHECK), *arguments], cwd=self.root, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120)
        err = run.stderr.splitlines()
        self.result = err.pop() if err and err[-1].startswith("Files checked: ") else None
        self.hint = err.pop() if err and err[-1].startswith("Each line is a summary.") else None
        return run.returncode, run.stdout.splitlines(), err

    def test_levels_decide_the_exit_status(self):
        self.write("clean.py", "x = 1\n")
        self.write("a.py", FETCHALL)
        self.assertEqual(self.check("clean.py"), (0, [], []))
        status, out, err = self.check("a.py")
        self.assertEqual((status, err, len(out)), (0, [], 1))
        self.assertEqual(out[0], "a.py:2:16: warning: load() \u203a `cur` \u2014 " + rules.messages.MESSAGES["heap-inflation"]["short"]
                         + "  [heap-inflation]")
        self.assertEqual(self.check("--fail-on", "warning", "a.py")[0], 1)
        self.assertEqual(self.check("--fail-on", "hint", "a.py")[0], 1)
        self.assertEqual(self.check("--fail-on", "hint", "clean.py")[0], 0)

    def test_the_nearest_policy_file_applies_to_each_file(self):
        self.write(".memory-guardian.json", {"rules": {"heap-inflation": "error"}})
        self.write("pkg/sub/.memory-guardian.json", {"rules": {"heap-inflation": "off"}})
        for name in ("pkg/b.py", "pkg/a.py", "pkg/sub/c.py", "pkg/.hidden/d.py", "pkg/node_modules/e.py",
                     "pkg/venv/f.py", "pkg/__pycache__/g.py", "pkg/notes.txt"):
            self.write(name, FETCHALL)
        status, out, err = self.check("pkg")
        self.assertEqual((status, err), (1, []))
        self.assertEqual([shape(line) for line in out],
                         [[os.path.join("pkg", "a.py") + ":2:16:", "error", "heap-inflation"],
                          [os.path.join("pkg", "b.py") + ":2:16:", "error", "heap-inflation"]])
        # A file named on the command line is analysed even inside a skipped folder; it is listed once.
        status, out, err = self.check("pkg", os.path.join("pkg", "venv", "f.py"), os.path.join("pkg", "a.py"))
        self.assertEqual((status, len(out)), (1, 3))

    def test_policy_option_replaces_the_nearest_file(self):
        self.write(".memory-guardian.json", {"rules": {"heap-inflation": "error"}})
        relaxed = self.write("relaxed.json", {"rules": {"heap-inflation": "hint"}})
        self.write("a.py", FETCHALL)
        self.assertEqual(self.check("a.py")[0], 1)
        status, out, err = self.check("--policy", str(relaxed), "a.py")
        self.assertEqual((status, err), (0, []))
        self.assertTrue(out[0].startswith("a.py:2:16: hint: ") and out[0].endswith("  [heap-inflation]"), out)

    def test_fail_on_orders_the_four_levels(self):
        self.write("a.py", FETCHALL)
        ranks = ["hint", "info", "warning", "error"]
        for found in ranks:
            self.write(".memory-guardian.json", {"rules": {"heap-inflation": found}})
            for limit in ranks:
                self.assertEqual(self.check("--fail-on", limit, "a.py")[0],
                                 1 if ranks.index(found) >= ranks.index(limit) else 0, (found, limit))

    def test_a_policy_file_with_a_byte_order_mark_is_read(self):
        self.write("a.py", FETCHALL)
        (self.root / ".memory-guardian.json").write_bytes(b"\xef\xbb\xbf" + b'{"rules": {"heap-inflation": "error"}}')
        status, out, err = self.check("a.py")
        self.assertEqual((status, err), (1, []))
        self.assertTrue(": error: " in out[0] and out[0].endswith("  [heap-inflation]"), out)

    def test_an_empty_policy_option_is_an_error_not_the_nearest_file(self):
        self.write(".memory-guardian.json", {"rules": {"heap-inflation": "error"}})
        self.write("a.py", FETCHALL)
        status, out, err = self.check("--policy", "", "a.py")
        self.assertEqual(status, 2)
        self.assertTrue(": warning: " in out[0] and out[0].endswith("  [heap-inflation]"), out)     # analysed under the empty policy
        self.assertTrue(err[0].startswith(": the file cannot be read ("), err)

    def test_one_line_per_finding_and_columns_in_characters(self):
        self.write(".memory-guardian.json", {"disallowed_calls": [
            {"id": "no-eval", "call": "eval", "message": "first line\nother.py:9:9: error fake-code second line"}]})
        self.write("a.py", "s = '\U0001F600\u00e9'; x = eval('1')\n")
        status, out, err = self.check("--fail-on", "warning", "a.py")
        self.assertEqual((status, err), (1, []))
        self.assertEqual(out, ["a.py:1:15: warning: Project policy `no-eval`: first line "
                               "other.py:9:9: error fake-code second line  [policy.no-eval]"])
        self.assertEqual(self.check("--format", "full", "a.py")[1],
                         ["a.py:1:15: warning policy.no-eval Project policy `no-eval`: first line "
                          "other.py:9:9: error fake-code second line"])
        rows = json.loads("\n".join(self.check("--format", "json", "a.py")[1]))
        self.assertEqual((rows[0]["column"], rows[0]["end_column"]), (15, 19))
        self.assertIn("first line\nother.py", rows[0]["message"])      # JSON keeps the message as written
        self.assertEqual(rows[0]["summary"], rows[0]["message"], "a declared rule has one text for both")

    def test_the_three_formats_of_one_finding(self):
        """concise (the default): the rule's short text and the code last. full, and its earlier name
        text: the code first and the whole message, as before. json: both texts. The hint that names
        --format full follows concise findings only, and this launcher names no explain command."""
        self.write("a.py", FETCHALL)
        short = rules.messages.MESSAGES["heap-inflation"]["short"]
        status, concise, err = self.check("a.py")
        self.assertEqual((status, err), (0, []))
        self.assertEqual(concise, self.check("--format", "concise", "a.py")[1])
        self.assertEqual(concise, [f"a.py:2:16: warning: load() \u203a `cur` \u2014 {short}  [heap-inflation]"])
        self.assertEqual(self.hint, "Each line is a summary. --format full prints the whole message of each finding.")
        status, full, err = self.check("--format", "full", "a.py")
        self.assertEqual((status, err, self.hint, len(full)), (0, [], None, 1))
        self.assertTrue(full[0].startswith("a.py:2:16: warning heap-inflation load() \u203a `cur` \u2014 \u26a0\ufe0f Heap Inflation candidate"), full)
        self.assertGreater(len(full[0]), 3 * len(concise[0]))
        self.assertEqual(self.check("--format", "text", "a.py")[1], full)
        (row,) = json.loads("\n".join(self.check("--format", "json", "a.py")[1]))
        self.assertIsNone(self.hint)
        self.assertEqual(row["summary"], f"load() \u203a `cur` \u2014 {short}")
        self.assertTrue(full[0].endswith(row["message"]) and row["message"] != row["summary"])
        self.write("clean.py", "x = 1\n")
        self.check("clean.py")
        self.assertIsNone(self.hint, "no finding, no hint")

    def test_a_refused_suppression_is_explained_in_the_concise_line_too(self):
        self.write(".memory-guardian.json", {"suppression": {"require_reason": True}})
        self.write("a.py", FETCHALL.replace("fetchall()", "fetchall()  # memory-guardian: ignore"))
        status, out, err = self.check("a.py")
        self.assertTrue(out[0].endswith(TEXTS["suppression-needs-reason"] + "  [heap-inflation]"), out)

    def test_a_file_named_twice_is_analysed_once(self):
        self.write("pkg/a.py", FETCHALL)
        status, out, err = self.check("pkg/a.py", os.path.join(".", "pkg", "a.py"), str(self.root / "pkg" / "a.py"), "pkg")
        self.assertEqual((status, err, len(out)), (0, [], 1))

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "needs a folder that this user cannot list")
    def test_a_folder_that_cannot_be_listed_fails_the_run(self):
        self.write(".memory-guardian.json", {"rules": {"heap-inflation": "error"}})
        locked = self.write("sub/a.py", FETCHALL).parent
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o755)
        status, out, err = self.check(".")
        self.assertEqual((status, out), (2, []))
        self.assertTrue(err[0].startswith(os.path.join(".", "sub") + ": not analysed ("), err)

    def test_json_output(self):
        self.write(".memory-guardian.json", {"disallowed_calls": [{"id": "no-eval", "call": "eval", "level": "error"}]})
        self.write("a.py", "eval('1')\n")
        status, out, err = self.check("--format", "json", ".")
        self.assertEqual((status, err), (1, []))
        self.assertEqual(json.loads("\n".join(out)), [{
            "path": "a.py", "line": 1, "column": 1, "end_line": 1, "end_column": 5, "level": "error",
            "code": "policy.no-eval", "summary": "Project policy `no-eval`: eval() is not allowed in this project.",
            "message": "Project policy `no-eval`: eval() is not allowed in this project."}])
        self.write("a.py", "x = 1\n")
        self.assertEqual(self.check("--format", "json", "a.py"), (0, ["[]"], []))

    def test_problems_exit_with_two_and_the_rest_is_still_analysed(self):
        bad = self.write("bad/.memory-guardian.json",
                         {"rules": {"heap-inflation": "error", "nope": "off"}, "surprise": 1})
        self.write("bad/a.py", FETCHALL)
        self.write("broken.py", "def (:\n")
        self.write("other.py", FETCHALL)
        status, out, err = self.check("bad", "broken.py", "other.py", "missing.py")
        self.assertEqual(status, 2)
        self.assertEqual([shape(line) for line in out],
                         [[os.path.join("bad", "a.py") + ":2:16:", "error", "heap-inflation"],
                          ["other.py:2:16:", "warning", "heap-inflation"]])
        self.assertEqual(err[:3], ["missing.py: not analysed (no such file or folder)",
                                   f"{bad}: `rules`: unknown rule or group `nope`", f"{bad}: unknown key `surprise`"])
        self.assertEqual(len(err), 4)       # the text after the line number is the interpreter's
        self.assertTrue(err[3].startswith("broken.py: not analysed (syntax error at line 1: "), err)
        self.assertEqual(self.result, "Files checked: 3. Findings: error 1, warning 1. "
                                      "Result: not complete, 4 problems above.")
        status, out, err = self.check("--policy", "absent.json", "other.py")
        self.assertEqual((status, len(out), len(err)), (2, 1, 1))
        self.assertTrue(err[0].startswith("absent.json: the file cannot be read ("), err)
        self.write("not-json.json", "{")
        self.assertEqual(self.check("--policy", "not-json.json", "other.py")[::2],
                         (2, ["not-json.json: the file is not valid JSON"]))

    def test_exclude_leaves_out_files_and_folders(self):
        self.write("pkg/a.py", FETCHALL)
        self.write("pkg/tests/test_a.py", FETCHALL)
        self.write("pkg/a_test.py", FETCHALL)
        self.write("templates/{{name}}/debug.py", "from {{ x }} import y\n")   # not Python until rendered
        status, out, err = self.check("--fail-on", "warning", ".")
        self.assertEqual((status, len(out)), (2, 3))
        status, out, err = self.check("--fail-on", "warning", "--exclude", "tests", "--exclude", "*_test.py",
                                      "--exclude", "templates/*", ".")
        self.assertEqual((status, err), (1, []))
        self.assertEqual([line.split(":")[0] for line in out], [os.path.join("pkg", "a.py")])
        # Relative to the folder searched: `pkg/tests` from the top, `tests` from inside pkg.
        self.assertEqual(len(self.check("--exclude", "pkg/tests", "--exclude", "templates", ".")[1]), 2)
        self.assertEqual(len(self.check("--exclude", "tests", "pkg")[1]), 2)
        # A file named on the command line is left out too, relative to the current folder.
        self.assertEqual(self.check("--exclude", "*_test.py", os.path.join("pkg", "a_test.py"))[1], [])

    def test_the_policy_exclude_list_applies_relative_to_its_folder(self):
        self.write("pkg/a.py", FETCHALL)
        self.write("pkg/tests/test_a.py", FETCHALL)
        self.write("pkg/.memory-guardian.json", {"exclude": ["tests"]})
        self.write("templates/{{name}}/debug.py", "from {{ x }} import y\n")
        self.write(".memory-guardian.json", {"exclude": ["templates/*"]})
        status, out, err = self.check("--fail-on", "warning", ".")
        self.assertEqual((status, err), (1, []))
        self.assertEqual([line.split(":")[0] for line in out], [os.path.join("pkg", "a.py")])
        self.assertEqual(self.result, "Files checked: 1. Excluded by the policy: 2. Findings: warning 1. "
                                      "Result: fail, 1 at or above warning.")
        # pre-commit passes changed files by name; the policy still leaves them out.
        self.assertEqual(self.check(os.path.join("pkg", "tests", "test_a.py"))[1], [])
        self.write(".memory-guardian.json", {"exclude": "templates"})
        self.assertIn(f"{self.root / '.memory-guardian.json'}: `exclude` must be a list of glob patterns",
                      self.check(".")[2])

    def test_usage_errors_exit_with_two(self):
        self.write("a.py", "x = 1\n")
        self.assertEqual(self.check("--fail-on", "off", "a.py")[0], 2)
        self.assertEqual(self.result, None)
        self.assertEqual(self.check("--format", "xml", "a.py")[0], 2)

    def test_without_a_path_the_current_folder_is_checked(self):
        self.assertEqual(self.check(), (0, [], []))
        self.assertEqual(self.result, "Files checked: 0. Findings: none. Result: pass.")
        self.write("pkg/a.py", FETCHALL)
        status, out, err = self.check("--fail-on", "warning")
        self.assertEqual((status, err, len(out)), (1, [], 1))
        self.assertTrue(out[0].startswith(os.path.join("pkg", "a.py") + ":2:16: warning: "), out)

    def test_the_last_line_states_the_result(self):
        self.write("a.py", FETCHALL)
        self.write("b.py", "x = 1\n")
        self.assertEqual(self.check("a.py", "b.py")[0], 0)
        self.assertEqual(self.result, "Files checked: 2. Findings: warning 1. Result: pass, none at or above error.")
        self.assertEqual(self.check("--fail-on", "info", ".")[0], 1)
        self.assertEqual(self.result, "Files checked: 2. Findings: warning 1. Result: fail, 1 at or above info.")
        self.assertEqual(self.check("--format", "json", "b.py"), (0, ["[]"], []))
        self.assertEqual(self.result, "Files checked: 1. Findings: none. Result: pass.")
        self.assertEqual(self.check("b.py", "absent.py")[0], 2)
        self.assertEqual(self.result, "Files checked: 1. Findings: none. Result: not complete, 1 problem above.")

    def test_a_file_that_is_nested_too_deeply_is_reported_and_fails_the_run(self):
        self.write("deep.py", "x = " + " + ".join(["a"] * 5000) + "\n")
        self.write("null.py", "x = 1\x00\n")
        self.write("a.py", FETCHALL)
        status, out, err = self.check(".")
        self.assertEqual((status, len(out)), (2, 1))
        self.assertEqual(err[0], "deep.py: not analysed (an expression is nested too deeply)")
        self.assertTrue(err[1].startswith("null.py: not analysed (") and "null" in err[1], err)

    def test_it_runs_from_a_copy_without_the_bundled_packages(self):
        """The documented standalone files must produce the same output as a full checkout."""
        copy = self.root / "copy"
        shutil.copytree(CHECK.parent / "memory_guardian", copy / "memory_guardian", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(CHECK, copy / "pmg_check.py")
        environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        isolated = [sys.executable, "-S"]      # -S: no site-packages, so no installed lsprotocol either

        def run(command):
            done = subprocess.run(command + ["--format", "json", str(FIXTURES)], cwd=self.root, env=environment,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            rows = json.loads(done.stdout)
            for row in rows:    # a size that the probe measures can differ by a byte between the two starts
                row["message"] = re.sub(r"\d+", "N", row["message"])
            return done.returncode, rows, done.stderr.splitlines()

        plain, checkout = run(isolated + [str(copy / "pmg_check.py")]), run([sys.executable, str(CHECK)])
        self.assertEqual(plain, checkout)
        self.assertGreater(len(plain[1]), 100)
        self.assertEqual(plain[0], 0, plain[2])


if __name__ == "__main__":
    unittest.main()
