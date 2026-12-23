"""
Python Memory Guardian - `pmg explain`: the whole message of a rule, for a finding that `pmg check`
printed as one short line.

    pmg explain                 every rule code with its one-line summary
    pmg explain GROUP           the rules of one group, for example memory-swell
    pmg explain CODE [CODE ...] the summary, the whole message, the evidence strength and fix safety
                                of each rule, and how to silence it or change its level

The texts are those of messages.json, the same that the editor shows. Sizes in a message are measured
on the interpreter that runs this command, as in the check command. Names that a finding takes from
your code stay as {name}, {call}, {use} and {func}.

Exit status: 0; 2 for a code or group that does not exist.
"""
from __future__ import annotations

import argparse
import difflib
import sys
import textwrap

from . import probe
from .rules import policy
from .rules.messages import MESSAGES, render
from .rules.tables import DEFAULT_TRAITS, RULE_TRAITS

CODES = [code for code in MESSAGES if not code.startswith("_")]     # in the order of messages.json
GROUPS = sorted({code.split(".")[0] for code in CODES if "." in code})
WIDTH = 100
RULES_PAGE = "https://github.com/AashishTangnami/python-memory-guardian/blob/main/docs/06-rules.md"
POLICY_PAGE = "https://github.com/AashishTangnami/python-memory-guardian/blob/main/docs/08-project-policy.md"


def listing(codes: list[str]) -> str:
    """One line per rule: the code, then its summary as written (placeholders stay)."""
    width = max(len(code) for code in codes)
    return "\n".join(f"{code:<{width}}  {MESSAGES[code]['short']}" for code in codes)


def explanation(code: str, facts: dict) -> str:
    """Everything about one rule that a reader of a concise line may want next."""
    strength, fix_safety = RULE_TRAITS.get(code, DEFAULT_TRAITS)
    message = render(code, facts, {})       # a name from the finding is unknown here and stays as {name}
    names = sorted({name for name in ("name", "call", "use", "func") if "{" + name + "}" in message})
    lines = [code, "  " + MESSAGES[code]["short"], "",
             textwrap.fill(message, WIDTH, initial_indent="  ", subsequent_indent="  ",
                           break_long_words=False, break_on_hyphens=False), ""]
    if names:
        lines += ["  " + ", ".join("{" + name + "}" for name in names) + ": taken from the code of each finding.", ""]
    lines += [f"  Evidence strength: {strength}. Fix safety: {fix_safety}.",
              f"  Silence one line:  # {policy.MARKER}[{code}] the reason",
              f'  Change the level:  "rules": {{"{code}": "off"}} in .memory-guardian.json '
              f"({', '.join(policy.SEVERITY)} or off)",
              f"  All rules, and what the two ratings mean: {RULES_PAGE}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None, prog: str = "pmg explain") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Explain the rules of the check command: one, a group, or the list of all.")
    parser.add_argument("codes", nargs="*", metavar="CODE",
                        help="a rule code such as heap-inflation, or a group such as memory-swell (default: list every rule)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a console that cannot encode a message must not end the run
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    if not args.codes:
        print(listing(CODES))
        print(f"\n{len(CODES)} rules. {prog} CODE prints the whole message of a rule; "
              f"{prog} GROUP lists one group ({', '.join(GROUPS)}).", file=sys.stderr)
        return 0
    unknown = [code for code in args.codes
               if code not in CODES and code not in GROUPS and code != "policy" and not code.startswith("policy.")]
    if unknown:
        for code in unknown:
            near = difflib.get_close_matches(code, CODES + GROUPS, n=3)
            print(f"{prog}: unknown rule or group `{code}`" + (f"; did you mean {', '.join(near)}?" if near else ""),
                  file=sys.stderr)
        print(f"{prog} without a code lists every rule.", file=sys.stderr)
        return 2
    try:
        facts = probe.probe()
    except Exception:  # messages go neutral, as in the check command
        facts = {}
    parts = []
    for code in args.codes:
        if code in CODES:
            parts.append(explanation(code, facts))
        elif code in GROUPS:
            parts.append(listing([member for member in CODES if member.startswith(code + ".")]))
        else:
            parts.append(f"{code}\n  A rule that the project declares itself, in `disallowed_calls` or `required_arguments` of its\n"
                         f"  .memory-guardian.json. Its message is the one written there. See {POLICY_PAGE}")
    print("\n\n".join(parts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
