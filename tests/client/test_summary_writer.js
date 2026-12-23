// Exercise the run lifecycle and on-disk format without a VS Code host.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { mock } = require('node:test');
const { assertSummary } = require('../../scripts/contracts');
const { ProfileIndex } = require('../../out/profile/index');
const { buildSummary } = require('../../out/summary/summary');
const { SummaryWriter } = require('../../out/summary/writer');
const { profiles } = require('../fixtures/contracts/profiles.json');

const root = fs.mkdtempSync(path.join(os.tmpdir(), 'pmg-writer-'));
const inputs = { root, generator: 'writer test', freshness: {}, staticDiagnostics: {},
  thresholds: { hotShare: 0.05, hotMb: 50 }, comparison: null };
const requests = [];
const writer = new SummaryWriter((index, file) => {
  requests.push([index, file]);
  return inputs;
}, assert.fail);
mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 0, 1) });
try {
  const first = new ProfileIndex(profiles.legacy);
  writer.loaded(first, path.join(root, 'profile.json'));
  writer.loaded(first, path.join(root, '.pmg', 'saved.json'));
  mock.timers.tick(500);
  assert.equal(requests.length, 0);

  // A newer run in another workspace folder supersedes the pending write.
  const other = path.join(root, 'other', '.pmg', 'profile.json');
  writer.loaded(first, other);
  mock.timers.tick(250);
  const dir = path.join(root, '.pmg');
  fs.mkdirSync(dir);
  const profilePath = path.join(dir, 'profile.json');
  for (const [name, profile] of Object.entries(profiles)) {
    const index = new ProfileIndex(profile);
    writer.loaded(index, profilePath);
    writer.profileDeleted(other);
    mock.timers.tick(500);
    assert.deepEqual(requests.splice(0), [[index, profilePath]], name);
    const actual = fs.readFileSync(path.join(dir, 'summary.json'), 'utf8');
    assertSummary(JSON.parse(actual), name);
    const expected = buildSummary({ ...inputs, profile, profilePath, generatedAt: new Date().toISOString() });
    assert.equal(actual, JSON.stringify(expected, null, 1), name);
  }
} finally {
  writer.dispose();
  mock.timers.reset();
  fs.rmSync(root, { recursive: true, force: true });
}
console.log('PASS summary writer: run selection and serialized profile contracts');
