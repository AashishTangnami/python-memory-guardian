"""Project policy (`.memory-guardian.json`), the counterpart of src/rust/src/policy.rs.

A policy sets rule levels, limits suppression comments, adds project names to two rule tables and
declares rules for calls. `load` never raises: an entry with a problem is dropped and reported.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .messages import MESSAGES
from .model import Severity

MARKER = "memory-guardian: ignore"
# A level of `off` drops the finding.
SEVERITY = {"error": Severity.Error, "warning": Severity.Warning, "info": Severity.Information, "hint": Severity.Hint}
LEVELS = ("off", "hint", "info", "warning", "error")
BAD_LEVEL = "level must be one of off, hint, info, warning, error"
DOTTED_HINT = "must be a dotted name such as `package.function`"
TEXTS = MESSAGES["_policy"]

_PART = r"[A-Za-z_][A-Za-z0-9_]*"
_ARGUMENT = re.compile(_PART)
_DOTTED = re.compile(rf"{_PART}(?:\.{_PART})*")
_ID = re.compile(r"[a-z0-9][a-z0-9-]*")


def group(code: str) -> str:
    """The text before the first `.`; a code with no `.` is its own group."""
    return code.split(".", 1)[0]


BUILT_IN = frozenset(key for key in MESSAGES if not key.startswith("_"))
BUILT_IN_SELECTORS = BUILT_IN | {group(code) for code in BUILT_IN} | {"policy"}


@dataclass(frozen=True)
class Declared:
    """One accepted item of `disallowed_calls` or `required_arguments`."""
    id: str
    call: str
    message: str | None = None
    level: str | None = None
    arguments: tuple = ()           # required_arguments only; never empty there

    @property
    def code(self) -> str:
        return "policy." + self.id

    def text(self, missing=()) -> str:
        """The project's message verbatim, or the default text for the kind of rule."""
        head = TEXTS["head"].replace("{id}", self.id)
        if self.message is not None:
            return head + self.message
        if self.arguments:
            names = ", ".join(f"`{name}=`" for name in missing)
            return head + TEXTS["required-arguments"].replace("{call}", self.call).replace("{arguments}", names)
        return head + TEXTS["disallowed-call"].replace("{call}", self.call)


@dataclass
class Policy:
    levels: dict = field(default_factory=dict)          # selector -> level
    require_reason: bool = False
    forbid: frozenset = frozenset()                     # selectors that may not be suppressed
    blocking_calls: frozenset = frozenset()
    unbounded_queues: frozenset = frozenset()
    declared: dict = field(default_factory=dict)        # code -> Declared
    by_call: dict = field(default_factory=dict)         # call -> [Declared]: disallowed, then required
    exclude: tuple = ()                                 # glob patterns; only pmg_check.py reads them

    def level(self, code: str) -> str | None:
        """The level the policy gives `code`; None when a built-in rule keeps its own severity."""
        rule = self.declared.get(code)
        if rule is not None:
            return self.levels.get(code) or self.levels.get("policy") or rule.level or "warning"
        return self.levels.get(code) or self.levels.get(group(code))

    def suppressed(self, code: str, line: str):
        """What the suppression comment on `line` does to a finding with `code`: True when it is
        suppressed, else the text to append to its message ("" when the comment does not name it)."""
        comment = parse_suppression(line)
        if comment is None:
            return ""
        selectors, reason = comment
        if selectors is not None and code not in selectors and group(code) not in selectors:
            return ""
        if code in self.forbid or group(code) in self.forbid:
            return TEXTS["suppression-forbidden"]
        if self.require_reason and not reason:
            return TEXTS["suppression-needs-reason"]
        return True


EMPTY = Policy()


def parse_suppression(line: str):
    """(selectors or None for every code, whether a reason follows), or None without the marker."""
    at = line.find(MARKER)
    if at < 0:
        return None
    rest = line[at + len(MARKER):]
    if not rest.startswith("["):
        return None, bool(rest.strip(" \t"))
    end = rest.find("]")
    inside, reason = (rest[1:end], rest[end + 1:]) if end >= 0 else (rest[1:], "")
    selectors = [part for part in (part.strip(" \t") for part in inside.split(",")) if part]
    return selectors, bool(reason.strip(" \t"))


def _is(pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _is_level(value) -> bool:
    return isinstance(value, str) and value in LEVELS


def _reject_constant(name):
    raise ValueError(name)      # NaN / Infinity are not JSON


MAX_DEPTH = 127                 # serde_json stops at its 128th nested list or object
MAX_NUMBER = 1.7976931348623157e308


def _strict(raw) -> bool:
    """True when the Rust server's parser (serde_json) accepts this parsed value too. The json
    module is more lenient in three places: a lone surrogate escape in a string, a number
    outside the float range, and nesting deeper than MAX_DEPTH."""
    stack = [(raw, 1)]
    while stack:
        value, depth = stack.pop()
        if isinstance(value, (list, dict)):
            if depth > MAX_DEPTH:
                return False
            stack.extend((item, depth + 1) for item in (value.values() if isinstance(value, dict) else value))
            texts = value if isinstance(value, dict) else ()
        else:
            texts = (value,) if isinstance(value, str) else ()
            if isinstance(value, (int, float)) and not -MAX_NUMBER <= value <= MAX_NUMBER:
                return False
        for text in texts:
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                return False
    return True


def load(text: str) -> tuple[Policy, list[str]]:
    """The policy in `text` and the problems found. Entries with a problem are left out."""
    problems: list[str] = []
    try:
        raw = json.loads(text, parse_constant=_reject_constant)
        valid = _strict(raw)
    except (ValueError, RecursionError):
        valid = False
    if not valid:
        return Policy(), ["the file is not valid JSON"]
    if not isinstance(raw, dict):
        return Policy(), ["the top level must be an object"]
    policy = Policy()

    if "version" in raw and not (type(raw["version"]) is int and raw["version"] == 1):
        problems.append("`version` must be 1")

    disallowed, required = [], []
    for key, accepted in (("disallowed_calls", disallowed), ("required_arguments", required)):
        if key not in raw:
            continue
        if not isinstance(raw[key], list):
            problems.append(f"`{key}` must be a list")
            continue
        fields = {"id", "call", "message", "level"} | ({"arguments"} if accepted is required else set())
        for i, item in enumerate(raw[key]):
            where = f"`{key}[{i}]"
            if not isinstance(item, dict):
                problems.append(f"{where}` must be an object")
                continue
            found = []
            ident = item.get("id")
            if not _is(_ID, ident):
                found.append(f"{where}.id` must be lowercase letters, digits and hyphens")
            elif "policy." + ident in policy.declared:
                found.append(f"{where}.id`: `{ident}` is already used")
            if not _is(_DOTTED, item.get("call")):
                found.append(f"{where}.call` {DOTTED_HINT}")
            arguments = item.get("arguments")
            if accepted is required and not (isinstance(arguments, list) and arguments
                                             and all(_is(_ARGUMENT, a) for a in arguments)):
                found.append(f"{where}.arguments` must be a non-empty list of argument names")
            if "message" in item and not (isinstance(item["message"], str) and item["message"]):
                found.append(f"{where}.message` must be a non-empty string")
            if "level" in item and not _is_level(item["level"]):
                found.append(f"{where}.level`: {BAD_LEVEL}")
            found.extend(f"{where}`: unknown key `{k}`" for k in sorted(set(item) - fields))
            if found:
                problems.extend(found)
                continue
            rule = Declared(ident, item["call"], item.get("message"), item.get("level"),
                            tuple(arguments) if accepted is required else ())
            policy.declared[rule.code] = rule
            accepted.append(rule)
    for rule in disallowed + required:
        policy.by_call.setdefault(rule.call, []).append(rule)

    if "names" in raw:
        names = raw["names"]
        if not isinstance(names, dict):
            problems.append("`names` must be an object")
        else:
            lists = {}
            for key in ("blocking_calls", "unbounded_queues"):
                if key not in names:
                    continue
                if not isinstance(names[key], list):
                    problems.append(f"`names.{key}` must be a list of dotted names")
                    continue
                kept = []
                for i, name in enumerate(names[key]):
                    if _is(_DOTTED, name):
                        kept.append(name)
                    else:
                        problems.append(f"`names.{key}[{i}]` {DOTTED_HINT}")
                lists[key] = frozenset(kept)
            policy.blocking_calls = lists.get("blocking_calls", frozenset())
            policy.unbounded_queues = lists.get("unbounded_queues", frozenset())
            problems.extend(f"`names`: unknown key `{k}`"
                            for k in sorted(set(names) - {"blocking_calls", "unbounded_queues"}))

    known = BUILT_IN_SELECTORS | set(policy.declared)
    if "rules" in raw:
        rules = raw["rules"]
        if not isinstance(rules, dict):
            problems.append("`rules` must be an object")
        else:
            for selector in sorted(rules):
                if selector not in known:
                    problems.append(f"`rules`: unknown rule or group `{selector}`")
                elif not _is_level(rules[selector]):
                    problems.append(f"`rules.{selector}`: {BAD_LEVEL}")
                else:
                    policy.levels[selector] = rules[selector]

    if "suppression" in raw:
        suppression = raw["suppression"]
        if not isinstance(suppression, dict):
            problems.append("`suppression` must be an object")
        else:
            if "require_reason" in suppression:
                if isinstance(suppression["require_reason"], bool):
                    policy.require_reason = suppression["require_reason"]
                else:
                    problems.append("`suppression.require_reason` must be true or false")
            if "forbid" in suppression:
                if not isinstance(suppression["forbid"], list):
                    problems.append("`suppression.forbid` must be a list of rule codes or groups")
                else:
                    kept = []
                    for i, selector in enumerate(suppression["forbid"]):
                        if not isinstance(selector, str):
                            problems.append(f"`suppression.forbid[{i}]` must be a rule code or group")
                        elif selector not in known:
                            problems.append(f"`suppression.forbid`: unknown rule or group `{selector}`")
                        else:
                            kept.append(selector)
                    policy.forbid = frozenset(kept)
            problems.extend(f"`suppression`: unknown key `{k}`"
                            for k in sorted(set(suppression) - {"require_reason", "forbid"}))

    # `exclude`: files that pmg_check.py leaves out. The servers check the patterns and do not use them:
    # the editor analyses the files you open.
    if "exclude" in raw:
        if not isinstance(raw["exclude"], list):
            problems.append("`exclude` must be a list of glob patterns")
        else:
            kept = []
            for i, pattern in enumerate(raw["exclude"]):
                if isinstance(pattern, str) and pattern:
                    kept.append(pattern)
                else:
                    problems.append(f"`exclude[{i}]` must be a non-empty glob pattern")
            policy.exclude = tuple(kept)

    # `$schema` is what editors add to name a JSON schema; it is accepted and not read.
    top = {"$schema", "version", "disallowed_calls", "required_arguments", "names", "rules", "suppression",
           "exclude"}
    problems.extend(f"unknown key `{k}`" for k in sorted(set(raw) - top))
    return policy, problems


@dataclass
class Entry:
    """One policy file the client sent: the folder it governs, the path to show, what it holds."""
    uri: str
    path: str
    policy: Policy
    problems: list


def from_options(entries) -> list[Entry]:
    """`initializationOptions.policies` as loaded entries. Anything of another shape is skipped."""
    out: list[Entry] = []
    if not isinstance(entries, list):
        return out
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        uri, path, text = entry.get("uri"), entry.get("path"), entry.get("text")
        if isinstance(uri, str) and isinstance(path, str) and isinstance(text, str):
            out.append(Entry(uri.rstrip("/"), path, *load(text)))
    return out


def select(entries: list[Entry], uri: str) -> Policy:
    """The policy of the nearest folder that holds `uri`; the empty policy when none does."""
    best = None
    for entry in entries:
        if (uri == entry.uri or uri.startswith(entry.uri + "/")) and (
                best is None or len(entry.uri) > len(best.uri)):
            best = entry
    return best.policy if best is not None else EMPTY


def notice(entry: Entry) -> str:
    """The text of the warning that reports the problems of one policy file."""
    return f"Python Memory Guardian policy {entry.path}: " + "; ".join(entry.problems)
