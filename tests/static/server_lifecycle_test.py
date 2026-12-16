"""Debounced diagnostics must not outlive their documents; one version number in every place."""
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src' / 'python'))
import _vendor  # noqa: F401  (the bundled pygls, as the guardian_server.py launcher loads it)
import memory_guardian
from memory_guardian import lsp as server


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
        The manifest, its lock file, the Rust crate and the Python package each hold the number, and
        neither server reads the manifest. The Python server and the pip package (pyproject.toml) read
        the package's `__version__`, so they cannot differ from it."""
        root = Path(__file__).resolve().parents[2]
        manifest = json.loads((root / 'package.json').read_text(encoding='utf-8'))['version']
        lock = json.loads((root / 'package-lock.json').read_text(encoding='utf-8'))
        cargo = re.search(r'^version = "([^"]+)"', (root / 'src' / 'rust' / 'Cargo.toml').read_text(encoding='utf-8'), re.M)
        self.assertRegex(manifest, r'^\d+\.\d+\.\d+$')
        found = {'package-lock.json': lock['version'], 'package-lock.json packages': lock['packages']['']['version'],
                 'src/rust/Cargo.toml': cargo and cargo.group(1), 'memory_guardian/__init__.py': memory_guardian.__version__,
                 'memory_guardian/lsp.py': server.server.version}
        self.assertEqual(found, dict.fromkeys(found, manifest))
        project = (root / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('dynamic = ["version", "readme"]', project, 'the pip package holds no version number of its own')
        self.assertNotRegex(project, r'(?m)^version\s*=')
        self.assertIn('[tool.hatch.version]\npath = "src/python/memory_guardian/__init__.py"', project)
        sections = re.findall(r'^## (.+)$', (root / 'CHANGELOG.md').read_text(encoding='utf-8'), re.M)
        self.assertEqual(sections[0], manifest, 'the first section of CHANGELOG.md is for the current version')

    def test_the_check_before_an_upload_stops_for_a_wrong_tag_and_for_the_licence_placeholder(self):
        """scripts/ci/publish_check.py runs first in publish-python.yml, because a version that is on
        PyPI can never be replaced. LICENSE is tested as it is now: with the placeholder, every run fails."""
        root = Path(__file__).resolve().parents[2]
        placeholder = '<copyright holder>' in (root / 'LICENSE').read_text(encoding='utf-8')

        def run(*arguments):
            done = subprocess.run([sys.executable, str(root / 'scripts' / 'ci' / 'publish_check.py'), *arguments],
                                  capture_output=True, text=True, encoding='utf-8', timeout=60)
            return done.returncode, done.stderr

        for arguments in ((), ('',), ('v' + memory_guardian.__version__,)):     # by hand, on a branch, on the right tag
            status, err = run(*arguments)
            self.assertEqual((status, 'LICENSE still says' in err), (1, True) if placeholder else (0, False), err)
            self.assertNotIn('the tag', err)
        status, err = run(memory_guardian.__version__)                          # the number without the v
        self.assertEqual(status, 1)
        self.assertIn(f'the tag must be v{memory_guardian.__version__}', err)


if __name__ == '__main__':
    unittest.main()
