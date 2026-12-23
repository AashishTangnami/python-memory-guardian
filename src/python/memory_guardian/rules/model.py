"""AST findings and the diagnostics shared by the Python checker and editor server."""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from enum import IntEnum


class Severity(IntEnum):
    """Numeric levels in PMG's static evidence, in order of decreasing severity."""
    Error = 1
    Warning = 2
    Information = 3
    Hint = 4


@dataclass
class Finding:
    """A candidate before deduplication, policy checks and message rendering."""
    node: ast.AST
    key: str
    severity: Severity
    local: dict = field(default_factory=dict)
    span: tuple[int, int, int] | None = None
    related: list[tuple[ast.AST, str]] = field(default_factory=list)
    subject: str | None = None
    text: str | None = None  # a declared policy rule carries its own message text
    once: object = None  # findings of one code with the same value are reported one time


@dataclass(frozen=True)
class Position:
    """Zero-based line and UTF-16 column, after conversion from AST byte offsets."""
    line: int
    character: int


@dataclass(frozen=True)
class SourceRange:
    start: Position
    end: Position


@dataclass(frozen=True)
class Location:
    uri: str
    range: SourceRange


@dataclass(frozen=True)
class RelatedInformation:
    location: Location
    message: str


@dataclass(frozen=True)
class Diagnostic:
    """One reported issue. Only the analysis passes need to keep AST nodes."""
    range: SourceRange
    severity: Severity
    source: str
    code: str
    message: str
    related_information: list[RelatedInformation] | None
    data: dict
    # The finding in one line, for the check command: the scope and subject of `message`, then the
    # rule's 'short' text in place of the whole advice. The servers publish `message` and never this.
    summary: str = ""
