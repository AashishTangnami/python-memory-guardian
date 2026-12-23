"""Check the built wheel: its contents, then the installed `pmg` command in a clean virtual environment.

Usage: python tests/packaging/wheel_test.py [--with-lsp] [--keep] [path/to/wheel]

Without a path it takes dist/python/python_memory_guardian-<version>-py3-none-any.whl, the file that
`npm run build:python` writes. Run it with the oldest and newest supported interpreters after a build:
the environment is made with the venv module of the interpreter that runs this file.

The wheel is installed with `pip --no-index`, so the test needs no network, and the install fails if the
package needs any other package. Each installed command is then compared with the same command run from
the checkout on the same interpreter. --with-lsp also installs the `lsp` extra from the package index
(network) and asks the installed server for diagnostics. --keep leaves the environment in place and
prints its folder.

Exit status: 0 every check passed; 1 a check failed; 2 the wheel is missing or the environment could
not be made.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'src' / 'python'
FIXTURES = ROOT / 'tests' / 'fixtures' / 'static'
VERSION = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))['version']
DISTRIBUTION = 'python_memory_guardian'
REPOSITORY = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))['repository']['url'][:-len('.git')]
# What a wheel holds, as pyproject.toml names it ([tool.hatch.build.targets.wheel]): three folders and
# two files of src/python, each at the top of site-packages.
FOLDERS = ('memory_guardian', 'pmg_profiler', 'pmg_service')
FILES = ('pmg_profile.py', 'pmg_diagnostics.py')
# In src/python for the extension only: the launchers that `pmg` replaces, and the bundled packages.
LEFT_OUT = ('guardian_server.py', 'pmg_check.py', '_vendor.py', 'libs/')
# The environment of every command: nothing that points Python at the checkout or at another environment.
ENVIRONMENT = dict({key: value for key, value in os.environ.items()
                    if key not in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'VIRTUAL_ENV', 'PMG_SUMMARY', 'BROWSER')},
                   PYTHONUTF8='1', PIP_DISABLE_PIP_VERSION_CHECK='1')

failures = []


def same_file(first, second):
    """Two spellings of one path: Windows compares without case, and a temporary folder can be a link."""
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def check(ok, label, detail=''):
    print(('PASS ' if ok else 'FAIL ') + label + ('' if ok or detail == '' else '\n     ' + str(detail)[:1500]))
    if not ok:
        failures.append(label)
    return ok


def run(command, cwd, extra=None, timeout=300):
    done = subprocess.run([str(part) for part in command], cwd=cwd, env=dict(ENVIRONMENT, **(extra or {})),
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def source_files():
    """The files of src/python that belong in a wheel, as paths from the top of site-packages."""
    names = set(FILES)
    for folder in FOLDERS:
        for path in (SOURCE / folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix in ('.py', '.json', '.html'):
                names.add(path.relative_to(SOURCE).as_posix())
    return names


def check_contents(wheel):
    """The archive holds exactly the package sources, the entry point and metadata without a dependency."""
    info = f'{DISTRIBUTION}-{VERSION}.dist-info/'
    with zipfile.ZipFile(wheel) as archive:
        names = {name for name in archive.namelist() if not name.endswith('/')}
        metadata = archive.read(info + 'METADATA').decode('utf-8') if info + 'METADATA' in names else ''
        entry_points = archive.read(info + 'entry_points.txt').decode('utf-8') if info + 'entry_points.txt' in names else ''
    code, expected = {name for name in names if not name.startswith(info)}, source_files()
    check(code == expected, f'the wheel holds the {len(expected)} files of the package and the profiler, and no other',
          f'missing: {sorted(expected - code)}; not expected: {sorted(code - expected)} (keep pyproject.toml and this test in step)')
    check(not [name for name in names if name.startswith(LEFT_OUT) or '__pycache__' in name],
          'the launchers of the extension, _vendor.py, libs/ and compiled files are left out')
    check({info + name for name in ('METADATA', 'WHEEL', 'RECORD', 'entry_points.txt', 'licenses/LICENSE')} <= names,
          'the metadata folder holds the entry points and the licence', sorted(name for name in names if name.startswith(info)))
    fields = [line.split(': ', 1) for line in metadata.split('\n\n', 1)[0].splitlines() if ': ' in line]
    values = lambda key: [value for name, value in fields if name == key]   # noqa: E731
    check(values('Version') == [VERSION] and values('Requires-Python') == ['>=3.9'],
          f'the metadata gives version {VERSION} (package.json) and Python 3.9 or later', (values('Version'), values('Requires-Python')))
    check(sorted(values('Provides-Extra')) == ['lsp', 'memray'] and all('extra ==' in value for value in values('Requires-Dist')),
          'the package requires no other package; pygls, lsprotocol and memray belong to the extras', values('Requires-Dist'))
    check(re.search(r'(?m)^\[console_scripts\]\npmg = memory_guardian\.cli:main$', entry_points) is not None,
          'the console script is pmg = memory_guardian.cli:main', entry_points)
    # The page on PyPI: README.md, where PyPI resolves no relative link (pyproject.toml rewrites them).
    page = metadata.split('\n\n', 1)[1] if '\n\n' in metadata else ''
    targets = re.findall(r'\]\(([^)\s]+)\)', page)
    relative = [target for target in targets if not re.match(r'https?://|mailto:|#', target)]
    raw = f'https://raw.githubusercontent.com/AashishTangnami/python-memory-guardian/v{VERSION}/'
    tagged = [target for target in targets if target.startswith((f'{REPOSITORY}/blob/v{VERSION}/', raw))]
    written = re.findall(r'\]\((?!https?://|mailto:|#)([^)\s]+)\)', (ROOT / 'README.md').read_text(encoding='utf-8'))
    check(values('Description-Content-Type') == ['text/markdown'] and '\n# Python Memory Guardian\n' in page
          and not relative and len(tagged) == len(written) > 0 and '$HFPR' not in page,
          f'the page for PyPI is README.md, with its {len(written)} links and images into the repository made absolute at the tag v{VERSION}',
          f'still relative: {relative[:5]}; at the tag: {len(tagged)} of {len(written)}')


class Installed:
    """A new virtual environment of this interpreter with the wheel installed."""

    def __init__(self, wheel, folder):
        self.work = folder / 'work'
        self.work.mkdir()
        venv = folder / 'venv'
        made = subprocess.run([sys.executable, '-m', 'venv', str(venv)], env=ENVIRONMENT, capture_output=True, text=True)
        scripts = venv / ('Scripts' if os.name == 'nt' else 'bin')
        suffix = '.exe' if os.name == 'nt' else ''
        self.python, self.pmg = scripts / ('python' + suffix), scripts / ('pmg' + suffix)
        if made.returncode or not self.python.is_file():
            sys.exit(self.stop(f'no virtual environment could be made with {sys.executable} -m venv: {made.stderr}'))
        before = self.packages()
        self.install = self.pip('install', '--no-index', str(wheel))
        self.added = self.packages() - before
        facts = "import json, sys, sysconfig; print(json.dumps([sys.executable, sysconfig.get_paths()['purelib']]))"
        self.executable, self.site = json.loads(run([self.python, '-c', facts], self.work)[1])

    @staticmethod
    def stop(message):
        print(message, file=sys.stderr)
        return 2

    def pip(self, *arguments):
        return run([self.python, '-m', 'pip', *arguments], self.work, timeout=600)

    def packages(self):
        status, out, err = self.pip('list', '--format', 'json')
        if status:
            sys.exit(self.stop(f'pip does not run in the new environment: {err}'))
        return {row['name'].lower().replace('_', '-') for row in json.loads(out)}

    def write(self, name, text):
        (self.work / name).write_text(text, encoding='utf-8')
        return self.work / name


def check_install(env):
    status, out, err = env.install
    check(status == 0 and env.added == {'python-memory-guardian'},
          'pip installs the wheel without a package index, and it adds no other package', (sorted(env.added), err[-600:]))
    if not check(env.pmg.is_file(), f'the environment has the {env.pmg.name} command'):
        return False
    for command in ([env.pmg], [env.python, '-m', 'memory_guardian']):
        check(run(command + ['--version'], env.work) == (0, f'pmg {VERSION}\n', ''),
              f'{" ".join(Path(part).name if os.sep in str(part) else str(part) for part in command)} --version prints pmg {VERSION}')
    program = ('import json, sys, memory_guardian, memory_guardian.check, pmg_profiler, pmg_diagnostics\n'
               'print(json.dumps({"files": [m.__file__ for m in (memory_guardian, pmg_profiler, pmg_diagnostics)],\n'
               '                  "server": sorted({"pygls", "lsprotocol", "_vendor", "memory_guardian.lsp"} & sys.modules.keys())}))')
    status, out, err = run([env.python, '-I', '-c', program], env.work)
    loaded = json.loads(out) if status == 0 else {'files': [], 'server': [err]}
    check(len(loaded['files']) == 3 and all(same_file(Path(file).parents[file.endswith('__init__.py')], env.site) for file in loaded['files']),
          'memory_guardian, pmg_profiler and pmg_diagnostics import from site-packages, not from the checkout', loaded['files'])
    check(loaded['server'] == [], 'the package and the checker load no module of the language server', loaded['server'])
    return True


def check_static(env):
    """`pmg check` against pmg_check.py of the checkout, on every rule fixture: rows, messages and status."""
    def rows(command, *arguments):
        status, out, err = run(command + list(arguments), FIXTURES)
        # a size that the probe measures can differ by a byte between two starts of the interpreter,
        # and only `pmg check` names the explain command in the hint after concise findings
        return status, re.sub(r'\d+ B\b', 'N B', out), err.replace('; pmg explain CODE explains one rule.', '.')

    installed, checkout = [env.pmg, 'check'], [env.python, SOURCE / 'pmg_check.py']
    json_rows = rows(installed, '--format', 'json', '.')
    try:
        count = len(json.loads(json_rows[1]))
    except ValueError:
        count = 0
    check(json_rows == rows(checkout, '--format', 'json', '.') and count > 100,
          f'pmg check gives the rows, result line and exit status of pmg_check.py on the rule fixtures ({count} findings)',
          (json_rows[0], json_rows[2][-400:]))
    failing = rows(installed, '--fail-on', 'warning', 'sample.py')
    check(failing[0] == 1 and failing == rows(checkout, '--fail-on', 'warning', 'sample.py'),
          'pmg check --fail-on warning exits with status 1 and the same text', failing[2])
    absent = rows(installed, 'sample.py', 'absent.py')
    check(absent[0] == 2 and absent == rows(checkout, 'sample.py', 'absent.py'),
          'pmg check exits with status 2 for a path that does not exist', absent[2])
    full = rows(installed, '--format', 'full', 'sample.py')
    check(full[0] == 0 and full == rows(checkout, '--format', 'full', 'sample.py') and len(full[1]) > 3 * len(failing[1]),
          'pmg check --format full prints the whole messages, the same text as pmg_check.py', full[2])
    messages = json.loads((SOURCE / 'memory_guardian' / 'messages.json').read_text(encoding='utf-8'))
    status, out, err = run([env.pmg, 'explain', 'heap-inflation'], env.work)
    check(status == 0 and out.startswith('heap-inflation\n  ' + messages['heap-inflation']['short'] + '\n')
          and 'Heap Inflation candidate (CPython' in out,
          'pmg explain prints the short text of a rule and its whole message, sized for this interpreter', out[:300] + err)
    status, out, err = run([env.pmg, 'explain'], env.work)
    listed = [line.split()[0] for line in out.splitlines()]
    check(status == 0 and listed == [code for code in messages if not code.startswith('_')],
          f'pmg explain without a code lists the {len(listed)} rules of messages.json')
    status, out, err = run([env.pmg, 'lsp'], env.work)
    check(status == 2 and out == '' and "pip install 'python-memory-guardian[lsp]'" in err,
          'pmg lsp without the lsp extra exits with status 2 and names the extra to install', err)


JOB = '''\
import json
import sys

block = bytearray(8000000)                      # allocated at module level


def build(count):
    return [bytes(1000) for _ in range(count)]  # allocated one call below module level


kept = build(8000)
print(json.dumps({"argv": sys.argv[1:], "path": sys.path}))
'''


def kept_memory(profile):
    """The call paths that hold a megabyte or more when the script ends, with names in place of table
    indexes: ((file name, line, function, user code), ...) and the truncated flag of each path."""
    table = profile['memory_stacks']['frames']

    def frame(index):
        entry = table[index]
        return Path(entry['file']).name, entry['line'], entry['name'], entry['user']
    return sorted((tuple(frame(index) for index in stack['frames']), stack['truncated'])
                  for stack in profile['memory_stacks']['exit']['stacks'] if stack['bytes'] >= 1 << 20)


def check_profiler(env):
    """`pmg profile` against pmg_profile.py of the checkout on one script, in precise mode under the guard."""
    job = env.write('job.py', JOB)
    arguments = ['--frames', '9', '-m', 'x']        # options of the profiler too; after the script they are the script's
    plain = run([env.python, job, *arguments], env.work)
    results = {}
    for name, command in (('installed', [env.pmg, 'profile']), ('checkout', [env.python, SOURCE / 'pmg_profile.py'])):
        out_file = env.work / 'out' / (name + '.json')
        status, out, err = run(command + ['--memory', 'precise', '--out', out_file, job, *arguments], env.work)
        results[name] = (status, out, json.loads(out_file.read_text(encoding='utf-8')) if out_file.is_file() else None, err)
    status, out, profile, err = results['installed']
    if not check(status == 0 and profile is not None, 'pmg profile --memory precise runs the script under the guard and writes the profile', err[-800:]):
        return
    check(out == plain[1], 'the script gets its arguments unchanged and the import path that plain python gives it',
          (out, plain[1]))
    unguarded = run([env.pmg, 'profile', '--memory', 'off', '--memory-guard', 'off', '--out', env.work / 'out' / 'off.json', job, *arguments], env.work)
    check(unguarded[:2] == plain[:2], 'the same without the guard', unguarded)
    command = profile['run']['command']
    check(same_file(command[0], env.executable) and same_file(command[1], Path(env.site) / 'pmg_profile.py')
          and profile['run']['argv'] == arguments,
          'the profile records the installed pmg_profile.py on the interpreter of the environment as its command', command)
    check(len(profile['files']) == 1 and same_file(next(iter(profile['files'])), job),
          'only the script is user code: no file of site-packages has line data', list(profile['files']))
    site = os.path.normcase(os.path.realpath(env.site))
    installed_frames = {(Path(f['file']).name, f['name']) for f in profile['memory_stacks']['frames']
                        if not f['user'] and os.path.normcase(os.path.realpath(f['file'])).startswith(site)}
    check({('pmg_profile.py', '<module>'), ('runner.py', 'run')} <= installed_frames,
          'the frames below the script are pmg_profile.py and run(), as from the checkout, and are not user code', sorted(installed_frames))
    reference = results['checkout'][2]
    held = kept_memory(profile)
    check(reference is not None and held == kept_memory(reference) and len(held) >= 2,
          f'memory held at exit has the call paths and truncated flags of a run from the checkout ({len(held)} paths of 1 MB or more)',
          (held, reference and kept_memory(reference), results['checkout'][3][-300:]))
    check_report(env, err, results['checkout'][3])


def check_report(env, after_pmg, after_script):
    """The summary that ends `pmg profile`, `pmg report` for the same profile, and the HTML page."""
    title = 'Python Memory Guardian: job.py'
    hint = 'pmg report --open ' + os.path.join('out', 'installed.json')
    printed = after_pmg[after_pmg.index(title):].splitlines() if title in after_pmg else []
    check(printed and printed[-1].endswith(hint) and after_pmg.count(title) == 1 and title not in after_script,
          'pmg profile ends with one summary of the run on standard error; pmg_profile.py by its path prints none', after_pmg[-600:])
    status, out, err = run([env.pmg, 'report', Path('out') / 'installed.json'], env.work)
    check(status == 0 and err == '' and out.splitlines() == printed and any(' MB ' in line and 'job.py:' in line for line in printed),
          'pmg report prints that summary again from the profile, with memory by line', out[:600] + err)
    status, out, err = run([env.pmg, 'report', '--html', '--compare', Path('out') / 'checkout.json', Path('out') / 'installed.json'], env.work)
    page = env.work / 'out' / 'report.html'
    html = page.read_text(encoding='utf-8') if page.is_file() else ''
    data = re.findall(r'<script type="application/json" id="pmg-data" nonce="[0-9a-f]{36}">(.*?)</script>', html, re.S)
    embedded = json.loads(data[0]) if len(data) == 1 else {}
    check(status == 0 and out == '' and embedded.get('profile') == (env.work / 'out' / 'installed.json').read_text(encoding='utf-8')
          and (embedded.get('baseline') or {}).get('label') == 'checkout.json' and list(embedded.get('freshness', {}).values()) == [True]
          and '__PMG_' not in html,
          'pmg report --html writes one page beside the profile, with the profile, the baseline and the unchanged source marked', err[-400:])
    installed, source = (Path(folder) / 'memory_guardian' / 'report_page.html' for folder in (env.site, SOURCE))
    check(installed.is_file() and installed.read_bytes().replace(b'\r\n', b'\n') == source.read_bytes().replace(b'\r\n', b'\n'),
          'the installed report page is the one of the checkout')


def check_service(env):
    """The startup hook from site-packages: `pmg service-path` on PYTHONPATH, one profile per call."""
    status, out, err = run([env.pmg, 'service-path'], env.work)
    hook = Path(out.strip() or 'missing')
    check(status == 0 and same_file(hook, Path(env.site) / 'pmg_service') and (hook / 'sitecustomize.py').is_file(),
          'pmg service-path prints the installed folder of the startup hook', (out, err))
    env.write('handlers.py', 'def handle(count):\n    return sum(i * i for i in range(count))\n')
    service = env.write('service.py', 'import handlers\nfor _ in range(2):\n    handlers.handle(200000)\n')
    profiles = env.work / 'service-profiles'
    status, out, err = run([env.python, service], env.work, extra={
        'PYTHONPATH': str(hook), 'PMG_PROFILE': '1', 'PMG_PROFILE_OUT': str(profiles),
        'PMG_PROFILE_ENTRY': 'handlers:handle', 'PMG_PROFILE_SERVICE': 'wheel'})
    written = sorted((profiles / 'wheel').glob('*.json')) if profiles.is_dir() else []
    calls = [json.loads(path.read_text(encoding='utf-8'))['run']['service']['call'] for path in written]
    check(status == 0 and calls == [1, 2], 'with that folder on PYTHONPATH, service mode writes one profile per call of the entry',
          (calls, err[-800:]))


def check_language_server(env, wheel):
    """Network: the lsp extra from the package index, then a real LSP session with the installed server."""
    status, out, err = env.pip('install', f'{wheel}[lsp]')
    if not check(status == 0, 'pip installs the lsp extra', err[-800:]):
        return
    sys.path.insert(0, str(ROOT / 'tests' / 'static'))
    from parity_test import run as session
    saved = os.environ.copy()
    os.environ.clear()
    os.environ.update(ENVIRONMENT)          # the session starts the server with this process's environment
    try:
        diagnostics = session([str(env.pmg), 'lsp'], {}, 'rows = cursor.fetchall()\n')
    finally:
        os.environ.clear()
        os.environ.update(saved)
    check([row[4] for row in diagnostics] == ['heap-inflation'], 'pmg lsp serves diagnostics over LSP with the installed pygls', diagnostics)
    listed = {row['name'].lower(): row['version'] for row in json.loads(env.pip('list', '--format', 'json')[1])}
    print('     the lsp extra resolved to: ' + ', '.join(
        f'{name} {listed[name]}' for name in sorted(listed) if name in ('attrs', 'cattrs', 'lsprotocol', 'pygls')))


def main(argv):
    options = {argument for argument in argv if argument.startswith('--')}
    paths = [argument for argument in argv if not argument.startswith('--')]
    if options - {'--with-lsp', '--keep'} or len(paths) > 1:
        sys.exit('Usage: python tests/packaging/wheel_test.py [--with-lsp] [--keep] [path/to/wheel]')
    wheel = Path(paths[0] if paths else ROOT / 'dist' / 'python' / f'{DISTRIBUTION}-{VERSION}-py3-none-any.whl').resolve()
    if not wheel.is_file():
        return Installed.stop(f'{wheel}: no such wheel; build it with `npm run build:python`')
    for stream in (sys.stdout, sys.stderr):     # a detail can hold a character that the console cannot encode
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')
    print(f'{wheel.name} on Python {sys.version.split()[0]} ({sys.platform})')
    check_contents(wheel)
    folder = Path(tempfile.mkdtemp(prefix='pmg-wheel-')).resolve()
    try:
        env = Installed(wheel, folder)
        if not check_install(env):
            print('     not run: the installed commands, because the wheel did not install')
        else:
            check_static(env)
            check_profiler(env)
            check_service(env)
            if '--with-lsp' in options:
                check_language_server(env, wheel)
            else:
                print('     not run: the language server with the lsp extra (--with-lsp, needs the package index)')
    finally:
        if '--keep' in options:
            print(f'     kept: {folder}')
        else:
            shutil.rmtree(folder, ignore_errors=True)
    print(f'{len(failures)} failed: ' + '; '.join(failures) if failures else 'PASS the wheel, installed in a new environment')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
