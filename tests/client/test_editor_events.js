// Keystroke cost: edits must only do work when they change a profiled file's freshness.
const assert = require('assert');
const { mock } = require('node:test');
const { assertSummary } = require('../../scripts/contracts');
const fs = require('fs'), os = require('os'), path = require('path');
const Module = require('module');
const originalLoad = Module._load;

const disposable = () => ({ dispose() {} });
const uris = new Map();
const uri = path => { const u = { scheme: 'file', fsPath: path, toString: () => `file://${path}` }; uris.set(u.toString(), u); return u; };
const handlers = {};
const sets = [];
let refreshes = 0, hashes = 0;

const original = 'def work():\n    return 1\n';
const doc = (path, text, languageId = 'python') => ({ uri: uri(path), languageId, version: 1, text,
  getText() { if (languageId === 'python') hashes++; return this.text; } });
const work = doc('/tmp/work.py', original);
const other = doc('/tmp/other.py', 'x = 1\n');

const vscode = {
  StatusBarAlignment: { Left: 1 },
  ThemeColor: class {},
  DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },
  Diagnostic: class { constructor(range, message, severity) { Object.assign(this, { range, message, severity }); } },
  Uri: { parse: key => uris.get(key), file: path => uris.get(`file://${path}`) ?? uri(path) },
  languages: { createDiagnosticCollection: () => ({ clear() {}, delete() {}, set() {}, dispose() {} }) },
  window: {
    activeTextEditor: undefined, visibleTextEditors: [],
    createStatusBarItem: () => ({ show() {}, hide() {}, dispose() {} }),
    createTextEditorDecorationType: disposable,
    onDidChangeVisibleTextEditors: disposable,
    showWarningMessage: assert.fail,
  },
  workspace: {
    textDocuments: [work, other],
    createFileSystemWatcher: () => ({ ...disposable(),
      onDidCreate: h => { handlers.created = h; return disposable(); },
      onDidChange: h => { handlers.changed = h; return disposable(); },
      onDidDelete: h => { handlers.deleted = h; return disposable(); } }),
    onDidChangeTextDocument: h => { handlers.change = h; return disposable(); },
    onDidCloseTextDocument: h => { handlers.close = h; return disposable(); },
    findFiles: async () => [],
    getConfiguration: () => ({ get: (_key, fallback) => fallback }),
    getWorkspaceFolder: () => undefined,
  },
  commands: { registerCommand(id, callback) {
    if (id === 'pythonMemoryGuardian.clearProfile') handlers.clear = callback;
    return disposable();
  } },
};
let reportCleared = 0;
class GuardianReport {
  constructor(_state, baselines) { handlers.baselineChanged = baselines.changed; }
  update(index) { if (!index) reportCleared++; }
  show() {}
  refresh() { refreshes++; }
  comparisonFor() { return null; }
  dispose() {}
}
Module._load = function(name, ...args) {
  if (name === 'vscode') return vscode;
  if (name === '../report/view') return { GuardianReport };
  return originalLoad.call(this, name, ...args);
};

const project = fs.mkdtempSync(path.join(os.tmpdir(), 'pmg-summary-'));
try {
  const { textHash } = require('../../out/profile/index');
  const { ProfileView } = require('../../out/profiling/controller');
  const published = new Map();
  const collection = { set: (u, d) => { sets.push([u.toString(), d]); published.set(u.toString(), d); }, get: u => published.get(u.toString()) };
  const view = new ProfileView({}, () => collection, () => 'python3');
  const edit = (d, text) => { if (text != null) { d.text = text; d.version++; } handlers.change({ document: d }); };
  const staticFinding = () => ({ range: { start: { line: 0 } }, message: 'static', severity: 1, code: 'x' });

  // The language server publishes findings for both files before any profile exists.
  view.adjust(work.uri, [staticFinding()]);
  view.adjust(other.uri, [staticFinding()]);
  edit(other, 'x = 2\n');
  assert.strictEqual(sets.length + refreshes + hashes, 0, 'no profile: keystrokes do no profile work');

  // Load a profile that covers work.py only (load() is private; the saved-report path uses it).
  const entry = { time_s: 1, share: 0.5, python_s: 1, native_s: 0, system_s: 0, cpu_unsplit_s: 0,
    samples: 10, rss_growth_mb: 0, rss_release_mb: 0 };
  const json = doc('/tmp/profile.json', JSON.stringify({ schema: 3, script: work.uri.fsPath, python: '3.13',
    gil_split: true, wall_s: 2, memory_mode: 'fast', peak_traced_mb: null, rss_peak_mb: 1,
    files: { [work.uri.fsPath]: { 1: entry } }, functions: {}, file_hashes: { [work.uri.fsPath]: textHash(original) } }), 'json');
  vscode.workspace.textDocuments.push(json);
  view['load'](json.uri, true);
  const loaded = new Map(sets.map(([k, d]) => [k, d]));
  assert(loaded.get(work.uri.toString())[0].message.startsWith('🔥'), 'fresh hot line gets runtime evidence');
  assert.strictEqual(hashes, 1, 'load hashes the profiled file once; the unprofiled file is not hashed');
  sets.length = 0; refreshes = 0;

  edit(other, 'x = 3\n');
  assert.strictEqual(sets.length + refreshes, 0, 'unprofiled file: no diagnostics or report work');
  assert.strictEqual(hashes, 1, 'unprofiled file: no hashing');

  edit(work, original + '# edited\n');
  assert.deepStrictEqual(sets.map(([k]) => k), [work.uri.toString()], 'fresh -> stale re-adjusts only the edited file');
  assert.strictEqual(sets[0][1][0].message, 'static', 'stale file falls back to the raw finding');
  assert.strictEqual(refreshes, 1, 'the freshness change refreshes the report once');
  assert.strictEqual(hashes, 2, 'one hash for the new version');

  for (let i = 0; i < 5; i++) edit(work, original + `# edited ${i}\n`);
  assert.strictEqual(sets.length, 1, 'typing in an already-stale file republishes nothing');
  assert.strictEqual(refreshes, 1, 'typing in an already-stale file does not refresh the report');
  assert.strictEqual(hashes, 7, 'exactly one hash per document version');

  edit(work, original);
  assert.strictEqual(refreshes, 2, 'undo back to the profiled text restores freshness');
  assert(sets.at(-1)[1][0].message.startsWith('🔥'), 'fresh again: evidence returns');

  // Servers publish [] on close: stored findings for that file are dropped.
  view.adjust(other.uri, []);
  sets.length = 0;
  view.settingsChanged();
  assert.deepStrictEqual(sets.map(([k]) => k), [work.uri.toString()], 'full refresh covers only files with findings');
  vscode.workspace.textDocuments.splice(vscode.workspace.textDocuments.indexOf(work), 1);
  handlers.close(work);
  sets.length = 0;
  view.settingsChanged();
  assert.strictEqual(sets.length, 0, 'closing a document forgets its stored findings and cached hash');
  console.log('PASS keystrokes only re-adjust, refresh and hash when a profiled file changes freshness');

  // A profiling run's .pmg/profile.json gets .pmg/summary.json beside it, written shortly after loading.
  mock.timers.enable({ apis: ['setTimeout'] });
  const runJson = path.join(project, '.pmg', 'profile.json'), summaryJson = path.join(project, '.pmg', 'summary.json');
  fs.mkdirSync(path.dirname(runJson));
  fs.writeFileSync(runJson, json.text);
  vscode.workspace.textDocuments.push(work);                         // work.py stays open: analyzed, fresh
  view.adjust(work.uri, [staticFinding()]);
  handlers.created(uri(runJson));
  assert(!fs.existsSync(summaryJson), 'written after a short delay, so findings published right after loading are included');
  mock.timers.tick(499);
  assert(!fs.existsSync(summaryJson), 'the summary is still pending at 499 ms');
  mock.timers.tick(1);
  const summary = JSON.parse(fs.readFileSync(summaryJson, 'utf8'));
  assertSummary(summary);
  assert.strictEqual(summary.format, 'pmg-summary/1');
  assert.strictEqual(summary.profile.path, '.pmg/profile.json', 'paths relative to the project folder');
  assert.deepStrictEqual(summary.source.files.map(f => f.freshness), ['fresh']);
  assert.strictEqual(summary.static_diagnostics.findings[0].code, 'x', 'open file: its static finding is included');
  assert.strictEqual(summary.static_diagnostics.findings[0].measured, 'hot');
  const before = reportCleared;
  handlers.deleted(uri(path.join(os.tmpdir(), 'other-project', '.pmg', 'profile.json')));
  assert.strictEqual(reportCleared, before, "another folder's profile.json being deleted leaves the report");
  assert(fs.existsSync(summaryJson), 'and keeps this run\'s summary');
  handlers.deleted(uri(runJson));
  assert(!fs.existsSync(summaryJson), 'deleting the profile removes its summary');
  assert.strictEqual(reportCleared, before + 1, 'and clears the report that showed it');
  console.log('PASS a profiling run writes .pmg/summary.json with static findings for open files; deleting the profile removes it');

  // A saved report can replace the displayed profile while a previous run still owns the scheduled write.
  const closed = path.join(project, 'closed.py'), missing = path.join(project, 'missing.py');
  fs.writeFileSync(closed, '\uFEFF' + original.replace(/\n/g, '\r\n'));
  const run = JSON.parse(json.text);
  run.files[closed] = {};
  run.files[missing] = {};
  run.file_hashes[closed] = textHash(original);
  fs.writeFileSync(runJson, JSON.stringify(run));
  handlers.created(uri(runJson));
  mock.timers.tick(300);
  json.text = JSON.stringify({ ...run, wall_s: 99, file_hashes: {} });
  view.load(json.uri, true);
  const finding = { ...staticFinding(), code: { value: 42 }, severity: 2 };
  collection.set(work.uri, view.adjust(work.uri, [finding]));
  mock.timers.tick(499);
  assert(!fs.existsSync(summaryJson), 'a diagnostic for a profiled file restarts the delay');
  view.adjust(other.uri, [staticFinding()]);
  mock.timers.tick(1);
  const pending = JSON.parse(fs.readFileSync(summaryJson, 'utf8'));
  assertSummary(pending);
  assert.strictEqual(pending.totals.run_duration_s.value, 2, 'the saved report did not replace the run');
  assert.deepStrictEqual(Object.fromEntries(pending.source.files.map(f => [path.basename(f.file), f.freshness])),
    { 'work.py': 'fresh', 'closed.py': 'fresh', 'missing.py': 'unverified' },
    'the original index checks the open document and decoded disk source');
  const [result] = pending.static_diagnostics.findings;
  assert.deepStrictEqual([result.line, result.code, result.severity, result.measured], [1, '42', 'information', 'hot']);
  assert(pending.static_diagnostics.limits.some(s => s.includes('closed.py') && s.includes('missing.py')));
  const saved = reportCleared;
  handlers.deleted(uri(runJson));
  assert(!fs.existsSync(summaryJson));
  assert.strictEqual(reportCleared, saved, 'deleting the run leaves the saved report open');

  handlers.created(uri(runJson));
  mock.timers.tick(300);
  edit(work, original + '# changed after load\n');
  mock.timers.tick(300);
  assert(!fs.existsSync(summaryJson), 'a freshness transition restarts the delay');
  handlers.baselineChanged();
  mock.timers.tick(499);
  assert(!fs.existsSync(summaryJson), 'a baseline change restarts the delay');
  handlers.clear();
  mock.timers.tick(499);
  assert(!fs.existsSync(summaryJson), 'clearing re-adjusts stored findings and restarts the delay');
  mock.timers.tick(1);
  const cleared = JSON.parse(fs.readFileSync(summaryJson, 'utf8'));
  assert.strictEqual(cleared.source.files.find(f => f.file.endsWith('work.py')).freshness, 'stale',
    'clearing the display preserves the pending write and the writer reads the latest text');
  handlers.deleted(uri(runJson));
  assert(!fs.existsSync(summaryJson));

  handlers.changed(uri(runJson));
  handlers.deleted(uri(runJson));
  mock.timers.tick(500);
  assert(!fs.existsSync(summaryJson), 'deletion cancels the pending write');
  handlers.created(uri(runJson));
  view.dispose();
  mock.timers.tick(500);
  assert(!fs.existsSync(summaryJson), 'disposal cancels the pending write');
  console.log('PASS a pending summary follows its run across report selection, edits, deletion and disposal');
} finally {
  mock.timers.reset();
  Module._load = originalLoad;
  fs.rmSync(project, { recursive: true, force: true });
}
