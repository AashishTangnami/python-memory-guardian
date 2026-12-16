"""Debounced diagnostics must not outlive their documents; one version number in every place."""
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src' / 'python'))
import guardian_server as server


class ServerLifecycle(unittest.TestCase):
    def test_publish_preserves_source_locations_and_evidence(self):
        uri = 'file:///review.py'
        ls = Mock()
        text = "pool = []\ndef add(x):\n    pool.append(x)\n    a = '😀'; b = cur.fetchall()\n"
        ls.workspace.get_text_document.return_value = SimpleNamespace(source=text, version=17)
        server._publish(ls, uri)
        (params,) = ls.text_document_publish_diagnostics.call_args.args
        self.assertEqual((params.uri, params.version), (uri, 17))
        growth, fetch = params.diagnostics
        self.assertIsInstance(growth, server.lsp.Diagnostic)
        self.assertIs(growth.severity, server.lsp.DiagnosticSeverity.Information)
        self.assertEqual((growth.source, growth.code), ('Python Memory Guardian', 'memory-swell.module-growth'))
        (related,) = growth.related_information
        self.assertEqual(related.location, server.lsp.Location(uri=uri, range=server.lsp.Range(
            start=server.lsp.Position(2, 4), end=server.lsp.Position(2, 18))))
        self.assertEqual(related.message, '`pool` grows here, in add()')
        self.assertIsNone(fetch.related_information)
        self.assertIs(fetch.severity, server.lsp.DiagnosticSeverity.Warning)
        self.assertEqual(fetch.range, server.lsp.Range(start=server.lsp.Position(3, 22), end=server.lsp.Position(3, 30)))
        self.assertEqual(fetch.data['evidence']['source'],
                         dict(uri=uri, line=4, column=22, end_line=4, end_column=30))

    def test_invalid_source_keeps_findings_but_clean_source_clears_them(self):
        ls = Mock()
        doc = SimpleNamespace(source='def unfinished(', version=2)
        ls.workspace.get_text_document.return_value = doc
        server._publish(ls, 'file:///review.py')
        ls.text_document_publish_diagnostics.assert_not_called()
        doc.source, doc.version = 'x = 1', 3
        server._publish(ls, 'file:///review.py')
        (params,) = ls.text_document_publish_diagnostics.call_args.args
        self.assertEqual((params.version, params.diagnostics), (3, []))

    def test_close_cancels_pending_work(self):
        uri = 'file:///review.py'
        handle = Mock()
        server._pending[uri] = handle
        ls = Mock()
        server.did_close(ls, SimpleNamespace(text_document=SimpleNamespace(uri=uri)))
        handle.cancel.assert_called_once()
        self.assertNotIn(uri, server._pending)
        self.assertEqual(ls.text_document_publish_diagnostics.call_args.args[0].diagnostics, [])

    def test_explicit_empty_probe_stays_neutral(self):
        with patch.object(server.probe, 'probe') as probe:
            server.on_initialize(Mock(), SimpleNamespace(initialization_options={'profile': {}}))
            probe.assert_not_called()
            self.assertEqual(server.FACTS, {})


class Versions(unittest.TestCase):
    def test_one_version_in_every_place_and_a_changelog_section_for_it(self):
        """Every change that ships raises the version (docs/05-build-and-release.md, Version numbers).
        The manifest, its lock file, the Rust crate and the Python server each hold the number, and
        neither server reads the manifest."""
        root = Path(__file__).resolve().parents[2]
        manifest = json.loads((root / 'package.json').read_text(encoding='utf-8'))['version']
        lock = json.loads((root / 'package-lock.json').read_text(encoding='utf-8'))
        cargo = re.search(r'^version = "([^"]+)"', (root / 'src' / 'rust' / 'Cargo.toml').read_text(encoding='utf-8'), re.M)
        self.assertRegex(manifest, r'^\d+\.\d+\.\d+$')
        found = {'package-lock.json': lock['version'], 'package-lock.json packages': lock['packages']['']['version'],
                 'src/rust/Cargo.toml': cargo and cargo.group(1), 'guardian_server.py': server.server.version}
        self.assertEqual(found, dict.fromkeys(found, manifest))
        sections = re.findall(r'^## (.+)$', (root / 'CHANGELOG.md').read_text(encoding='utf-8'), re.M)
        self.assertEqual(sections[0], manifest, 'the first section of CHANGELOG.md is for the current version')


if __name__ == '__main__':
    unittest.main()
