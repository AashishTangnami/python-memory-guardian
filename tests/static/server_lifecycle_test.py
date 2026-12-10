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
