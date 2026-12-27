"""Check the published reference against the checkout, using only the standard library."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REFERENCE = DOCS / "reference"
sys.path.insert(0, str(ROOT / "src/python"))

from memory_guardian.cli import COMMANDS
from memory_guardian.explain import CODES
from memory_guardian.rules import Severity, analyze, policy
from memory_guardian.rules.tables import RULE_TRAITS


def read(path):
    return path.read_text(encoding="utf-8")


def require(condition, message):
    if not condition:
        raise SystemExit(f"Documentation error: {message}")


def check_rules():
    directory = REFERENCE / "rules"
    index = read(DOCS / "06-rules.md")
    require({p.stem for p in directory.glob("*.md")} == set(CODES),
            "rule pages differ from the codes in messages.json")
    for code in CODES:
        page = read(directory / f"{code}.md")
        strength, safety = RULE_TRAITS[code]
        require(f"`{strength}` / `{safety}`" in page, f"{code}: stale evidence or fix safety")
        examples = re.findall(r"^```python\n(.*?)^```$", page, re.S | re.M)
        require(len(examples) == 2, f"{code}: expected a Python example and alternative")
        # Analyze the snippets without running them or importing their optional packages.
        before, after = map(analyze, examples)
        finding = next((f for f in before or [] if f.code == code), None)
        require(finding, f"{code}: the first example must trigger the rule")
        require(after is not None and all(f.code != code for f in after),
                f"{code}: the alternative must parse and avoid the finding")
        level = "Info" if finding.severity == Severity.Information else finding.severity.name
        require(f"](reference/rules/{code}.md) | {level}" in index and f"**{level}" in page,
                f"{code}: missing index entry or wrong default level")
        sample = re.search(r"^```json\n(.*?)^```$", page, re.S | re.M)
        require(sample, f"{code}: missing policy example")
        project, issues = policy.load(sample[1])
        require(not issues and project.level(code) == "error", f"{code}: invalid policy example {issues}")
        require(f"ignore[{code}]" in page, f"{code}: missing suppression marker")


def check_cli():
    directory = REFERENCE / "cli"
    pages = {path.stem for path in directory.glob("*.md")} - {"index"}
    require(pages == set(COMMANDS), f"CLI pages differ from commands: {pages ^ set(COMMANDS)}")
    index = read(directory / "index.md")
    for name in COMMANDS:
        require(f"]({name}.md)" in index, f"missing command in index: {name}")
        if name in ("lsp", "service-path"):
            continue  # Neither command accepts options.
        help_text = subprocess.check_output(
            [sys.executable, "-m", "memory_guardian", name, "--help"],
            cwd=ROOT / "src/python", text=True, timeout=15)
        page = read(directory / f"{name}.md")
        for option in set(re.findall(r"--[a-z][a-z-]*", help_text)) - {"--help"}:
            require(option in page, f"pmg {name}: missing {option}")


def check_settings():
    manifest = json.loads(read(ROOT / "package.json"))["contributes"]
    page = read(REFERENCE / "settings.md")
    settings = dict(re.findall(r"^\| `(pythonMemoryGuardian\.[\w.]+)` \| `([^`]+)` \|", page, re.M))
    properties = manifest["configuration"]["properties"]
    require(settings.keys() == properties.keys(),
            f"settings differ from package.json: {settings.keys() ^ properties.keys()}")
    for key, spec in properties.items():
        default = spec["default"]
        expected = default if isinstance(default, str) and default else json.dumps(default)
        require(settings[key] == expected, f"{key}: expected default {expected}")
        row = next(line for line in page.splitlines() if line.startswith(f"| `{key}` |"))
        values = row.split("|")[3].strip()
        require(values.startswith(spec["type"]), f"{key}: expected type {spec['type']}")
        if "enum" in spec:
            require(re.findall(r"`([^`]+)`", values) == spec["enum"], f"{key}: stale choices")
    for command in manifest["commands"]:
        title = command["title"].removeprefix("Python Memory Guardian: ")
        require(f"**{title}**" in page, f"missing VS Code command: {title}")


def check_tutorial():
    example = read(ROOT / "examples/profiling-workloads/generators.py")
    for chapter in ("check", "compare"):
        page = read(DOCS / "tutorial" / f"{chapter}.md")
        snippet = re.search(r"^```python\n(.*?)^```$", page, re.S | re.M)
        require(snippet and all(line.strip() in example for line in snippet[1].splitlines()),
                f"tutorial/{chapter}.md: example differs from generators.py")
    page = read(DOCS / "tutorial/policy.md")
    snippet = re.search(r"^```json\n(.*?)^```$", page, re.S | re.M)
    require(snippet, "tutorial/policy.md: missing policy")
    project, issues = policy.load(snippet[1])
    findings = analyze(example, policy=project)
    require(not issues and findings and any(
        f.code == "memory-swell.list-once" and f.severity == Severity.Error for f in findings
    ), "tutorial policy must make the example fail on memory-swell.list-once")


if __name__ == "__main__":
    check_rules()
    check_cli()
    check_settings()
    check_tutorial()
    print(f"PASS tutorial, {len(CODES)} rule examples and alternatives, policies, {len(COMMANDS)} commands and VS Code settings")
