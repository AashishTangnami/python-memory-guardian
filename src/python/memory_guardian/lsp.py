"""
Python Memory Guardian - language server (pygls 2.x, stdio).

Analysis lives in rules/; message text in messages.json; interpreter facts
come from probe.py. The VS Code client runs probe.py with the user's
configured interpreter and passes the result as initializationOptions.profile.
Because this server itself runs on that same interpreter, it can also probe
in-process when the client sends nothing.

The editor starts it through guardian_server.py, beside this package's folder. That launcher
imports _vendor first, which puts the packages bundled in src/python/libs ahead of any other
pygls. This module imports pygls and lsprotocol as it finds them, and never touches sys.path.

The client also sends the project's policy files (.memory-guardian.json) as
initializationOptions.policies; rules/policy.py loads them, and each document is
analysed under the policy of the nearest folder that holds it.
"""
from __future__ import annotations

import asyncio
import os

from lsprotocol import types as lsp
from pygls.lsp.server import LanguageServer

from . import __version__, probe, rules

DEBOUNCE_SECONDS = 0.35

server = LanguageServer("python-memory-guardian", __version__)
FACTS: dict = {}
POLICIES: list = []          # rules.policy.Entry, one per policy file the client sent
_pending: dict[str, asyncio.TimerHandle] = {}


@server.feature(lsp.INITIALIZE)
def on_initialize(ls: LanguageServer, params: lsp.InitializeParams):
    opts = params.initialization_options or {}
    profile = opts.get("profile") if isinstance(opts, dict) else None
    FACTS.clear()
    try:
        # An explicit empty profile means the configured target probe failed.
        # Do not replace container facts with measurements of the host runtime.
        FACTS.update(profile if isinstance(profile, dict) else probe.probe())
    except Exception:  # never fail startup over the probe; messages go neutral
        pass
    try:
        POLICIES[:] = rules.policy.from_options(opts.get("policies") if isinstance(opts, dict) else None)
    except Exception:  # never fail startup over a policy; built-in behaviour applies
        POLICIES.clear()


@server.feature(lsp.INITIALIZED)
def on_initialized(ls: LanguageServer, params: lsp.InitializedParams):
    """Report each policy file that has problems once. Its valid entries are in effect."""
    for entry in POLICIES:
        if entry.problems:
            ls.window_show_message(lsp.ShowMessageParams(
                type=lsp.MessageType.Warning, message=rules.policy.notice(entry)))


def _lsp_range(span: rules.SourceRange) -> lsp.Range:
    return lsp.Range(
        start=lsp.Position(line=span.start.line, character=span.start.character),
        end=lsp.Position(line=span.end.line, character=span.end.character),
    )


def _lsp_diagnostic(diagnostic: rules.Diagnostic) -> lsp.Diagnostic:
    """Convert the final result at publication. The rule engine already computed UTF-16 columns."""
    related = [
        lsp.DiagnosticRelatedInformation(
            location=lsp.Location(uri=item.location.uri, range=_lsp_range(item.location.range)),
            message=item.message,
        )
        for item in diagnostic.related_information or ()
    ]
    return lsp.Diagnostic(
        range=_lsp_range(diagnostic.range), severity=lsp.DiagnosticSeverity(diagnostic.severity),
        source=diagnostic.source, code=diagnostic.code, message=diagnostic.message,
        related_information=related or None, data=diagnostic.data,
    )


def _publish(ls: LanguageServer, uri: str) -> None:
    if (h := _pending.pop(uri, None)) is not None:
        h.cancel()
    doc = ls.workspace.get_text_document(uri)
    diags = rules.analyze(doc.source, uri, FACTS, rules.policy.select(POLICIES, uri))
    if diags is None:
        return  # syntax error while typing: keep last good diagnostics
    ls.text_document_publish_diagnostics(lsp.PublishDiagnosticsParams(
        uri=uri, diagnostics=[_lsp_diagnostic(d) for d in diags], version=doc.version))


def _schedule(ls: LanguageServer, uri: str) -> None:
    if (h := _pending.pop(uri, None)) is not None:
        h.cancel()
    _pending[uri] = asyncio.get_event_loop().call_later(DEBOUNCE_SECONDS, _publish, ls, uri)


@server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
def did_open(ls: LanguageServer, params: lsp.DidOpenTextDocumentParams):
    _publish(ls, params.text_document.uri)


@server.feature(lsp.TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: LanguageServer, params: lsp.DidChangeTextDocumentParams):
    _schedule(ls, params.text_document.uri)


@server.feature(lsp.TEXT_DOCUMENT_DID_SAVE)
def did_save(ls: LanguageServer, params: lsp.DidSaveTextDocumentParams):
    _publish(ls, params.text_document.uri)


@server.feature(lsp.TEXT_DOCUMENT_DID_CLOSE)
def did_close(ls: LanguageServer, params: lsp.DidCloseTextDocumentParams):
    if (h := _pending.pop(params.text_document.uri, None)) is not None:
        h.cancel()
    ls.text_document_publish_diagnostics(
        lsp.PublishDiagnosticsParams(uri=params.text_document.uri, diagnostics=[]))


def main() -> None:
    """Serve on stdin and stdout until the client ends the session."""
    # Developer hook: PMG_DEBUGPY=5678 makes the server wait for a debugger to attach
    # (VS Code: "Python Debugger: Remote Attach" on localhost:5678). Requires debugpy.
    port = os.environ.get("PMG_DEBUGPY")
    if port:
        import debugpy
        debugpy.listen(("127.0.0.1", int(port)))
        debugpy.wait_for_client()
    server.start_io()


if __name__ == "__main__":
    main()
