const assert = require('assert');
const Module = require('module'), original = Module._load;
const commands = {}, probes = [], active = new Set();
const watchers = [], subscriptions = [];
let nextId = 0, onConfig, settingsChanged = 0, starts = 0;
const subscribe = () => { const s = { disposed: false, dispose() { this.disposed = true; } }; subscriptions.push(s); return s; };
// Mirrors ConfigurationChangeEvent: a section is affected when it is the changed key or one of its parents.
const changed = key => ({ affectsConfiguration: section => key === section || key.startsWith(section + '.') });
const vscode = {
  workspace: { getConfiguration: () => ({ get: (_key, fallback) => fallback }),
    onDidChangeConfiguration: handler => { onConfig = handler; return { dispose() {} }; },
    // Policy files (.memory-guardian.json): this window has no workspace folder, so only the watcher matters here.
    createFileSystemWatcher: glob => {
      const watcher = Object.assign(subscribe(), { glob, handlers: [] });
      for (const event of ['onDidCreate', 'onDidChange', 'onDidDelete'])
        watcher[event] = handler => { watcher.handlers.push(handler); return subscribe(); };
      watchers.push(watcher);
      return watcher;
    },
    onDidChangeWorkspaceFolders: subscribe, onDidRenameFiles: subscribe, onDidDeleteFiles: subscribe },
  window: { createOutputChannel: () => ({ appendLine() {}, dispose() {} }), showErrorMessage: assert.fail },
  commands: { registerCommand: (key, fn) => { commands[key] = fn; return { dispose() {} }; } },
};
class Client {
  constructor() { this.id = nextId++; }
  async start() { starts++; active.add(this.id); assert(active.size <= 1, 'only one language client may run'); }
  async stop() { active.delete(this.id); }
}
Module._load = function(name, ...args) {
  if (name === 'vscode') return vscode;
  if (name === 'vscode-languageclient/node') return { LanguageClient: Client, TransportKind: { stdio: 0 } };
  if (name === './profiling/controller') return { ProfileView: class { settingsChanged() { settingsChanged++; } } };
  if (name === 'child_process') return { execFile: (_command, _args, _options, callback) => probes.push(callback) };
  return original.call(this, name, ...args);
};
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  const extension = require('../../out/extension');
  const ctx = { subscriptions: [], asAbsolutePath: p => '/extension/' + p };
  const activation = extension.activate(ctx);
  await flush(); probes.shift()(null, '{}'); await activation;
  assert.strictEqual(active.size, 1);
  // Requests made before a queued restart has started share it. A request made while one runs queues one more.
  const request = commands['pythonMemoryGuardian.restart'];
  const a = request(), b = request();
  assert.strictEqual(a, b, 'a restart that has not started covers the second request');
  await flush(); assert.strictEqual(probes.length, 1, 'the restart runs: it waits for its probe');
  const c = request(), d = request(), e = request();
  assert.notStrictEqual(c, a, 'the running restart read its inputs already: a new request needs another one');
  assert(c === d && d === e, 'and exactly one more is queued, however many requests arrive');
  probes.shift()(null, '{}'); await flush(); assert.strictEqual(probes.length, 1, 'the queued restart runs after the running one');
  probes.shift()(null, '{}'); await Promise.all([a, c]); await flush();
  assert.strictEqual(probes.length, 0);
  assert.strictEqual(starts, 3, 'activation and five restart requests start the server three times');
  console.log('PASS restart requests are coalesced: one queued restart, never two servers');

  // A policy file event restarts the server through the same path, once for a burst of events.
  assert.deepStrictEqual(watchers.map(w => w.glob), ['**/.memory-guardian.json'], 'activation watches the policy files');
  for (const handler of watchers[0].handlers) handler({ path: '/ws/.memory-guardian.json' });
  onConfig(changed('pythonMemoryGuardian.backend'));   // a setting change in the same moment
  await flush(); assert.strictEqual(probes.length, 1, 'the setting change restarts at once');
  await new Promise(resolve => setTimeout(resolve, 400));
  probes.shift()(null, '{}'); await flush();
  assert.strictEqual(probes.length, 1, 'the policy file events give one more restart, after the running one');
  probes.shift()(null, '{}'); await flush(); await flush();
  assert.strictEqual(probes.length, 0);
  assert.strictEqual(starts, 5);
  console.log('PASS a policy file change restarts the server once, serialized with other restarts');

  for (const key of ['pythonMemoryGuardian.profile.hotShare', 'pythonMemoryGuardian.trace.server']) {
    onConfig(changed(key)); await flush();
    assert.strictEqual(probes.length, 0, `${key} must not restart the server`);
  }
  assert.strictEqual(settingsChanged, 1, 'profile settings re-render the profile view');
  onConfig(changed('pythonMemoryGuardian.interpreter')); await flush();
  assert.strictEqual(probes.length, 1, 'an interpreter change re-probes and restarts');
  probes.shift()(null, '{}'); await flush();
  console.log('PASS client-only settings re-render without restarting the server');
  const restart = commands['pythonMemoryGuardian.restart']();
  await flush();
  const shutdown = extension.deactivate();
  probes.shift()(null, '{}');
  await Promise.all([restart, shutdown]);
  assert.strictEqual(active.size, 0, 'deactivation must stop a client whose probe was still pending');
  for (const subscription of ctx.subscriptions) subscription.dispose?.();
  assert(subscriptions.length >= 7 && subscriptions.every(s => s.disposed), 'the extension subscriptions hold the policy watcher');
  console.log('PASS serialized restarts and shutdown during an interpreter probe');
})().catch(e => { console.error(e); process.exitCode = 1; }).finally(() => { Module._load = original; });
