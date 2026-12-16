// Exercise the real report adapter with a stand-in webview and real temporary baseline files.
const assert = require('node:assert/strict');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const Module = require('node:module');
const { ProfileIndex } = require('../../out/profile/index');
const { parseProfile } = require('../../out/profile/parse');
const { source, profiles: { precise, fastCompleted } } = require('../fixtures/contracts/profiles.json');

const messages = [], warnings = [], opened = [];
const uri = file => ({ fsPath: file, toString: () => file });
let receive, picked, disposed, text = source.replace(/^\uFEFF/, '');
const document = { uri: uri(precise.script), getText: () => text, lineCount: 2 };
const panel = {
  webview: { onDidReceiveMessage: fn => { receive = fn; }, postMessage: m => messages.push(m) },
  onDidDispose: fn => { disposed = fn; }, dispose: () => disposed(),
};
const vscode = {
  Uri: { file: uri }, ViewColumn: { Beside: 2, One: 1 }, Range: class {},
  window: {
    createWebviewPanel: () => panel, showOpenDialog: async () => picked,
    showWarningMessage: message => warnings.push(message), showTextDocument: async doc => opened.push(doc.uri.fsPath),
  },
  workspace: { textDocuments: [document], openTextDocument: async () => document },
};

const load = Module._load;
let GuardianReport;
try {
  Module._load = function(name, ...args) { return name === 'vscode' ? vscode : load.call(this, name, ...args); };
  ({ GuardianReport } = require('../../out/report/view'));
} finally {
  Module._load = load;
}

async function exercise(dir) {
  const file = path.join(dir, 'before.json');
  const write = (json, time) => { fs.writeFileSync(file, JSON.stringify(json)); fs.utimesSync(file, time, time); };
  const baseline = { name: 'before', saved_at: '2026-01-01' };
  write({ ...precise, baseline }, 1000);
  fs.writeFileSync(path.join(dir, 'ignored.txt'), '');
  let changes = 0, reads = 0;
  const report = new GuardianReport(undefined, {
    dir: () => dir, parse: json => { reads++; return parseProfile(json); },
    changed: () => { changes++; }, save: async () => {},
  });
  const index = new ProfileIndex(precise);
  const last = () => messages.at(-1);
  report.update(index);
  report.show();
  assert.equal(messages.length, 0);
  await receive({ type: 'ready' });
  assert.equal(last().type, 'report');
  assert.deepEqual(last().freshness, { [precise.script]: true });
  assert.deepEqual(last().baselines, [{ name: 'before', mtime: 1000000 }]);
  assert.equal(last().diagnoses[0].status, 'released');
  assert.equal(last().memoryStacks.peak, null);
  assert.equal(last().memoryStacks.snapshotAtExit, true);

  const filter = { type: 'filter', metric: 'mem_exit', thread: '2', frames: 'mine', inverted: true };
  await receive(filter);
  assert.equal(last().unit, 'bytes');
  assert.equal(last().thread, '2');
  await receive({ type: 'window', from: 0, to: 2 });
  assert.deepEqual(last().window, { from: 0, to: 2 });
  const count = messages.length;
  for (const invalid of [null, { ...filter, metric: 'mem_alloc' }, { ...filter, frames: 'bad' },
    { type: 'window', from: 2, to: 1 }, { type: 'phaseDepth', depth: 129 }, { type: 'focus', key: 'absent' }]) {
    await receive(invalid);
  }
  assert.equal(messages.length, count, 'invalid controls do not refresh the panel');

  await receive({ type: 'open', file: precise.script, line: 1 });
  await receive({ type: 'open', file: precise.script, line: 2 });
  vscode.workspace.openTextDocument = async () => ({ ...document, getText: () => text + '# changed while opening' });
  await receive({ type: 'open', file: precise.script, line: 1 });
  assert.equal(opened.length, 1, 'the source hash is checked again after opening the document');
  text += '# edit';
  await receive({ type: 'open', file: precise.script, line: 1 });
  assert.deepEqual(opened, [precise.script]);
  assert.equal(warnings.length, 2);

  await receive({ type: 'compare', name: 'before' });
  const first = last().comparison;
  assert.equal(first.baseline.meta.name, 'before');
  assert.equal(report.comparisonFor(index).result, first, 'the summary reuses the panel comparison');
  assert.equal(report.comparisonFor(new ProfileIndex(precise)), null);
  assert.equal(reads, 1);
  const next = new ProfileIndex(fastCompleted);
  report.update(next);
  assert.equal(last().metric, 'elapsed');
  assert.deepEqual([last().frames, last().inverted, last().thread, last().window], ['mine', true, '', null]);
  assert.notEqual(last().comparison, first);
  assert.equal(reads, 1, 'a new run reuses an unchanged baseline');
  write({}, 2000);
  report.refresh();
  assert.equal(last().comparison, null);
  assert.match(last().compareError, /before is not a readable profile/);
  fs.unlinkSync(file);
  report.refresh();
  assert.equal(last().compareError, 'Could not read before.');
  assert.deepEqual(last().baselines, [], 'a missing file leaves the picker available');
  write(precise, 3000);
  report.baselinesChanged('before');
  assert.equal(last().compareError, '');
  assert.equal(last().comparison.baseline.meta, null);
  await receive({ type: 'compareFile' });
  assert.equal(changes, 2, 'cancelling the picker leaves the selection alone');
  picked = [uri(file)];
  await receive({ type: 'compareFile' });
  assert.equal(report.comparisonFor(next).label, 'before.json');
  await receive({ type: 'compare', name: '' });
  assert.equal(changes, 4);
  assert.equal(report.comparisonFor(next), null);
  assert.equal(last().compareWith, null);
  report.update(undefined);
  assert.deepEqual(last(), { type: 'clear' });
  report.dispose();
  console.log('PASS report messages, navigation, baseline selection, cache invalidation and summary reuse');
}

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pmg-report-'));
exercise(dir).catch(error => { console.error(error); process.exitCode = 1; })
  .finally(() => fs.rmSync(dir, { recursive: true, force: true }));
