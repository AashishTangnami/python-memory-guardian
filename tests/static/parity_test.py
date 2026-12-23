"""Drive both language servers over stdio LSP and require identical diagnostics."""
import ast, json, os, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "static")
EXE = ".exe" if os.name == "nt" else ""
RUST_BIN = os.path.join(ROOT, "src", "rust", "target", "release", "guardian-server" + EXE)
SERVERS = {
    "python": [sys.executable, os.path.join(ROOT, "src", "python", "guardian_server.py")],
    "rust": [RUST_BIN],
}


class ServerDied(RuntimeError):
    pass


def run(cmd, profile, text, uri="file:///t.py", policies=None, notices=None, expect_notices=0, order=None,
        first=None, first_answers=None):
    """Diagnostics one server publishes for `text` opened as `uri`, as sorted rows.

    `first` is a document opened before `text`, under another URI. The server may publish nothing for
    it (a file it cannot analyse) and must still answer for `text`; what it publishes for `first` is
    appended to `first_answers` as a list of (line, code).

    `policies` is sent as initializationOptions.policies when given. Every window/showMessage the
    server sends is appended to `notices`; the call returns once the diagnostics and at least
    `expect_notices` of them have arrived. A server that sends neither within 30 s is stopped.
    `order` receives (line, character, code) in the order the server published them: the editor
    lists two findings that start at the same place in that order."""
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    watchdog = threading.Timer(30, p.kill)
    watchdog.daemon = True
    watchdog.start()
    def died():
        p.kill()
        _, stderr = p.communicate()
        err = stderr.decode(errors="replace").strip().splitlines()
        tail = "\n    ".join(err[-6:]) or "(no output)"
        return ServerDied(f"{os.path.basename(cmd[-1])} stopped before answering. Its last output:\n    {tail}")
    def send(m):
        b = json.dumps(m).encode()
        try:
            p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(b) + b); p.stdin.flush()
        except BrokenPipeError:
            raise died() from None
    def recv():
        h = {}
        while (line := p.stdout.readline().decode().strip()):
            k, v = line.split(": "); h[k] = v
        if "Content-Length" not in h:      # EOF: the server exited
            raise died()
        return json.loads(p.stdout.read(int(h["Content-Length"])))
    send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "capabilities": {}, "processId": None, "rootUri": None,
        "initializationOptions": dict({"profile": profile}, **({} if policies is None else {"policies": policies}))}})
    while "id" not in recv(): pass
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    if first is not None:
        send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": uri + ".first.py", "languageId": "python", "version": 1, "text": first}}})
    send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
        "uri": uri, "languageId": "python", "version": 1, "text": text}}})
    rows, seen = None, 0
    while rows is None or seen < expect_notices:
        m = recv()
        if m.get("method") == "window/showMessage":
            seen += 1
            if notices is not None:
                notices.append(m["params"])
        elif m.get("method") == "textDocument/publishDiagnostics" and m["params"]["uri"] != uri:
            if first_answers is not None:
                first_answers.append([(d["range"]["start"]["line"], d["code"]) for d in m["params"]["diagnostics"]])
        elif m.get("method") == "textDocument/publishDiagnostics":
            if order is not None:
                order.extend((d["range"]["start"]["line"], d["range"]["start"]["character"], d["code"])
                             for d in m["params"]["diagnostics"])
            rows = sorted(
                (d["range"]["start"]["line"], d["range"]["start"]["character"],
                 d["range"]["end"]["line"], d["range"]["end"]["character"],
                 d["code"], d["severity"], d["message"],
                 json.dumps(d.get("relatedInformation"), sort_keys=True),
                 json.dumps(d.get("data"), sort_keys=True))
                for d in m["params"]["diagnostics"])
    watchdog.cancel()
    p.kill()
    p.communicate()  # Reap each server and close every pipe before the next fixture.
    return rows


# ---------------------------------------------------------------- the shape of the source text
def with_parentheses(text):
    """`text` with a pair of parentheses around every expression that is read.

    CPython's `ast` has no node for redundant parentheses, and tree-sitter keeps one for each pair, so
    a rule of the Rust server that looks at the kind or the parent of a node must step over them. The
    result has the same `ast` as `text`, and each finding stays on its line."""
    tree = ast.parse(text)
    skipped = set()         # inside an f-string (positions differ by Python version) and annotation targets
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            skipped.update(id(inner) for inner in ast.walk(node))
        if isinstance(node, ast.AnnAssign):
            skipped.update(id(inner) for inner in ast.walk(node.target))
    marks = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.expr) and id(node) not in skipped
                and not isinstance(node, (ast.Slice, ast.Starred))
                and isinstance(getattr(node, "ctx", None), (ast.Load, type(None)))):
            marks.append((node.end_lineno - 1, node.end_col_offset, 0, b")"))
            marks.append((node.lineno - 1, node.col_offset, 1, b"("))
    lines = [line.encode() for line in text.split("\n")]     # `ast` columns count UTF-8 bytes
    # From the end of the text to its start, so that an insertion moves no later mark. Where one
    # expression ends and the next starts at the same column (`sum(x for x in y)`: the generator
    # starts at the bracket), the opening mark goes in first and so ends to the right of the closing one.
    for row, column, _, mark in sorted(marks, reverse=True):
        lines[row] = lines[row][:column] + mark + lines[row][column:]
    wrapped = b"\n".join(lines).decode()
    assert ast.dump(ast.parse(wrapped)) == ast.dump(tree), "the parentheses changed the meaning"
    return wrapped


FETCH = "rows = cur.fetchall()\n"
# (label, text, the (line, code) list that both servers must publish; None = nothing is published)
SOURCE_SHAPES = (
    ("line ends are carriage returns", "import queue\rq = queue.Queue()\r" + FETCH.replace("\n", "\r"),
     [(1, "memory-swell.unbounded-queue"), (2, "heap-inflation")]),
    ("line ends are mixed", "import queue\rq = queue.Queue()\r\n" + FETCH,
     [(1, "memory-swell.unbounded-queue"), (2, "heap-inflation")]),
    ("a form feed and a line separator are not line ends", "a = '\x0c'; b = '\u2028'\n" + FETCH, [(1, "heap-inflation")]),
    ("the text starts with a byte order mark", "\ufeff" + FETCH, [(0, "heap-inflation")]),
    ("a null character", "x = 1\x00\n" + FETCH, None),
    ("150 chained additions are analysed", "x = " + " + ".join(["a"] * 150) + "\n" + FETCH, [(1, "heap-inflation")]),
    ("5000 chained additions are skipped", "x = " + " + ".join(["a"] * 5000) + "\n" + FETCH, None),
    ("5000 chained attributes are skipped", "x = a" + ".b" * 5000 + "\n" + FETCH, None),
    ("3000 chained calls are skipped", "x = a" + ".b()" * 3000 + "\n" + FETCH, None),
)


def shape_checks(names, facts, fixtures, plain):
    """Redundant parentheses, line ends and very deep expressions. Returns failures.

    `plain` maps a fixture name to the {(line, code)} that the Python server found in it as written."""
    failures = 0

    def check(ok, label, detail=""):
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  shape: {label}" + (f"\n      {detail}" if detail and not ok else ""))

    for fixture in fixtures:
        with open(os.path.join(FIXTURES, fixture), encoding="utf-8") as f:
            wrapped = with_parentheses(f.read())
        answers = {}
        for name in names:
            order = []
            answers[name] = (run(SERVERS[name], facts, wrapped, order=order), order)
            found = {(row[0], row[4]) for row in answers[name][0]}
            check(found == plain[fixture], f"{name}: {fixture} with every expression in parentheses has the same findings",
                  f"missing={sorted(plain[fixture] - found)} extra={sorted(found - plain[fixture])}")
        if len(names) == 2:
            first, second = (answers[name] for name in names)
            check(first == second, f"both servers agree on {fixture} with every expression in parentheses",
                  str([row[:5] for row in sorted(set(first[0]) ^ set(second[0]))][:6]))
    for label, text, expected in SOURCE_SHAPES:
        answers = {}
        for name in names:
            if expected is None:    # nothing for this text, and the server still answers for the next one
                unreadable = []
                rows = run(SERVERS[name], facts, FETCH, first=text, first_answers=unreadable)
                answers[name] = (rows, unreadable)
                check(unreadable == [] and [(row[0], row[4]) for row in rows] == [(0, "heap-inflation")],
                      f"{name}: {label}, and the server goes on", f"{unreadable} {[row[:5] for row in rows]}")
            else:
                rows = answers[name] = run(SERVERS[name], facts, text)
                check([(row[0], row[4]) for row in rows] == expected, f"{name}: {label}", str([row[:5] for row in rows]))
        if len(names) == 2:
            check(answers[names[0]] == answers[names[1]], f"both servers agree: {label}")
    return failures


# ---------------------------------------------------------------- project policy
LEVELS = {"error": 1, "warning": 2, "info": 3, "hint": 4}
NOTICE_HEAD = "Python Memory Guardian policy "
# Codes whose level the policy fixture sets; every other code keeps its default level.
POLICY_LEVELLED = ("heap-inflation", "memory-swell.", "policy.")
TWO_ARGUMENTS = "Project policy `two`: pkg.fn() must pass `a=`, `c=`."


def policy_expectations(text):
    """{(line, code): (severity, rejected suppression or None)} from the `# next:` comments."""
    expected = {}
    for index, source in enumerate(text.splitlines()):
        source = source.strip()
        if source.startswith("# next:"):
            for item in source[len("# next:"):].split(";"):
                parts = item.split()
                expected[(index + 1, parts[0])] = (LEVELS[parts[1]], parts[2] if len(parts) > 2 else None)
    return expected


def policy_checks(names, facts):
    """Project policy checks on each named server, then the same results on both. Returns failures."""
    failures = 0

    def check(ok, label, detail=""):
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  policy: {label}" + (f"\n      {detail}" if detail and not ok else ""))

    def read(name):
        with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
            return f.read()

    with open(os.path.join(ROOT, "src", "python", "memory_guardian", "messages.json"), encoding="utf-8") as f:
        texts = json.load(f)["_policy"]
    rejected = {"needs-reason": texts["suppression-needs-reason"], "forbidden": texts["suppression-forbidden"]}
    cases = read("policy_cases.py")
    root = {"uri": "file:///repo/", "path": "/repo/.memory-guardian.json", "text": json.dumps({
        "rules": {"heap-inflation": "off", "policy": "off", "policy.two": "warning"},
        "required_arguments": [{"id": "two", "call": "pkg.fn", "arguments": ["a", "b", "c"]}]})}
    nested = {"uri": "file:///repo/pkg", "path": "/repo/pkg/.memory-guardian.json",
              "text": read("policy_cases.policy.json")}
    strict = {"uri": "file:///repo/pkg", "path": "/repo/pkg/.memory-guardian.json",
              "text": '{"rules": {"heap-inflation": "error"}}'}
    invalid = {"uri": "file:///repo", "path": "/repo/.memory-guardian.json", "text": read("policy_invalid.policy.json")}
    problems = json.loads(read("policy_invalid.problems.json"))
    # Wrong container types, in two more files: one message per file, in the order the files were sent.
    types = {"uri": "file:///repo/a", "path": "a/.memory-guardian.json", "text": json.dumps({
        "version": 1.0, "disallowed_calls": {}, "required_arguments": 3, "names": "x", "rules": [], "suppression": 1,
        "exclude": "tests"})}
    type_problems = ["`version` must be 1", "`disallowed_calls` must be a list", "`required_arguments` must be a list",
                     "`names` must be an object", "`rules` must be an object", "`suppression` must be an object",
                     "`exclude` must be a list of glob patterns"]
    lists = {"uri": "file:///repo/b", "path": "b/.memory-guardian.json", "text": json.dumps({
        "names": {"blocking_calls": 5}, "suppression": {"forbid": "heap-inflation"}})}
    list_problems = ["`names.blocking_calls` must be a list of dotted names",
                     "`suppression.forbid` must be a list of rule codes or groups"]
    small = "import pkg\nrows = cur.fetchall()\npkg.fn(1, b=2)\n"
    partial = ("import ok, pkg\npkg.kept()\nrows = cur.fetchall()  # memory-guardian: ignore\n"
               "for x in list(rows):\n    pass\npkg.reuse()\nasync def h():\n    ok.name()\n")
    # Edges of levels, suppression comments and declared rules that the fixture file cannot hold
    # (trailing white space, a no-break space) or that need their own policy.
    tight = {"uri": "file:///repo", "path": ".memory-guardian.json", "text": json.dumps({
        "rules": {"memory-swell.list-arg": "off", "policy.own": "hint"},
        "suppression": {"require_reason": True, "forbid": ["memory-swell.list-arg"]},
        "disallowed_calls": [{"id": "own", "call": "pkg.own", "level": "error"},
                             {"id": "gone", "call": "pkg.gone", "level": "off"}],
        "required_arguments": [{"id": "need", "call": "pkg.need", "arguments": ["a"]}]})}
    edges = ("import pkg\n"
             "rows = cur.fetchall()  # memory-guardian: ignore \t \n"                 # only spaces and tabs: no reason
             "more = cur.fetchall()  # memory-guardian: ignore\u00a0\n"               # a no-break space is a reason
             "also = cur.fetchall()  # memory-guardian: ignore[\u00a0heap-inflation] why\n"  # and part of a selector
             "total = sum([x for x in rows])  # memory-guardian: ignore\n"            # off, although it may not be ignored
             "pkg.own()\n"                                                            # `rules` wins over the rule's level
             "pkg.gone()\n"                                                           # a rule that is off
             "pkg.need(*rows)\n"                                                      # positional arguments never count
             "pkg.need(**opts, b=1)\n"                                                # a mapping may pass anything
             "pkg.need(a=1)\n")
    results = {}
    for name in names:
        out = results[name] = {}

        def analyze(key, text, uri, policies, expect_notices=0):
            notices, order = [], []
            rows = run(SERVERS[name], facts, text, uri, policies, notices, expect_notices, order)
            out[key] = (rows, notices, order)
            return rows, notices

        def found(rows):
            return [(row[0], row[4], row[5], next((k for k, v in rejected.items() if row[6].endswith(v)), None))
                    for row in rows]

        def brief(rows):
            return sorted((row[4], row[5], json.loads(row[8]).get("level_source")) for row in rows)

        # The fixture: the nearest policy file applies, and every `# next:` line holds.
        rows, notices = analyze("cases", cases, "file:///repo/pkg/policy_cases.py", [root, nested])
        actual = {(row[0], row[4]): (row[5], next((k for k, v in rejected.items() if row[6].endswith(v)), None))
                  for row in rows}
        expected = policy_expectations(cases)
        wrong = {k: (expected.get(k), actual.get(k)) for k in set(expected) | set(actual)
                 if expected.get(k) != actual.get(k)}
        check(not wrong and len(rows) == len(actual), f"{name}: fixture findings, levels and rejected suppressions",
              f"(line, code): (expected, actual) = {wrong}")
        check(notices == [], f"{name}: a valid policy sends no message", str(notices))
        payloads = [(row, json.loads(row[8])) for row in rows]
        check(all(data["schema_version"] == 3 and data["severity"] == row[5]
                  and data["level_source"] == ("policy" if row[4].startswith(POLICY_LEVELLED) else "default")
                  for row, data in payloads), f"{name}: payload states the level and where it came from")
        messages = {row[4]: row[6] for row in reversed(rows)}  # the first finding of each code
        want = {
            "policy.no-fetch-all": "declared() \u2014 Project policy `no-fetch-all`: Use mycorp.db.iter_rows() and "
                                   "process {rows} as they arrive.",
            "policy.no-raw-sql": "declared() \u2014 Project policy `no-raw-sql`: mycorp.db.raw() is not allowed in "
                                 "this project.",
            "policy.requests-timeout": "declared() \u2014 Project policy `requests-timeout`: requests.get() must pass "
                                       "`timeout=`.",
            "policy.page-size": "declared() \u2014 Project policy `page-size`: Page every query.",
        }
        got = {code: messages.get(code) for code in want}
        check(got == want, f"{name}: declared rules use the project's message or the default text", str(got))

        # Which policy file applies to a document.
        rows, _ = analyze("nested", small, "file:///repo/pkg/a.py", [root, strict])
        check(brief(rows) == [("heap-inflation", 1, "policy")], f"{name}: the nearest policy file wins", str(brief(rows)))
        rows, _ = analyze("sibling", small, "file:///repo/pkgs/a.py", [root, strict])
        check(brief(rows) == [("policy.two", 2, "policy")] and rows[0][6] == TWO_ARGUMENTS,
              f"{name}: a folder name that only starts the same does not match; missing arguments are listed",
              str([(row[4], row[5], row[6]) for row in rows]))
        rows, _ = analyze("outside", small, "file:///other/a.py", [root, strict])
        check(brief(rows) == [("heap-inflation", 2, "default")], f"{name}: no policy outside its folder", str(brief(rows)))
        rows, _ = analyze("folder itself", small, "file:///repo/pkg", [root, strict])
        check(brief(rows) == [("heap-inflation", 1, "policy")], f"{name}: a document URI equal to the folder URI matches",
              str(brief(rows)))
        rows, _ = analyze("equal folders", small, "file:///repo/pkg/a.py",
                          [strict, dict(strict, text='{"rules": {"heap-inflation": "hint"}}')])
        check(brief(rows) == [("heap-inflation", 1, "policy")], f"{name}: of two files for one folder the first applies",
              str(brief(rows)))

        rows, notices = analyze("edges", edges, "file:///repo/a.py", [tight])
        want = [(1, "heap-inflation", 2, "needs-reason"), (3, "heap-inflation", 2, None),
                (5, "policy.own", 4, None), (7, "policy.need", 2, None)]
        check(found(rows) == want and notices == [],
              f"{name}: white space in comments, `off` before a forbidden suppression, levels and arguments of declared rules",
              f"expected {want}\n      actual   {found(rows)} {notices}")

        # An invalid policy: every problem is reported once, and the valid entries still apply.
        rows, notices = analyze("invalid", partial, "file:///repo/a.py", [invalid], 1)
        want = [{"type": 2, "message": NOTICE_HEAD + invalid["path"] + ": " + "; ".join(problems)}]
        check(notices == want, f"{name}: invalid entries are reported in one message",
              f"expected {want}\n      actual   {notices}")
        want = [(1, "policy.kept", 1, None), (2, "heap-inflation", 2, "forbidden"), (3, "memory-swell.list-copy", 3, None),
                (5, "policy.ok-one", 2, None), (7, "single-thread-stall.async-blocking", 2, None)]
        check(found(rows) == want, f"{name}: valid entries of an invalid policy still apply",
              f"expected {want}\n      actual   {found(rows)}")
        rows, notices = analyze("three files", small, "file:///repo/a.py", [types, invalid, lists], 3)
        want = [{"type": 2, "message": NOTICE_HEAD + entry["path"] + ": " + "; ".join(found_problems)}
                for entry, found_problems in ((types, type_problems), (invalid, problems), (lists, list_problems))]
        check(notices == want, f"{name}: one message per policy file, in the order sent",
              f"expected {want}\n      actual   {notices}")
        for key, text, problem in (("not-json", '{"rules": ', "the file is not valid JSON"),
                                   ("not-object", '["rules"]', "the top level must be an object")):
            rows, notices = analyze(key, small, "file:///repo/a.py", [dict(invalid, text=text)], 1)
            check(notices == [{"type": 2, "message": NOTICE_HEAD + invalid["path"] + ": " + problem}]
                  and brief(rows) == [("heap-inflation", 2, "default")],
                  f"{name}: {problem}", f"{notices} {brief(rows)}")
    if len(names) == 2:
        first, second = (results[name] for name in names)
        for key in first:
            check(first[key] == second[key], f"both servers agree on '{key}', and publish in the same order",
                  f"order: {first[key][2]}\n      and    {second[key][2]}" if first[key][:2] == second[key][:2] else "")
    return failures


def long_function_checks(servers, prof):
    """A function of thousands of statements is analysed in about a second. A rule that scans the whole
    function again at each finding takes longer than the 30 s that `run` allows. Returns the number of
    failures."""
    count = 2000
    loop = "    for x in rows:\n"
    sources = {
        "concat": "def f(rows):\n    s = ''\n" + loop + "        s += f'{x}'\n" * count,
        "concat, many names": "def f(rows):\n" + "".join(
            f"    s{i} = ''\n{loop}        s{i} += 'a'\n" for i in range(count)),
        "list-copy": "def f(rows):\n" + "    for x in list(rows):\n        print(x)\n" * count,
        "append": "def f(path):\n    out = []\n    for x in open(path):\n" + "        out.append((x,))\n" * count,
        "fetchall": "def f(cur):\n" + "    cur.execute('select a from t')\n    rows = cur.fetchall()\n" * count,
        "list-once": "def f(rows):\n" + "".join(
            f"    r{i} = [x + 1 for x in rows]\n    for y in r{i}:\n        pass\n" for i in range(count // 8)),
    }
    def answer(job):
        try:
            return run(SERVERS[job[1]], prof, sources[job[0]])
        except ServerDied:
            return None
    jobs = [(name, server) for name in sources for server in servers]
    with ThreadPoolExecutor(4) as pool:
        answers = dict(zip(jobs, pool.map(answer, jobs)))
    failures = 0
    for name in sources:
        rows = [answers[name, server] for server in servers]
        ok = all(rows) and all(r == rows[0] for r in rows)
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  long function: {name}"
              + ("" if ok else f" {[r if r is None else len(r) for r in rows]} diagnostics (None: no answer in 30 s)"))
    return failures


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(ROOT, "src", "python"))
    from memory_guardian import probe
    measured = probe.probe()
    if "--policy-only" in sys.argv:  # development aid: the policy checks on one server, no comparison
        sys.exit(1 if policy_checks([sys.argv[sys.argv.index("--policy-only") + 1]], measured) else 0)
    profiles = {
        "measured": measured,
        "free-threaded": dict(measured, gil_state="disabled", allocator="mimalloc heaps (free-threaded build)"),
        "unknown-sizes": {"implementation": "CPython", "py_version": measured["py_version"]},
        "probe-failed": {},
    }
    if not os.path.isdir(os.path.join(ROOT, "src", "python", "libs")):
        sys.exit("src/python/libs/ is missing: run `npm run vendor:python` first.")
    have_rust = os.path.isfile(RUST_BIN)
    if not have_rust:
        msg = (f"Rust server not built ({os.path.relpath(RUST_BIN, ROOT)} not found). "
               "Build it with `npm run build:rust` to run the Python-vs-Rust comparison.")
        if os.environ.get("PMG_REQUIRE_RUST"):
            sys.exit("FAIL " + msg)
        print("SKIP " + msg + "\n     Checking the Python server on its own instead.")
    failures = 0
    fixtures = ("sample.py", "native_patterns.py", "edge_cases.py", "scope_cases.py", "new_rules_cases.py",
                "list_once_cases.py", "static_semantics_cases.py", "performance_cases.py")
    plain = {}
    for fixture in fixtures:
        text = open(os.path.join(FIXTURES, fixture), encoding="utf-8").read()
        for pname, prof in profiles.items():
            try:
                py_order, rs_order = [], []
                py = run(SERVERS["python"], prof, text, order=py_order)
                if pname == "measured":
                    plain[fixture] = {(row[0], row[4]) for row in py}
                if fixture in {"scope_cases.py", "new_rules_cases.py", "list_once_cases.py", "static_semantics_cases.py",
                               "performance_cases.py"}:
                    expected = set()
                    for line, source in enumerate(text.splitlines()):
                        if '# expect:' in source:
                            expected.add((line, source.split('# expect:')[1].strip()))
                        if '# expect-gil:' in source and prof.get('gil_state') != 'disabled':
                            expected.add((line, source.split('# expect-gil:')[1].strip()))
                    actual = {(row[0], row[4]) for row in py}
                    if actual != expected:
                        failures += 1
                        print(f"FAIL  scope expectations / {pname}: missing={expected - actual}, extra={actual - expected}")
                if not have_rust:
                    ok = len(py) > 0
                    failures += not ok
                    print(f"{'PASS' if ok else 'FAIL'}  {fixture:<20} {pname:<14} {len(py)} diagnostics (Python server only)")
                    continue
                rs = run(SERVERS["rust"], prof, text, order=rs_order)
            except ServerDied as e:
                sys.exit(f"FAIL  {fixture} / {pname}: {e}")
            ok = py == rs and py_order == rs_order
            failures += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {fixture:<20} {pname:<14} {len(py)} diagnostics")
            if not ok:
                for row in sorted(set(py) ^ set(rs)):
                    print("   ", "py-only" if row in py else "rs-only", row[:6])
                if py == rs:  # same findings, published in another order
                    print("    order differs:", [(a, b) for a, b in zip(py_order, rs_order) if a != b][:4])
    servers = ["python", "rust"] if have_rust else ["python"]
    try:
        failures += shape_checks(servers, measured, fixtures, plain)
    except ServerDied as e:
        sys.exit(f"FAIL  shape: {e}")
    failures += policy_checks(servers, measured)
    failures += long_function_checks(servers, measured)
    sys.exit(1 if failures else 0)
