// Phase 2b in the client: the virtual environment of a file, the --root list for the profiler, and the
// advice on memory that the allocator keeps after Python freed it.
const assert = require('assert');
const { findVirtualEnvPython } = require('../../out/language/venv');
const { allocatorRetention, allocatorRetentionAdvice } = require('../../out/profile/metrics');

// ---- the nearest .venv or venv, from the file's folder up to the workspace folder
const disk = new Set(['/ws/integrations/jonas/.venv/bin/python', '/ws/.venv/bin/python', '/home/u/.venv/bin/python',
  '/ws/integrations/teamcard/venv/bin/python']);
const exists = p => disk.has(p);
assert.strictEqual(findVirtualEnvPython('/ws/integrations/jonas/debug', '/ws', 'linux', exists),
  '/ws/integrations/jonas/.venv/bin/python', 'the nearest environment wins: one per integration');
assert.strictEqual(findVirtualEnvPython('/ws/integrations/teamcard/src', '/ws', 'linux', exists),
  '/ws/integrations/teamcard/venv/bin/python', 'a folder named venv counts too');
assert.strictEqual(findVirtualEnvPython('/ws/integrations/other/src', '/ws', 'linux', exists),
  '/ws/.venv/bin/python', 'else the environment of the workspace folder');
assert.strictEqual(findVirtualEnvPython('/ws2/app', '/ws2', 'linux', exists), undefined,
  'the search stops at the workspace folder: /home/u/.venv is not reached');
assert.strictEqual(findVirtualEnvPython('/home/u/tmp', undefined, 'linux', exists), undefined,
  'a file outside every workspace folder looks only in its own folder');
assert.strictEqual(findVirtualEnvPython('/home/u', undefined, 'linux', exists), '/home/u/.venv/bin/python');
const windows = new Set(['C:\\ws\\proj\\.venv\\Scripts\\python.exe']);
assert.strictEqual(findVirtualEnvPython('C:\\ws\\proj\\src', 'C:\\ws', 'win32', p => windows.has(p)),
  'C:\\ws\\proj\\.venv\\Scripts\\python.exe', 'Windows layout');
console.log('PASS the profiler runs a file on the nearest virtual environment up to its workspace folder');

// ---- --root for every workspace folder (runner.rootArgs; the module needs vscode, so it is loaded with a stub)
const Module = require('module');
const load = Module._load;
Module._load = function (name, ...rest) { return name === 'vscode' ? {} : load.call(this, name, ...rest); };
const { rootArgs } = require('../../out/profiling/runner');
Module._load = load;
assert.deepStrictEqual(rootArgs(['/ws/app', '/ws2/framework'], p => p), ['--root', '/ws/app', '--root', '/ws2/framework']);
const map = p => { if (p.startsWith('/ws/')) return '/app' + p.slice(3); throw new Error('no mapping covers ' + p); };
assert.deepStrictEqual(rootArgs(['/ws/app', '/elsewhere/lib'], map), ['--root', '/app/app'],
  'container mode: a folder that no path mapping covers is left out');
assert.throws(() => rootArgs(['/elsewhere/app', '/ws/lib'], map), /no mapping/, 'the file\'s own folder must map');
console.log('PASS the profiler gets --root for each workspace folder, the file\'s own first');

// ---- allocator retention
const profile = (over = {}) => Object.assign({
  memory_mode: 'precise', memory_snapshot_at_exit: true, rss_kind: 'current', rss_start_mb: 25, rss_end_mb: 1040,
  peak_traced_mb: 413, tracemalloc_peak_mb: 325, snapshot_kept_mb: 57.2, memory_stacks: { exit: { total_bytes: 800000 } } }, over);
// Measured on macOS, Python 3.13: 1.5 million small dicts built and freed. 1040 - 25 - 0.8 - 2 * 325 - 57.2 = 307.
assert.deepStrictEqual(allocatorRetention(profile()), { keptMb: 307, freedMb: 412.2, heldAtExitMb: 0.8 });
assert.strictEqual(allocatorRetention(profile({ snapshot_kept_mb: undefined })), null,
  'an older profile does not record snapshot memory: the profiler\'s share is unknown');
assert.strictEqual(allocatorRetention(profile({ snapshot_kept_mb: 320 })), null, 'within the profiler\'s own memory');
assert.strictEqual(allocatorRetention(profile({ memory_mode: 'fast', memory_stacks: null })), null, 'fast mode traces nothing');
assert.strictEqual(allocatorRetention(profile({ trace_function: { name: 'f' } })), null, 'one function traced: no exit snapshot');
assert.strictEqual(allocatorRetention(profile({ rss_kind: 'peak' })), null, 'a peak-only RSS reading says nothing about the end');
assert.strictEqual(allocatorRetention(profile({ rss_end_mb: 700 })), null, 'within twice the bookkeeping: not shown');
assert.strictEqual(allocatorRetention(profile({ peak_traced_mb: 40 })), null, 'Python freed too little');
assert.strictEqual(allocatorRetention(profile({ memory_stacks: { exit: { total_bytes: 300e6 } } })), null,
  'Python still holds much of it: that is retention by objects, not by the allocator');
const advice = allocatorRetentionAdvice(allocatorRetention(profile()));
for (const phrase of ['307 MB', 'MALLOC_ARENA_MAX=2', 'jemalloc', '--max-requests', 'Lower the peak first'])
  assert(advice.includes(phrase), phrase);
console.log('PASS memory kept by the allocator is reported only in precise whole runs, beyond the profiler\'s bookkeeping');
