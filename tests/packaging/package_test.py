"""Check the built VSIX contents and start its bundled server on this Python.

Usage: python tests/packaging/package_test.py path/to/extension.vsix
Run with the oldest and newest supported interpreters after packaging.
"""
from pathlib import Path
import sys
import json
import re
import subprocess
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'static'))
from parity_test import run  # noqa: E402


# The only files a VSIX may hold, as .vscodeignore names them. vsce adds the two manifest files at the
# top of the archive and may add the licence and readme under another letter case.
SHIPPED = (
    re.compile(r'(extension\.vsixmanifest|\[Content_Types\]\.xml)'),
    re.compile(r'extension/(package\.json|readme\.md|changelog\.md|license(\.txt|\.md)?)', re.IGNORECASE),
    re.compile(r'extension/(images/icon\.png|dist/extension\.js|schemas/memory-guardian-policy\.schema\.json)'),
    re.compile(r'extension/bin/guardian-server(\.exe)?'),
    re.compile(r'extension/src/python/[^/]+\.py'),
    re.compile(r'extension/src/python/memory_guardian/messages\.json'),
    re.compile(r'extension/src/python/(memory_guardian|memory_guardian/rules|pmg_profiler|pmg_service)/[^/]+\.py'),
    re.compile(r'extension/src/python/libs/(?!.*__pycache__/).+\.py'),
    re.compile(r'extension/src/python/libs/[^/]+\.dist-info/.+'),
)


def shipped(name):
    """True when `name`, a path in the VSIX, is a file that the extension needs or the Marketplace shows."""
    return any(pattern.fullmatch(name) for pattern in SHIPPED)


def check_package(archive):
    with zipfile.ZipFile(archive) as package, tempfile.TemporaryDirectory() as temp:
        names = set(package.namelist())
        python = 'extension/src/python/'
        required = {'extension/dist/extension.js', 'extension/schemas/memory-guardian-policy.schema.json'} | {python + name for name in (
            'guardian_server.py', '_vendor.py', 'pmg_profile.py', 'pmg_diagnostics.py', 'pmg_check.py',
            'memory_guardian/__init__.py', 'memory_guardian/lsp.py', 'memory_guardian/check.py',
            'memory_guardian/probe.py', 'memory_guardian/messages.json',
            *('memory_guardian/rules/' + name for name in (
                '__init__.py', 'policy.py', 'tables.py', 'messages.py', 'syntax.py', 'index.py', 'model.py',
                'module_growth.py', 'threads.py', 'visitor.py', 'list_once.py', 'positions.py', 'analyze.py')),
            'pmg_profiler/__init__.py', 'pmg_profiler/_contract.py', 'pmg_profiler/common.py', 'pmg_profiler/cli.py', 'pmg_profiler/runner.py',
            'pmg_profiler/backends.py', 'pmg_profiler/target.py',
            'pmg_profiler/session.py', 'pmg_profiler/measurements.py', 'pmg_profiler/system.py',
            'pmg_profiler/sampler.py', 'pmg_profiler/memory.py',
            'pmg_profiler/timeline.py', 'pmg_profiler/retention.py', 'pmg_profiler/sources.py',
            'pmg_profiler/line_monitor.py', 'pmg_profiler/trace_function.py', 'pmg_profiler/gc_recorder.py',
            'pmg_profiler/report.py', 'pmg_profiler/allocations.py', 'pmg_profiler/guard.py',
            'pmg_profiler/service.py', 'pmg_service/sitecustomize.py',
            'libs/pygls/__init__.py', 'libs/cattrs/__init__.py', 'libs/lsprotocol/types.py',
            'libs/exceptiongroup/__init__.py', 'libs/typing_extensions.py',
        )}
        assert required <= names, 'Missing runtime files: ' + str(required - names)
        unexpected = sorted(name for name in names if not shipped(name))
        assert not unexpected, ('Files in the VSIX that the extension does not need (keep .vscodeignore and '
                                'SHIPPED in step): ' + str(unexpected[:10]))
        package.extractall(temp)
        server = Path(temp) / 'extension' / 'src' / 'python' / 'guardian_server.py'
        diagnostics = run([sys.executable, str(server)], {}, 'rows = cursor.fetchall()\n')
        assert [row[4] for row in diagnostics] == ['heap-inflation'], diagnostics
        print('PASS packaged runtime files and exclusions')
        print('PASS packaged Python server on Python ' + sys.version.split()[0])
        target = Path(temp) / 'fixture.py'
        target.write_text('print("packaged fixture")\n')
        output = Path(temp) / 'profile.json'
        result = subprocess.run([sys.executable, str(server.with_name('pmg_profile.py')),
            '--memory', 'off', '--diagnostics', '--out', str(output), str(target)],
            capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        profile = json.loads(output.read_text())
        assert profile['allocation_backend']['backend'] == 'sampled'
        assert profile['diagnostics']['instrumentation'] == 'cooperative'
        print('PASS packaged profiler and diagnostic helper imports')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python tests/packaging/package_test.py path/to/extension.vsix')
    check_package(sys.argv[1])
