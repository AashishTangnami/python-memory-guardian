// The report page of the pip package (`pmg report --html`): src/python/memory_guardian/report_page.html
// is what scripts/build-report.js gives for the current sources, and its host (report/standalone.ts)
// answers the page as the extension host does.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const { standaloneHost } = require('../../out/report/standalone');
const { parseProfile } = require('../../out/profile/parse');
const { functionKey } = require('../../out/report/model/callTree');

const root = path.join(__dirname, '..', '..');
const fixtures = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/contracts/profiles.json'), 'utf8')).profiles;
// The precise profile of the contract fixtures, with one sampled call stack in its file.
const measured = Object.keys(fixtures.precise.files)[0];
const withStacks = { ...fixtures.precise, stacks: { dropped_s: 0, depth_limited: false,
  frames: [{ file: measured, line: 1, name: '<module>', first_line: 1, user: true }, { file: measured, line: 7, name: 'work', first_line: 5, user: true }],
  samples: [{ thread: '1', thread_name: 'MainThread', frames: [0, 1], python_s: 1, native_s: 0.5, system_s: 0, unsplit_s: 0, samples: 15 }] } };
const text = JSON.stringify(withStacks), profile = parseProfile(text);
assert(profile && profile.stacks.frames.length === 2, 'the fixture is a profile with call stacks');

// 1. The committed page is the build of the current sources.
const built = execFileSync(process.execPath, [path.join(root, 'scripts/build-report.js'), '--check'], { encoding: 'utf8' });
assert.match(built, /^PASS /);
const template = fs.readFileSync(path.join(root, 'src/python/memory_guardian/report_page.html'), 'utf8').replace(/\r\n/g, '\n');
assert.equal(template.split('__PMG_DATA__').length, 2, 'one place for the profile');
assert.equal(template.split('__PMG_NONCE__').length, 5, 'the policy and three script elements');
assert(!/\b(?:src|href)=/.test(template), 'the page loads no file: no src and no href');
assert(!template.includes('innerHTML'), 'nothing of a profile is read as HTML');

// 2. The host, on a stand-in page.
function host(input, picked = null) {
  const page = { sent: [], shown: [], failed: [], picks: 0,
    send(message) { this.sent.push(message); }, showLocation(file, line) { this.shown.push([file, line]); },
    fail(message) { this.failed.push(message); }, pickFile() { this.picks++; return Promise.resolve(picked); } };
  return { page, receive: standaloneHost(input, page) };
}
const frame = profile.stacks.frames[1];
const freshness = { [frame.file]: true };

(async () => {
  {
    const { page, receive } = host({ profile: text, freshness });
    assert.deepEqual(page.sent, [], 'nothing before the page says it is ready');
    receive({ type: 'ready' });
    const report = page.sent[0];
    assert.deepEqual([page.sent.length, report.type, report.script, report.wall], [1, 'report', profile.script, profile.wall_s]);
    assert.deepEqual([report.baselines, report.compareWith, report.comparison, report.compareError], [null, null, null, ''],
      'no baseline folder outside the editor: the page then hides "Save this run"');
    assert.equal(report.freshness, freshness);
    // The controls of the page change the state, as in the extension; an invalid message changes nothing.
    receive({ type: 'filter', metric: 'python', thread: '', frames: 'mine', inverted: true });
    assert.deepEqual([page.sent.length, page.sent[1].metric, page.sent[1].frames, page.sent[1].inverted], [2, 'python', 'mine', true]);
    receive({ type: 'filter', metric: 'nope', thread: '', frames: 'mine', inverted: true });
    receive(null); receive('ready'); receive({ type: 'saveBaseline' }); receive({ type: 'compare', name: 'x' });
    assert.equal(page.sent.length, 2, 'no answer to what the host does not know');
    receive({ type: 'neighbors', key: functionKey(frame) });
    assert.deepEqual([page.sent.length, page.sent[2].type], [3, 'neighbors']);
    // A location: only one that the profile recorded reaches the page.
    receive({ type: 'open', file: frame.file, line: frame.line });
    receive({ type: 'open', file: '/etc/passwd', line: 1 });
    receive({ type: 'open', file: frame.file, line: 0 });
    receive({ type: 'open', file: frame.file, line: '3' });
    assert.deepEqual(page.shown, [[frame.file, frame.line]]);
  }
  {
    // A baseline given with the page, then removed in the page, then another one chosen from a file.
    const other = JSON.stringify({ ...withStacks, wall_s: withStacks.wall_s * 2 });
    const { page, receive } = host({ profile: text, freshness, baseline: { label: 'old.json', text: other } }, { label: 'picked.json', text });
    receive({ type: 'ready' });
    const first = page.sent[0];
    assert.deepEqual([first.compareWith.label, first.compareError, first.comparison.baseline.wall, first.comparison.current.wall],
      ['old.json', '', profile.wall_s * 2, profile.wall_s]);
    receive({ type: 'compare', name: '' });
    assert.deepEqual([page.sent[1].compareWith, page.sent[1].comparison], [null, null]);
    receive({ type: 'compareFile' });
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual([page.picks, page.sent.length, page.sent[2].compareWith.label, page.sent[2].comparison.baseline.wall], [1, 3, 'picked.json', profile.wall_s]);
  }
  {
    // A file that is no profile says so in the Compare tab; a cancelled choice changes nothing.
    const bad = host({ profile: text, freshness, baseline: { label: 'notes.json', text: '{"schema": 1}' } });
    bad.receive({ type: 'ready' });
    assert.deepEqual([bad.page.sent[0].comparison, bad.page.sent[0].compareError], [null, 'notes.json is not a readable profile (schema 2 or 3 required).']);
    const empty = host({ profile: text, freshness, baseline: { label: 'empty.json', text: '' } });
    empty.receive({ type: 'ready' });
    assert.match(empty.page.sent[0].compareError, /^empty\.json is not a readable profile/);
    const cancelled = host({ profile: text, freshness });
    cancelled.receive({ type: 'compareFile' });
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual([cancelled.page.picks, cancelled.page.sent], [1, []]);
  }
  {
    const { page, receive } = host({ profile: '{"schema": 99}', freshness: {} });
    receive({ type: 'ready' });
    assert.deepEqual([page.failed, page.sent], [['This file is not a readable profile (schema 2 or 3 required).'], []]);
  }

  // 3. The built page, as a browser runs it: its two scripts, in order, with no Node global.
  {
    const scripts = [...template.matchAll(/<script nonce="__PMG_NONCE__">([\s\S]*?)<\/script>/g)].map(match => match[1]);
    assert.equal(scripts.length, 2, 'the host, then the page');
    const node = tag => ({ tagName: String(tag).toUpperCase(), children: [], value: '', style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
      append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; }, setAttribute() {}, addEventListener() {}, querySelectorAll: () => [] });
    const ids = { 'pmg-data': { textContent: JSON.stringify({ profile: text, freshness, baseline: null }) } };
    const delivered = [], listeners = {};
    const sandbox = { setTimeout, clearTimeout, navigator: {}, MessageEvent: class { constructor(type, init) { this.type = type; this.data = init.data; } },
      addEventListener(type, listener) { (listeners[type] ??= []).push(listener); },
      dispatchEvent(event) { delivered.push(event); return true; },   // the page's own rendering needs a real document
      document: { body: node('body'), getElementById: id => (ids[id] ??= node('div')), createElement: node, createElementNS: (_, t) => node(t),
        querySelector: () => null, querySelectorAll: () => [] } };
    sandbox.window = sandbox;            // in a browser the window is the global object
    vm.createContext(sandbox);
    assert.equal(vm.runInContext('typeof process + typeof require', sandbox), 'undefinedundefined');
    new vm.Script(scripts[0]).runInContext(sandbox);
    assert.equal(typeof sandbox.acquireVsCodeApi, 'function', 'the host gives the page what VS Code gives a webview');
    new vm.Script(scripts[1]).runInContext(sandbox);   // ends with postMessage({type:'ready'})
    assert.deepEqual(delivered.map(event => [event.type, event.data.type, event.data.script]), [['message', 'report', profile.script]]);
    assert(listeners.message?.length === 1 && listeners.DOMContentLoaded?.length === 1, 'the page listens for the report');
    // A recorded location goes to the bar at the foot of the page, as text.
    sandbox.acquireVsCodeApi().postMessage({ type: 'open', file: frame.file, line: frame.line });
    const bar = sandbox.document.body.children[0];
    assert.deepEqual([bar.id, bar.textContent], ['pmgLocation', `${frame.file}:${frame.line}  (open this location in your editor)`]);
  }
  console.log('PASS the report page of the pip package: built from the sources, host answers, comparison, locations, and the page script');
})().catch(error => { console.error(error); process.exitCode = 1; });
