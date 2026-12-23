// Profile Current File options: script argument splitting and the function around the cursor.
const assert = require('assert');
const path = require('path');
const { buildProfileLaunch } = require('../../out/profiling/launch');
const { splitArgs, enclosingFunction } = require('../../out/profiling/runOptions');

assert.deepStrictEqual(splitArgs('--records 20000  --mode both'), ['--records', '20000', '--mode', 'both']);
assert.deepStrictEqual(splitArgs(`--name "a b" 'c "d"' e\\ f "x\\"y"`), ['--name', 'a b', 'c "d"', 'e f', 'x"y'],
  'double and single quotes, escaped space, escaped quote');
assert.deepStrictEqual(splitArgs(''), []);
assert.deepStrictEqual(splitArgs('""'), [''], 'an explicit empty argument is kept');
assert(splitArgs('"open').error, 'unterminated quote is an error');
assert(splitArgs('end\\').error, 'trailing backslash is an error');

const src = ['import os', '', 'class A:', '    def run(self, x):', '        y = x', '', '        # note', '        return y', '',
  'def top():', '    if True:', '        z = 1', '    return z', '', 'after = 1'];
assert.strictEqual(enclosingFunction(src, 4), 'run');
assert.strictEqual(enclosingFunction(src, 6), 'run', 'a comment line inside the body');
assert.strictEqual(enclosingFunction(src, 3), 'run', 'the def line itself');
assert.strictEqual(enclosingFunction(src, 11), 'top', 'inside an if block');
assert.strictEqual(enclosingFunction(src, 2), undefined, 'a class line is not a function');
assert.strictEqual(enclosingFunction(src, 14), undefined, 'module level after the function');
assert.strictEqual(enclosingFunction(src, 0), undefined);
assert.strictEqual(enclosingFunction(['async def fetch(url):', '    return 1'], 1), 'fetch', 'async def');
console.log('PASS run options: argument splitting and the enclosing function');

// A nested script runs locally from its own folder. Docker runs from the owning workspace.
const root = path.resolve('my project'), other = path.resolve('other'), library = path.resolve('shared');
const file = path.join(root, 'jobs', 'my script.py');
const scriptArgs = Object.freeze(['--', '-m', '', 'two words', '--root', other, '$HOME']);
const run = Object.freeze({
  root, file, scriptArgs, workspaceFolders: Object.freeze([other, root, library]),
  mode: 'off', frames: 0, monitoring: 'unknown', allocationBackend: 'sampled', allocationDetail: 'full',
  memoryGuard: 'auto', memoryLimitMiB: 0, memoryReserveMiB: 512, diagnostics: false,
});
const flags = ['--memory', 'off', '--frames', '1', '--monitoring', 'off', '--allocation-backend', 'sampled',
  '--allocation-detail', 'full', '--memory-guard', 'auto', '--memory-limit-mb', '0', '--memory-reserve-mb', '512'];
const local = { profiler: path.resolve('ext', 'pmg_profile.py'), interpreter: path.join(root, '.venv', 'python') };
assert.deepStrictEqual(buildProfileLaunch(run, local), {
  command: local.interpreter, cwd: path.dirname(file),
  args: [local.profiler, ...flags, '--root', root, '--root', other, '--root', library,
    '--out', path.join(root, '.pmg', 'profile.json'), file, ...scriptArgs],
});
const container = { execPrefix: ['docker', 'exec', 'worker'], interpreter: 'python3', mappings: [
  { local: root.replace(/\\/g, '/'), container: '/app' },
  { local: library.replace(/\\/g, '/'), container: '/lib' },
] };
const profiler = path.join(root, '.pmg', 'pmg_profile.py');
assert.deepStrictEqual(buildProfileLaunch(run, { profiler, container }), {
  command: 'docker', cwd: root,
  args: ['exec', 'worker', 'python3', '/app/.pmg/pmg_profile.py', ...flags, '--root', '/app', '--root', '/lib',
    '--out', '/app/.pmg/profile.json', '/app/jobs/my script.py', ...scriptArgs],
});
assert.throws(() => buildProfileLaunch(run, { profiler, container: { ...container, execPrefix: [] } }), /execPrefix/);
console.log('PASS local and container command, working directory, workspace roots and literal script arguments');
