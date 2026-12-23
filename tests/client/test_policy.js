// Project policy on the client: which files are sent to the server, when the server restarts,
// and that a profile does not change a severity the policy set.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const Module = require('module');
const originalLoad = Module._load;

const FILE = '.memory-guardian.json';
const uri = p => ({ scheme: 'file', path: p, fsPath: p, toString: () => 'file://' + p.replace(/ /g, '%20'),
  with: change => uri(change.path) });
const log = [];
const output = { appendLine: line => log.push(line) };
const MB = 1024 * 1024;

// A repository at /mono, opened at its subfolder /mono/ws, and a second workspace folder.
// Each disk entry: path -> text or bytes, a byte size to report (never read), an Error raised by the
// read, Error('no stat') raised by the size check, or { size, bytes } for a file that grew after it.
const disk = new Map();
const searches = [];
const reads = [];
const watchers = [];
const subscriptions = [];
const handlers = { folders: [], renamed: [], deleted: [] };
let cancelled = 0;
let search = async () => [...disk.keys()].filter(p => p.startsWith('/mono/ws/') || p.startsWith('/other repo/')).map(uri);
const subscribe = (list, handler) => {
  const subscription = { disposed: false, dispose() { this.disposed = true; } };
  subscriptions.push(subscription);
  list.push(handler);
  return subscription;
};
const workspaceFolders = [{ uri: uri('/mono/ws') }, { uri: uri('/other repo') }];
const vscode = {
  DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },
  Range: class { constructor(line, character, endLine, endCharacter) {
    this.start = { line, character }; this.end = { line: endLine, character: endCharacter }; } },
  Diagnostic: class { constructor(range, message, severity) { Object.assign(this, { range, message, severity }); } },
  CancellationTokenSource: class {
    constructor() { this.token = { cancelled: new Promise(resolve => { this.fire = resolve; }) }; }
    cancel() { cancelled++; this.fire(); }
    dispose() {}
  },
  RelativePattern: class { constructor(base, pattern) { Object.assign(this, { baseUri: base, pattern }); } },
  Uri: { joinPath: (base, ...parts) => uri(path.posix.join(base.path, ...parts)), parse: text => uri(text.replace('file://', '')) },
  window: { showErrorMessage: assert.fail },
  workspace: {
    workspaceFolders,
    textDocuments: [],
    getWorkspaceFolder: u => (vscode.workspace.workspaceFolders ?? []).find(f => u.path.startsWith(f.uri.path + '/')),
    asRelativePath: u => u.fsPath.replace(/^\/mono\/ws\//, 'ws/').replace(/^\/other repo\//, 'other repo/'),
    findFiles: (...args) => { searches.push(args); return search(...args); },
    fs: {
      stat: async u => {
        const entry = disk.get(u.fsPath);
        if (entry === undefined) throw Object.assign(new Error('ENOENT ' + u.fsPath), { code: 'FileNotFound' });
        if (entry instanceof Error && entry.message === 'no stat') throw entry;
        return { size: typeof entry === 'number' ? entry : entry.size ?? Buffer.byteLength(String(entry)) };
      },
      readFile: async u => {
        reads.push(u.fsPath);
        const entry = disk.get(u.fsPath);
        if (entry instanceof Error) throw entry;
        return Buffer.isBuffer(entry) ? entry : entry.bytes ?? Buffer.from(String(entry));
      },
    },
    createFileSystemWatcher: glob => {
      const watcher = { glob, handlers: [], disposed: false, dispose() { this.disposed = true; } };
      for (const event of ['onDidCreate', 'onDidChange', 'onDidDelete'])
        watcher[event] = handler => subscribe(watcher.handlers, handler);
      watchers.push(watcher);
      return watcher;
    },
    onDidChangeWorkspaceFolders: handler => subscribe(handlers.folders, handler),
    onDidRenameFiles: handler => subscribe(handlers.renamed, handler),
    onDidDeleteFiles: handler => subscribe(handlers.deleted, handler),
    getConfiguration: () => ({ get: (_key, fallback) => fallback }),
  },
};
const probes = [];
const started = [];
class Client {
  constructor(_id, _name, _server, options) { this.options = options; }
  async start() { started.push(this.options); }
  async stop() {}
}
Module._load = function(name, ...args) {
  if (name === 'vscode') return vscode;
  if (name === 'vscode-languageclient/node') return { LanguageClient: Client, TransportKind: { stdio: 0 } };
  if (name === 'child_process') return { execFile: (_command, _args, _options, callback) => probes.push(callback) };
  return originalLoad.call(this, name, ...args);
};
const flush = () => new Promise(resolve => setImmediate(resolve));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const sent = policies => policies.map(p => [p.uri, p.path]);

(async () => {
  const { readPolicies, watchPolicies, folderUri } = require('../../out/language/policy');

  // ---- which files are sent
  disk.set('/mono/' + FILE, '{"version": 1}');                                 // above the workspace folder
  disk.set('/mono/ws/' + FILE, Buffer.concat([Buffer.from([0xEF, 0xBB, 0xBF]), Buffer.from('{}')]));
  disk.set('/mono/ws/pkg/' + FILE, '{"rules": {"heap-inflation": "error"}}');
  disk.set('/other repo/' + FILE, '{}');
  disk.set('/mono/ws/big/' + FILE, MB + 1);                                    // over the limit by its reported size
  disk.set('/mono/ws/exact/' + FILE, Buffer.alloc(MB, 0x20));                  // exactly 1 MB is accepted
  disk.set('/mono/ws/grew/' + FILE, { size: 10, bytes: Buffer.alloc(MB + 1, 0x20) });  // grew after the size check
  disk.set('/mono/ws/locked/' + FILE, new Error('EACCES'));                    // cannot be read
  disk.set('/mono/ws/gone/' + FILE, new Error('no stat'));                     // deleted between search and read
  disk.set('/mono/ws/node_modules/dep/' + FILE, '{"rules": {"heap-inflation": "off"}}');
  const policies = await readPolicies(output);
  const everything = [
    ['file:///mono', '/mono/' + FILE],
    ['file:///mono/ws', 'ws/' + FILE],
    ['file:///mono/ws/exact', 'ws/exact/' + FILE],
    ['file:///mono/ws/pkg', 'ws/pkg/' + FILE],
    ['file:///other%20repo', 'other repo/' + FILE],
  ];
  assert.deepStrictEqual(sent(policies), everything, 'each readable file is sent once with the URI of its folder, in a '
    + 'stable order: a workspace-relative path inside the workspace, the file-system path above it; node_modules is left out');
  assert.strictEqual(policies[1].text, '{}', 'a byte order mark is dropped: the servers parse strict JSON');
  assert.strictEqual(policies[3].text, '{"rules": {"heap-inflation": "error"}}', 'the text is sent as written');
  assert(!reads.includes('/mono/ws/big/' + FILE), 'a file over 1 MB is not read');
  assert.strictEqual(reads.filter(p => p === '/mono/ws/' + FILE).length, 1, 'a file found directly and by the search is read once');
  const skipped = log.filter(line => line.includes('not applied'));
  assert.deepStrictEqual(skipped.map(line => line.match(/ws\/(\w+)\//)[1]).sort(), ['big', 'gone', 'grew', 'locked'],
    'each skipped file gets one line in the output channel: ' + JSON.stringify(skipped));
  assert.strictEqual(log.length, 5, 'a parent folder without a policy file is not reported: ' + JSON.stringify(log));
  assert(log.at(-1).startsWith('Project policy files: ') && log.at(-1).includes('ws/pkg/' + FILE),
    'the applied files are listed in the output channel');
  assert.strictEqual(searches.length, 1, 'one search covers every workspace folder');
  assert.deepStrictEqual(searches[0].slice(0, 3), ['**/' + FILE, null, 200],
    'null: the files.exclude setting must not hide a policy file; the search is bounded');
  assert.strictEqual(cancelled, 0, 'a search that returns in time is not cancelled');
  assert.strictEqual(folderUri('file:///c%3A/repo/' + FILE), 'file:///c%3A/repo');
  console.log('PASS policy files in, below and above the workspace are sent once; oversized and unreadable files are skipped');

  // ---- the workspace root and its parent folders do not depend on the search
  const direct = [everything[0], everything[1], everything[4]];
  const found = search;
  log.length = 0;
  search = async () => { throw new Error('search service down'); };
  assert.deepStrictEqual(sent(await readPolicies(output)), direct, 'a failed search still applies the directly read files');
  assert.strictEqual(log.filter(line => line.includes('search service down')).length, 1, 'and says so once: ' + JSON.stringify(log));
  log.length = 0;
  search = async (_include, _exclude, _max, token) => { await token.cancelled; return []; };
  assert.deepStrictEqual(sent(await readPolicies(output, 20)), direct, 'a search that does not finish is stopped');
  assert.strictEqual(cancelled, 1);
  assert(log.some(line => line.includes('did not finish') && line.includes('parent folders') && line.includes('not searched')),
    'the message says which files are still applied: ' + JSON.stringify(log));
  log.length = 0;
  const many = Array.from({ length: 200 }, (_x, i) => `/mono/ws/n${i}/${FILE}`);
  for (const file of many) disk.set(file, '{}');
  search = async () => many.map(uri);
  assert.strictEqual((await readPolicies(output)).length, 203);
  assert(log.some(line => line.includes('stopped at 200 files')), 'a search cut at its limit is reported: ' + log[0]);
  for (const file of many) disk.delete(file);
  search = found;
  log.length = 0; searches.length = 0;
  vscode.workspace.workspaceFolders = undefined;
  assert.deepStrictEqual(await readPolicies(output), []);
  assert.strictEqual(searches.length + log.length, 0, 'no workspace folder: no search and nothing to report');
  vscode.workspace.workspaceFolders = workspaceFolders;
  console.log('PASS root and parent-folder policies apply when the search fails, times out or is cut; each case is reported');

  // ---- the language client sends the list next to the interpreter facts, and reads it again at each restart
  const client = require('../../out/language/client');
  const ctx = { asAbsolutePath: p => '/extension/' + p };
  client.prepareClient(output, (_uri, diagnostics) => diagnostics);
  const restart = async facts => {
    const done = client.restartClient(ctx);
    await flush();
    probes.shift()(null, facts);
    await done;
    return started.at(-1).initializationOptions;
  };
  let options = await restart('{"py_version": "3.13"}');
  assert.deepStrictEqual(options.profile, { py_version: '3.13' });
  assert.deepStrictEqual(sent(options.policies), everything);
  disk.set('/mono/ws/pkg/' + FILE, '{"rules": {"heap-inflation": "off"}}');
  disk.delete('/other repo/' + FILE);
  options = await restart('{}');
  assert.deepStrictEqual(sent(options.policies), everything.slice(0, 4), 'a deleted policy file is gone after a restart');
  assert.strictEqual(options.policies[3].text, '{"rules": {"heap-inflation": "off"}}', 'an edited one is read again');
  await client.stopClient();
  console.log('PASS initializationOptions carries profile and policies, read again at every restart');

  // ---- what restarts the server (the list last sent: /mono, /mono/ws, /mono/ws/exact, /mono/ws/pkg)
  let restarts = 0;
  const settle = async expected => { await sleep(400); const n = restarts; restarts = 0; assert.strictEqual(n, expected); };
  const watch = watchPolicies(() => restarts++, output);
  assert.deepStrictEqual(watchers.map(w => (typeof w.glob === 'string' ? w.glob : [w.glob.baseUri.path, w.glob.pattern])),
    ['**/' + FILE, ['/mono', FILE], ['/', FILE]],
    'one recursive watcher for the workspace, one non-recursive watcher per parent folder');
  assert(watchers.every(w => w.handlers.length === 3), 'create, change and delete are watched');
  for (const handler of watchers[0].handlers) handler(uri('/mono/ws/' + FILE));
  assert.strictEqual(restarts, 0, 'events close together are collected');
  await settle(1);
  watchers[1].handlers[1](uri('/mono/' + FILE));
  await settle(1);  // a policy file above the workspace changed
  const files = (...paths) => ({ files: paths.map(uri) });
  const moves = (...pairs) => ({ files: pairs.map(([from, to]) => ({ oldUri: uri(from), newUri: uri(to) })) });
  handlers.deleted[0](files('/mono/ws/src/a.py', '/mono/ws/pk', '/mono/ws/docs'));
  handlers.renamed[0](moves(['/mono/ws/src/a.py', '/mono/ws/src/b.py'], ['/mono/ws/pk', '/mono/ws/pkg2']));
  await settle(0);  // unrelated files, and a folder whose name only starts like one that holds a policy
  handlers.deleted[0](files('/mono/ws/pkg'));
  await settle(1);  // a folder that holds a sent policy file was deleted
  handlers.deleted[0](files('/mono/ws/exact/' + FILE));
  await settle(1);  // a sent policy file was deleted
  handlers.renamed[0](moves(['/mono/ws/pkg', '/mono/ws/package']));
  await settle(1);  // a folder that holds a sent policy file was renamed
  handlers.renamed[0](moves(['/mono/ws/draft.json', '/mono/ws/src/' + FILE]));
  await settle(1);  // a file was renamed to the policy file name
  const before = watchers.length;
  vscode.workspace.workspaceFolders = [{ uri: uri('/solo/app') }];
  handlers.folders[0]({ added: [], removed: [] });
  assert(watchers.slice(1, before).every(w => w.disposed) && !watchers[0].disposed, 'the watchers of the old parent folders are dropped');
  assert.deepStrictEqual(watchers.slice(before).map(w => w.glob.baseUri.path), ['/solo', '/'], 'the new parent folders are watched');
  await settle(1);  // the workspace folders changed
  vscode.workspace.workspaceFolders = workspaceFolders;
  watchers[0].handlers[1](uri('/mono/ws/' + FILE));
  watch.dispose();
  await settle(0);  // a disposed watcher does not restart the server
  assert(watchers.every(w => w.disposed), 'every watcher is disposed');
  assert.strictEqual(subscriptions.length, 3 * watchers.length + 3);
  assert(subscriptions.every(s => s.disposed), 'every event subscription is disposed');
  const createFileSystemWatcher = vscode.workspace.createFileSystemWatcher;
  vscode.workspace.createFileSystemWatcher = () => { throw new Error('no watcher here'); };
  log.length = 0;
  watchPolicies(() => restarts++, output).dispose();
  assert.strictEqual(log.length, 2, 'a host without file watching is reported, not fatal: ' + JSON.stringify(log));
  vscode.workspace.createFileSystemWatcher = createFileSystemWatcher;
  console.log('PASS policy files and the folders that hold them restart the server once; unrelated files and a disposed watcher do not');

  // ---- a file that changed before the editor's watcher ran gives no event: one later read finds it
  const late = '/mono/ws/late/' + FILE;
  const recheck = async (change, expected, why) => {
    await readPolicies(output);                 // the list that the server has
    const watching = watchPolicies(() => restarts++, output, 30);
    const undo = change(watching);
    await sleep(60);
    const n = (await sleep(400), restarts);
    restarts = 0;
    watching.dispose();
    undo?.();
    assert.strictEqual(n, expected, why);
  };
  await recheck(() => undefined, 0, 'nothing changed: no restart');
  await recheck(() => { disk.set(late, '{}'); }, 1, 'a policy file was created without an event');
  await recheck(() => { disk.set(late, '{"rules": {}}'); }, 1, 'a policy file was changed without an event');
  await recheck(() => { disk.delete(late); }, 1, 'a policy file was deleted without an event');
  await recheck(watching => { disk.set(late, '{}'); watching.dispose(); return () => disk.delete(late); }, 0,
    'a disposed watcher does not read again');
  const kept = search;
  search = async () => { throw new Error('search failed'); };
  await recheck(() => () => { search = kept; }, 0, 'a search that fails both times is not a change');
  console.log('PASS the policy files are read once more after the watchers start, and a difference restarts the server');

  // ---- a profile does not change a severity the policy set
  const { StaticDiagnostics } = require('../../out/profiling/diagnostics');
  const { Error: E, Warning: W, Information: I, Hint: H } = vscode.DiagnosticSeverity;
  const file = uri('/mono/ws/app.py');
  vscode.workspace.textDocuments = [{ uri: file }];
  const hot = { time_s: 1, share: 0.5, python_s: 1, native_s: 0, system_s: 0, samples: 10 };
  const index = { profile: { memory_mode: 'fast' }, line: (_path, line) => (line === 1 ? hot : undefined),
    insideSampledFunction: () => false };
  const published = [];
  const diagnostics = new StaticDiagnostics({ index: () => index, collection: () => ({ set: (_uri, d) => published.push(d) }),
    thresholds: () => ({ hotShare: 0.05, hotMb: 50 }), docState: () => 'fresh', published() {} });
  const finding = (line, severity, data) => ({ range: { start: { line } }, message: 'static', severity, code: 'x', data });
  const byPolicy = { schema_version: 3, level_source: 'policy' }, byDefault = { schema_version: 3, level_source: 'default' };
  const fromServer = [
    finding(0, W, byDefault), finding(0, W, byPolicy), finding(0, H, byPolicy), finding(0, W, undefined), finding(0, W, null),
    finding(1, W, byDefault), finding(1, W, byPolicy), finding(1, E, byPolicy), finding(1, I, null),
  ];
  const expected = [E, W, H, E, E, H, W, E, H];
  const check = (adjusted, when) => {
    assert.deepStrictEqual(adjusted.map(d => d.severity), expected,
      `${when}: default levels follow the profile (hot up, cold down); policy levels stay as the server sent them`);
    assert(adjusted.slice(0, 5).every(d => d.message.startsWith('🔥')), `${when}: hot evidence is added to every finding`);
    assert(adjusted.slice(5).every(d => d.message.startsWith('❄')), `${when}: cold evidence is added to every finding`);
  };
  check(diagnostics.adjust(file, fromServer), 'when the server publishes');
  diagnostics.refresh();       // a profile was loaded or a setting changed
  diagnostics.refresh(file);   // the file became fresh again
  assert.strictEqual(published.length, 2);
  published.forEach((adjusted, i) => check(adjusted, `refresh ${i + 1}`));
  console.log('PASS a policy-set severity is kept on hot and cold lines, also after a refresh; evidence text is still added');

  // ---- a finding reported once for several places is shown at the one the profile measured as hot
  const site = line => ({ line, character: 4, end_line: line, end_character: 9 });
  const once = (line, others) => finding(line, W, { ...byDefault, other_sites: others.map(site) });
  const [moved, stayed] = diagnostics.adjust(file, [once(1, [2, 0]), once(0, [1])]);
  assert.deepStrictEqual([moved.range.start.line, moved.severity], [0, E], 'the hot place, although it is not the first');
  assert.deepStrictEqual([stayed.range.start.line, stayed.severity], [0, E], 'the first place stays when it is the hot one');
  console.log('PASS a finding with several places follows the profile to the hot one');

  // ---- the schema the editor uses for .memory-guardian.json
  const root = path.join(__dirname, '..', '..');
  const manifest = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
  const [validation] = manifest.contributes.jsonValidation;
  assert.strictEqual(validation.fileMatch, FILE);
  const schema = JSON.parse(fs.readFileSync(path.join(root, validation.url), 'utf8'));
  const codes = Object.keys(JSON.parse(fs.readFileSync(path.join(root, 'src/python/memory_guardian/messages.json'), 'utf8')))
    .filter(key => !key.startsWith('_'));
  const selectors = [...new Set([...codes, ...codes.map(code => code.split('.')[0]), 'policy'])].sort();
  const { rules, suppression, names, disallowed_calls: disallowed, required_arguments: required } = schema.properties;
  assert.deepStrictEqual(Object.keys(schema.properties).sort(),
    ['$schema', 'disallowed_calls', 'exclude', 'names', 'required_arguments', 'rules', 'suppression', 'version']);
  assert.strictEqual(schema.additionalProperties, false, 'an unknown top-level key is flagged, as the servers report it');
  assert.strictEqual(schema.properties.version.const, 1);
  assert.deepStrictEqual(schema.definitions.level.enum, ['off', 'hint', 'info', 'warning', 'error']);
  // rules: the built-in codes and groups by name, declared rules by pattern, nothing else.
  assert.deepStrictEqual(Object.keys(rules.properties).sort(), selectors, 'every built-in rule code and group, and no other');
  assert.strictEqual(rules.additionalProperties, false, 'a misspelled rule name is flagged while typing');
  const [[declared, declaredLevel]] = Object.entries(rules.patternProperties);
  assert.strictEqual(declaredLevel.$ref, '#/definitions/level');
  const matches = (pattern, text) => new RegExp(pattern).test(text);
  for (const [text, ok] of [['policy.no-fetch-all', true], ['policy.a1', true], ['policy.', false], ['policy.-a', false],
    ['policy.Bad', false], ['policy', false], ['heap-inflatoin', false], ['xpolicy.a', false], ['policy.a.b', false]])
    assert.strictEqual(matches(declared, text), ok, `declared rule name ${text}`);
  // suppression
  assert.deepStrictEqual(Object.keys(suppression.properties).sort(), ['forbid', 'require_reason']);
  assert.strictEqual(suppression.additionalProperties, false);
  assert.strictEqual(suppression.properties.require_reason.type, 'boolean');
  const forbid = suppression.properties.forbid;
  assert.strictEqual(forbid.type, 'array');
  assert.strictEqual(forbid.uniqueItems, undefined, 'the servers accept a selector listed twice');
  assert.deepStrictEqual(forbid.items.anyOf, [{ enum: selectors }, { type: 'string', pattern: declared }],
    'a built-in code or group by name, or a declared rule by pattern');
  // names
  assert.deepStrictEqual(Object.keys(names.properties).sort(), ['blocking_calls', 'unbounded_queues']);
  assert.strictEqual(names.additionalProperties, false);
  const dotted = names.properties.blocking_calls.items.pattern;
  assert.strictEqual(names.properties.unbounded_queues.items.pattern, dotted);
  for (const [text, ok] of [['pkg.fn', true], ['open', true], ['_a.b1.C', true], ['bad name', false], ['trailing.', false],
    ['.leading', false], ['a..b', false], ['1a.b', false], ['', false]])
    assert.strictEqual(matches(dotted, text), ok, `dotted name ${JSON.stringify(text)}`);
  // declared rules
  assert.deepStrictEqual(disallowed.items.required, ['id', 'call']);
  assert.deepStrictEqual(required.items.required, ['id', 'call', 'arguments']);
  assert.deepStrictEqual(Object.keys(disallowed.items.properties).sort(), ['call', 'id', 'level', 'message']);
  assert.deepStrictEqual(Object.keys(required.items.properties).sort(), ['arguments', 'call', 'id', 'level', 'message']);
  for (const list of [disallowed, required]) {
    const item = list.items;
    assert.strictEqual(list.type, 'array');
    assert.strictEqual(item.additionalProperties, false);
    assert.strictEqual(item.properties.call.pattern, dotted);
    assert.strictEqual(item.properties.message.minLength, 1);
    assert.strictEqual(item.properties.level.$ref, '#/definitions/level');
    for (const [text, ok] of [['no-fetch-all', true], ['a', true], ['9-lives', true], ['Bad_ID', false], ['-a', false], ['', false]])
      assert.strictEqual(matches(item.properties.id.pattern, text), ok, `id ${JSON.stringify(text)}`);
    assert.strictEqual(matches(declared, 'policy.' + 'no-fetch-all'), true);
  }
  const argumentsList = required.items.properties.arguments;
  assert.strictEqual(argumentsList.minItems, 1);
  for (const [text, ok] of [['timeout', true], ['_x1', true], ['not-a-name', false], ['a.b', false], ['', false]])
    assert.strictEqual(matches(argumentsList.items.pattern, text), ok, `argument name ${JSON.stringify(text)}`);
  // The fixture policy of the servers uses only names the schema accepts.
  const fixture = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/static/policy_cases.policy.json'), 'utf8'));
  const accepted = name => selectors.includes(name) || matches(declared, name);
  assert.deepStrictEqual([...Object.keys(fixture.rules), ...fixture.suppression.forbid].filter(name => !accepted(name)), []);
  const undescribed = [];
  (function walk(node, where) {
    if (!node || typeof node !== 'object') return;
    if (typeof node.description === 'string' && node.description.includes('`'))
      assert.strictEqual(node.markdownDescription, node.description, `${where}: the editor renders the markdown form`);
    for (const [key, child] of [...Object.entries(node.properties ?? {}), ...Object.entries(node.patternProperties ?? {})]) {
      if (!child.description) undescribed.push(`${where}.${key}`);
      walk(child, `${where}.${key}`);
    }
    walk(node.items, where + '[]');
  })(schema, '');
  assert.deepStrictEqual(undescribed, [], 'every property has a description for hover and completion');
  console.log('PASS the policy schema lists the current rule codes, rejects unknown names and describes every property');
})().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { Module._load = originalLoad; });
