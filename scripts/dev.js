#!/usr/bin/env node
/**
 * Development mode in one command: `./dev.sh` (Linux, macOS, Git Bash, WSL), `dev.cmd` (Windows) or
 * `npm run dev`. The two files in the repository root only start this script.
 *
 * 1. Checks the tools (Node, Python, VS Code CLI; Rust and uv when a step needs them).
 * 2. Sets up what is missing or out of date: npm packages, the vendored Python packages.
 * 3. Builds every part: the Rust server (copied to bin/), the TypeScript client and its bundle.
 * 4. Opens a VS Code development window that runs this checkout as the extension.
 * 5. Stays in the terminal and rebuilds when a TypeScript or Rust source file changes. Ctrl+C stops it.
 *
 * With `--check` (`npm run dev:check`) it does steps 1 to 3, then runs the linters and every test suite, and stops.
 * A step that is up to date is skipped, so a second start takes a few seconds.
 */
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const win = process.platform === 'win32';
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
const codeCli = process.env.PMG_CODE_CLI || 'code';
const exe = win ? 'guardian-server.exe' : 'guardian-server';
const built = path.join(root, 'src', 'rust', 'target', 'release', exe);
const installed = path.join(root, 'bin', exe);
const DEFAULT_FOLDER = path.join('tests', 'fixtures', 'static');
const FLAGS = ['--check', '--no-window', '--no-watch', '--fresh', '--dry-run', '--help'];
const USAGE = `Usage: ./dev.sh [options] [FOLDER]        Linux, macOS, Git Bash, WSL
       dev.cmd [options] [FOLDER]         Windows Command Prompt or PowerShell
       npm run dev -- [options] [FOLDER]  anywhere

Sets up, builds, opens a VS Code development window on FOLDER and rebuilds on change.

  FOLDER        the folder to open in the development window (default: ${DEFAULT_FOLDER})
  --check       after the build, run the linters and all tests, then stop
  --no-window   do not open VS Code
  --no-watch    stop after the build (and after the window is open)
  --fresh       run every set-up step again, also the ones that are up to date
  --dry-run     print the commands and run nothing

Environment: PMG_PYTHON (the Python to use), PMG_CODE_CLI (the VS Code command, default: code).`;

const args = process.argv.slice(2);
const flags = new Set(args.filter(arg => arg.startsWith('--')));
const folders = args.filter(arg => !arg.startsWith('--'));
if (flags.has('--help')) {
  console.log(USAGE);
  process.exit(0);
}
if ([...flags].some(flag => !FLAGS.includes(flag)) || folders.length > 1) {
  console.error(USAGE);
  process.exit(2);
}
const dryRun = flags.has('--dry-run');
const fresh = flags.has('--fresh');
const check = flags.has('--check');
// A folder that is named is relative to where the command was typed (npm records that in INIT_CWD).
const folder = folders[0] ? path.resolve(process.env.INIT_CWD || process.cwd(), folders[0]) : path.join(root, DEFAULT_FOLDER);

// ---------------------------------------------------------------- running commands
const step = text => console.log(`\n== ${text}`);
const note = text => console.log(`   ${text}`);
function stop(text) {
  console.error(`\nStopped: ${text}`);
  process.exit(1);
}

/** npm, code and uv are .cmd files on Windows, which only a shell can start; it needs quoted arguments. */
function command(name, list) {
  const viaShell = win && ['npm', 'uv', codeCli].includes(name);
  const quote = text => (/[\s&()^]/.test(text) ? `"${text}"` : text);
  return { name: viaShell ? quote(name) : name, args: viaShell ? list.map(quote) : list, options: { cwd: root, shell: viaShell } };
}

/** Run to the end with its output shown. Returns true on success; `must` stops the script on failure. */
function run(name, list, { must = true, env } = {}) {
  console.log(`   > ${[name, ...list].join(' ')}`);
  if (dryRun) return true;
  const { name: program, args: quoted, options } = command(name, list);
  const result = spawnSync(program, quoted, { ...options, stdio: 'inherit', env: env ? { ...process.env, ...env } : process.env });
  const ok = !result.error && result.status === 0;
  if (!ok && must) stop(result.error ? `could not run ${name}: ${result.error.message}` : `${name} ${list[0]} failed (exit status ${result.status}).`);
  return ok;
}

/** The first line a tool prints, or undefined when it cannot be started. Runs also in a dry run: it changes nothing. */
function firstLine(name, list) {
  const { name: program, args: quoted, options } = command(name, list);
  const result = spawnSync(program, quoted, { ...options, encoding: 'utf8' });
  if (result.error || result.status !== 0) return undefined;
  return `${result.stdout}${result.stderr}`.trim().split(/\r?\n/)[0];
}

// ---------------------------------------------------------------- 1. tools
function findPython() {
  const candidates = process.env.PMG_PYTHON ? [[process.env.PMG_PYTHON]] : [['python3'], ['python'], ['py', '-3']];
  for (const [name, ...pre] of candidates) {
    const version = firstLine(name, [...pre, '-c', 'import sys; v = sys.version_info; print("%d.%d.%d" % v[:3]); sys.exit(v < (3, 9))']);
    if (version) return { name, pre, version };
  }
  return undefined;
}

step(`Python Memory Guardian ${manifest.version}: ${check ? 'build and check' : 'development mode'}`);
const nodeMajor = Number(process.versions.node.split('.')[0]);
note(`Node ${process.versions.node}${nodeMajor < 22 ? '  (the packager needs 22 or later; building and testing work)' : ''}`);
const python = findPython();
if (!python) stop('no Python 3.9 or later was found. Install it, or set PMG_PYTHON to its path.');
note(`Python ${python.version} (${[python.name, ...python.pre].join(' ')})`);
const cargo = firstLine('cargo', ['--version']);
note(cargo ? `Rust: ${cargo}` : 'Rust: cargo was not found. The Rust server is not built; the Python server works without it.');
const openWindow = !check && !flags.has('--no-window');
const codeVersion = openWindow ? firstLine(codeCli, ['--version']) : undefined;
if (openWindow) {
  if (!codeVersion) {
    stop(`the VS Code command "${codeCli}" was not found. In VS Code run "Shell Command: Install 'code' command in PATH", `
      + 'or set PMG_CODE_CLI to the command, or add --no-window.');
  }
  note(`VS Code ${codeVersion} (${codeCli})`);
  if (!fs.existsSync(folder)) stop(`the folder to open does not exist: ${folder}`);
}

// ---------------------------------------------------------------- 2. set up
/** True when node_modules holds every package of package-lock.json at its locked version. */
function packagesInstalled() {
  try {
    const locked = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8')).packages;
    const present = JSON.parse(fs.readFileSync(path.join(root, 'node_modules', '.package-lock.json'), 'utf8')).packages;
    // The entry "" is this project; its version changes with every release and needs no install.
    // An optional package is one for another platform.
    return Object.entries(locked).every(([name, entry]) =>
      name === '' || entry.optional || (present[name] && present[name].version === entry.version));
  } catch {
    return false;
  }
}

/** True when src/python/libs holds every package of requirements.txt at its pinned version. */
function pythonPackagesVendored() {
  try {
    const libs = fs.readdirSync(path.join(root, 'src', 'python', 'libs')).map(name => name.toLowerCase());
    const pins = fs.readFileSync(path.join(root, 'requirements.txt'), 'utf8').split(/\r?\n/)
      .map(line => line.trim()).filter(line => line && !line.startsWith('#'));
    return pins.every(pin => {
      const [name, version] = pin.split('==');
      return version && libs.includes(`${name.toLowerCase().replace(/[-.]+/g, '_')}-${version}.dist-info`);
    });
  } catch {
    return false;
  }
}

step('npm packages');
if (!fresh && packagesInstalled()) note('up to date (node_modules matches package-lock.json)');
else run('npm', ['ci']);

step('Python packages for the language server (src/python/libs)');
if (!fresh && pythonPackagesVendored()) {
  note('up to date (src/python/libs matches requirements.txt)');
} else {
  if (!firstLine('uv', ['--version'])) stop('uv is needed to vendor the Python packages and was not found. See https://docs.astral.sh/uv/ to install it.');
  run('npm', ['run', 'vendor:python']);
}

// ---------------------------------------------------------------- 3. build
/**
 * Put the built server at bin/, where the extension starts it. The file is replaced by a rename, never
 * written in place: a server that is running keeps the old file, and on macOS a binary rewritten in
 * place can be refused at its next start. Windows does not replace a running program, but lets it be
 * renamed, so the old file is moved aside there.
 */
function installServer() {
  if (dryRun) return console.log(`   > copy ${path.relative(root, built)} -> ${path.relative(root, installed)}`);
  fs.mkdirSync(path.dirname(installed), { recursive: true });
  for (const name of fs.readdirSync(path.dirname(installed))) {
    if (name.includes('.old-') || name.includes('.new-')) fs.rmSync(path.join(path.dirname(installed), name), { force: true });
  }
  if (fs.existsSync(installed) && fs.readFileSync(installed).equals(fs.readFileSync(built))) return note('bin/ already holds this build');
  const fresher = `${installed}.new-${process.pid}`;
  fs.copyFileSync(built, fresher);
  if (!win) fs.chmodSync(fresher, 0o755);
  try {
    fs.renameSync(fresher, installed);
  } catch {
    fs.renameSync(installed, `${installed}.old-${Date.now()}`);
    fs.renameSync(fresher, installed);
  }
  return note(`copied to ${path.relative(root, installed)}`);
}

function buildRust({ must = true } = {}) {
  if (!run('cargo', ['build', '--release', '--manifest-path', path.join('src', 'rust', 'Cargo.toml')], { must })) return false;
  installServer();
  return true;
}

step('Rust language server');
if (cargo) buildRust();
else if (fs.existsSync(installed)) note('skipped. bin/ holds an older build; it does not follow src/rust until you install Rust.');
else note('skipped. The setting pythonMemoryGuardian.backend = "rust" does not work in this checkout.');

step('TypeScript client (type check to out/, bundle to dist/extension.js)');
run(process.execPath, [path.join('node_modules', 'typescript', 'bin', 'tsc'), '-p', './']);
run('npm', ['run', '--silent', 'bundle']);

// ---------------------------------------------------------------- npm run dev:check
if (check) {
  const py = [python.name, ...python.pre];
  const suites = [
    ['format', 'npm', ['run', '--silent', 'format:check']],
    ['lint: client', 'npm', ['run', '--silent', 'lint:client']],
    ['parity of the two servers', py[0], [...py.slice(1), path.join('tests', 'static', 'parity_test.py')], cargo ? { PMG_REQUIRE_RUST: '1' } : undefined],
    ['runtime tests', 'npm', ['run', '--silent', 'test:runtime']],
    ['memory guard tests', 'npm', ['run', '--silent', 'test:guard']],
  ];
  if (cargo) suites.splice(2, 0, ['lint: Rust', 'npm', ['run', '--silent', 'lint:rust']]);
  const skipped = [];
  if (firstLine(py[0], [...py.slice(1), '-m', 'ruff', '--version'])) suites.splice(2, 0, ['lint: Python', 'npm', ['run', '--silent', 'lint:python']]);
  else skipped.push('lint: Python (Ruff is not installed for this Python; CI runs it)');
  if (!cargo) skipped.push('lint: Rust, and the comparison with the Rust server (cargo was not found)');
  const results = suites.map(([label, name, list, env]) => {
    step(`check: ${label}`);
    return [label, run(name, list, { must: false, env })];
  });
  step('Result');
  for (const [label, ok] of results) note(`${ok ? 'pass' : 'FAIL'}  ${label}`);
  for (const label of skipped) note(`skip  ${label}`);
  const failed = results.filter(([, ok]) => !ok).length;
  console.log(dryRun ? '\nDry run: nothing was run.' : failed ? `\n${failed} of ${results.length} checks failed.` : `\nAll ${results.length} checks passed.`);
  process.exit(failed ? 1 : 0);
}

// ---------------------------------------------------------------- 4. the development window
if (openWindow) {
  step('VS Code development window');
  run(codeCli, [`--extensionDevelopmentPath=${root}`, folder]);
}

const restart = (manifest.contributes.commands.find(entry => entry.command === 'pythonMemoryGuardian.restart') || {}).title
  || 'Python Memory Guardian: Restart Server';
const afterChange = `
After you change a file, in the development window (Command Palette):
  TypeScript (src/typescript)  run "Developer: Reload Window"
  Python     (src/python)      run "${restart}"
  Rust       (src/rust)        run "${restart}"; the setting pythonMemoryGuardian.backend selects this server
  messages.json                both servers: run "${restart}" (the Rust server is rebuilt first)`;

if (flags.has('--no-watch') || dryRun) {
  console.log(afterChange);
  console.log(dryRun ? '\nDry run: nothing was run.' : '\nBuilt. Nothing is watched: run this again after a TypeScript or Rust change.');
  process.exit(0);
}

// ---------------------------------------------------------------- 5. rebuild on change
step('Watching: TypeScript and Rust are rebuilt when a source file changes. Press Ctrl+C to stop.');
console.log(afterChange.replace('After you change a file', 'After a rebuild'));
console.log('');

const children = new Set();
let stopping = false;
let exitStatus = 0;
function shutDown(status) {
  if (stopping) return;
  stopping = true;
  exitStatus = status;
  for (const child of children) child.kill();
  if (!children.size) process.exit(status);
  setTimeout(() => process.exit(status), 3000);  // a child that ignores the signal must not keep the terminal busy
}
function keepRunning(label, name, list) {
  const { name: program, args: quoted, options } = command(name, list);
  // The children get a pipe as standard input and this process never writes to it. Both stop when
  // that pipe closes, so they cannot outlive this script, however the script ends.
  const child = spawn(program, quoted, { ...options, stdio: ['pipe', 'inherit', 'inherit'] });
  children.add(child);
  child.on('error', error => { console.error(`\n${label} could not start: ${error.message}`); children.delete(child); shutDown(1); });
  child.on('exit', status => {
    children.delete(child);
    if (!stopping) { console.error(`\n${label} stopped (exit status ${status}).`); shutDown(1); }
    else if (!children.size) process.exit(exitStatus);
  });
}
// Type errors are shown here; the bundle is what the development window loads. The compiler's watch mode
// does not look at its standard input, so a line in front of it ends the process when the pipe closes.
const tscWatch = "process.stdin.on('end', () => process.exit(0)).on('error', () => process.exit(0)).resume();"
  + "process.argv = [process.argv[0], 'tsc', '-watch', '-p', './', '--preserveWatchOutput'];"
  + "require('./node_modules/typescript/lib/tsc.js');";
keepRunning('The TypeScript check', process.execPath, ['-e', tscWatch]);
keepRunning('The bundler', 'npm', ['run', '--silent', 'bundle', '--', '--watch']);

if (cargo) {
  const sources = path.join(root, 'src', 'rust', 'src');
  const manifestFile = path.join(root, 'src', 'rust', 'Cargo.toml');
  // The Rust server holds the message texts from the time it was built.
  const messages = path.join(root, 'src', 'python', 'memory_guardian', 'messages.json');
  /** Time and size of every file that the Rust build reads. A watcher also reports events for a file
   *  that did not change (seen on macOS), so an event starts a build only when this differs. */
  const stamp = () => {
    const files = [manifestFile, messages, ...fs.readdirSync(sources).filter(name => name.endsWith('.rs')).map(name => path.join(sources, name))];
    return files.map(file => { const s = fs.statSync(file); return `${file}:${s.mtimeMs}:${s.size}`; }).join('|');
  };
  let last = stamp();
  let timer;
  let building = false;
  let again = false;
  const rebuild = () => {
    if (building) { again = true; return; }
    let now;
    try { now = stamp(); } catch { return; }  // a file is between two states of an editor's save
    if (now === last) return;
    last = now;
    building = true;
    console.log('\n== Rust source changed');
    // cargo runs to the end before the next change is looked at; the TypeScript watchers print meanwhile.
    const ok = buildRust({ must: false });
    console.log(ok ? `   Rust server rebuilt. Run "${restart}" in the development window.` : '   The Rust build failed; bin/ keeps the last good build.');
    building = false;
    if (again) { again = false; rebuild(); }
  };
  const changed = () => {
    clearTimeout(timer);
    timer = setTimeout(rebuild, 400);
  };
  try {
    for (const watched of [sources, manifestFile, messages]) fs.watch(watched, changed);
  } catch (error) {
    note(`Rust sources are not watched (${error.message}); run this again after a Rust change.`);
  }
}

process.on('SIGINT', () => shutDown(0));
process.on('SIGTERM', () => shutDown(0));
