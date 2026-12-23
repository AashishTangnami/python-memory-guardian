"""One analysis run, the counterpart of src/rust/src/analyze.rs."""
from __future__ import annotations

import ast
import re

from .index import index_file
from .list_once import _list_once
from .module_growth import _module_growth
from .messages import render, summary
from .model import Diagnostic, Location, RelatedInformation
from .policy import EMPTY, MARKER as SUPPRESS, SEVERITY, Policy
from .positions import _range, _scopes, prefix, scope_label
from .tables import DEFAULT_TRAITS, RULE_TRAITS
from .visitor import Visitor

SOURCE = "Python Memory Guardian"
# The line ends that `ast` counts. str.splitlines also splits on form feed, vertical tab, U+2028
# and others, which moved every later line: ranges and suppression comments were read one line off.
_LINE_END = re.compile(r"\r\n|\r|\n")


def split_lines(source: str) -> list[str]:
    """`source` as the lines that `ast` line numbers index (never empty)."""
    return _LINE_END.split(source)


def analyze(source: str, uri: str = "file:///untitled.py", facts: dict | None = None,
            policy: Policy | None = None) -> list[Diagnostic] | None:
    """Diagnostics for `source`, or None if it does not parse (mid-typing) or nests too deeply.
    `policy` is the project policy that applies to this document (rules/policy.py); None means none."""
    # An expression that chains hundreds of operators or calls (generated code) is deeper than the
    # interpreter lets `ast` or the visitor recurse. That file is skipped, as the Rust server skips a
    # tree deeper than its MAX_DEPTH; neither server stops.
    if source.startswith("\ufeff"):
        # A byte order mark that a client left in the text (VS Code removes it). `ast` refuses the
        # character; a form feed is white space to `ast` and one column wide, as the mark is.
        source = "\f" + source[1:]
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):   # ValueError: a null character
        return None
    try:
        return _analyze(tree, source, uri, facts or {}, policy or EMPTY)
    except RecursionError:
        return None


def _analyze(tree: ast.Module, source: str, uri: str, facts: dict, policy: Policy) -> list[Diagnostic]:
    levelled = bool(policy.levels or policy.declared)
    lines = split_lines(source)
    v = Visitor(index_file(tree), facts, tree, policy)
    v.visit(tree)
    v.out.extend(_list_once(tree, v.parents))
    v.out.extend(_module_growth(tree, v.idx.imports, v.parents))
    scopes = _scopes(tree)

    diags, seen, once = [], set(), {}     # once: index in diags -> (code, group)
    for fd in v.out:
        rng = _range(lines, fd.node, fd.span)
        key = (rng.start.line, rng.start.character, fd.key)
        if key in seen:
            continue
        # The level: the policy's when it names this code or its group, else the rule's own.
        severity, level_source, rejected = fd.severity, "default", ""
        if levelled and (level := policy.level(fd.key)) is not None:
            if level == "off":
                continue
            severity, level_source = SEVERITY[level], "policy"
        # A suppression comment on the finding's line: applied, or refused by the policy with a
        # sentence that says why, or about other codes.
        if SUPPRESS in lines[rng.start.line]:
            rejected = policy.suppressed(fd.key, lines[rng.start.line])
            if rejected is True:
                continue
        seen.add(key)
        related = [RelatedInformation(
            location=Location(uri=uri, range=_range(lines, n)), message=m)
            for n, m in fd.related] or None
        start = (fd.span[0], fd.span[1]) if fd.span else (fd.node.lineno, fd.node.col_offset)
        head = prefix(scope_label(scopes, start), fd.subject)
        strength, fix_safety = RULE_TRAITS.get(fd.key, DEFAULT_TRAITS)
        if fd.once is not None:
            once[len(diags)] = (fd.key, fd.once)
        diags.append(Diagnostic(
            range=rng, severity=severity, source=SOURCE, code=fd.key, related_information=related,
            message=head + (render(fd.key, facts, fd.local) if fd.text is None else fd.text) + rejected,
            summary=head + (summary(fd.key, fd.local) if fd.text is None else fd.text) + rejected,
            data={"schema_version": 3, "analysis": "static", "category": fd.key,
                  "severity": int(severity), "level_source": level_source,
                  "status": "potential", "confidence": "static",
                  "fix_safety": fix_safety,
                  "workload": None, "impact": None, "trace_artifact": None,
                  "availability": {"workload": "unavailable", "impact": "unavailable",
                                   "trace_artifact": "unavailable"},
                  "evidence": {"kind": "syntax", "strength": strength, "measured": False,
                               "source": {"uri": uri, "line": rng.start.line + 1,
                                          "column": rng.start.character,
                                          "end_line": rng.end.line + 1,
                                          "end_column": rng.end.character},
                               "scope": scope_label(scopes, start), "subject": fd.subject},
                  "reproduction": {"source_uri": uri,
                                   "steps": ["Analyze the same source document with the saved interpreter probe facts."]}}))
    # By position, and then the first of each group that is reported once. It carries where the others
    # are, so that the editor can show it at the one a profile measured as hot.
    ordered = sorted(enumerate(diags), key=lambda row: (row[1].range.start.line, row[1].range.start.character))
    reported, kept = {}, []
    for i, diag in ordered:
        if i in once:
            if (first := reported.get(once[i])) is not None:
                start, end = diag.range.start, diag.range.end
                first.data.setdefault("other_sites", []).append(
                    {"line": start.line, "character": start.character,
                     "end_line": end.line, "end_character": end.character})
                continue
            reported[once[i]] = diag
        kept.append(diag)
    return kept
