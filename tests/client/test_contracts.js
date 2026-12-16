// Shared with profile_contract_test.py. No extension host or earlier profiler run is needed.
const assert = require('node:assert/strict');
const { assertProfile, assertSummary } = require('../../scripts/contracts');
const { parseProfile } = require('../../out/profile/parse');
const { ProfileIndex } = require('../../out/profile/index');
const { isGrowingRetention, retentionGrowing } = require('../../out/profile/metrics');
const { diagnose } = require('../../out/report/model/diagnosis');
const { buildSummary } = require('../../out/summary/summary');
const { source, profiles } = require('../fixtures/contracts/profiles.json');
const expected = require('../fixtures/contracts/expected-summaries.json');
const cases = require('../fixtures/contracts/retention-cases.json');

function parse(input, name) {
  assertProfile(input, name);
  const profile = parseProfile(JSON.stringify(input));
  assert.deepEqual(profile, input, name);
  return profile;
}

function summarize(profile) {
  const summary = buildSummary({
    profile, root: '/project', profilePath: '/project/.pmg/profile.json', platform: 'linux',
    generatedAt: '2026-01-01T00:00:05Z', generator: 'contract test',
    freshness: {}, staticDiagnostics: {}, thresholds: { hotShare: 0.05, hotMb: 50 }, comparison: null,
  });
  // Compare what survives the JSON write, including explicit nulls and measured zeroes.
  const written = JSON.parse(JSON.stringify(summary));
  assertSummary(written);
  return written;
}

// Keep the evidence and decisions readable without snapshotting every explanation.
function evidence(summary) {
  return {
    run: summary.run,
    totals: Object.fromEntries(Object.entries(summary.totals).map(([key, m]) => [key, m === null ? null : m.value])),
    capabilities: Object.fromEntries(Object.entries(summary.capabilities).map(([key, c]) => [key, c.status])),
    retention: summary.retention === null ? null : summary.retention.findings.map(f => ({
      file: f.file, line: f.line, status: f.status, held_at_exit_mb: f.held_at_exit_mb,
      held_at_last_snapshot_mb: f.held_at_last_snapshot_mb, largest_snapshot_mb: f.largest_snapshot_mb,
      share_of_traced_peak: f.share_of_traced_peak,
    })),
  };
}

assert.deepEqual(Object.keys(expected).sort(), Object.keys(profiles).sort());
for (const [name, input] of Object.entries(profiles)) {
  const p = parse(input, name);
  const summary = summarize(p);
  assert.equal(summary.format, 'pmg-summary/1', name);
  assert.deepEqual(summary.profile, { path: '.pmg/profile.json', schema: p.schema }, name);
  assert.deepEqual(evidence(summary), expected[name], name);
  for (const key of ['allocation_backend', 'memory_guard', 'memory_observations']) {
    assert.deepEqual(summary[key], input[key] ?? null, name + ' ' + key);
  }
  if (p.memory_stacks) {
    const stacks = summary.memory_stacks;
    assert.equal(stacks.snapshot_at_exit, expected[name].run.memory_snapshot_at_exit, name);
    assert.equal(stacks.last_snapshot.total_mb, expected[name].totals.held_at_last_snapshot_mb, name);
    assert.deepEqual(stacks.exit, stacks.snapshot_at_exit ? stacks.last_snapshot : null, name);
  } else {
    assert.equal(summary.memory_stacks, null, name);
  }
}

const { precise, lost, scoped, fastCompleted, memray } = profiles;
const { script } = precise;
const index = new ProfileIndex(precise);
// The editor supplies decoded document text without the UTF-8 signature.
const document = source.replace(/^\uFEFF/, '');
assert.equal(index.state(script, document), 'fresh');
assert.equal(index.state(script, document.replace(/\r\n/g, '\n')), 'fresh');
assert.equal(index.state(script, document + '# edit'), 'stale');
assert.equal(index.state('/project/other.py', document), 'absent');

// Known discrepancy: shareOfPeak divides the released 5 MB by 4 MB of bookkeeping
// and caps it at 100%, even though the traced program peak is 100 MB.
assert.equal(diagnose(precise)[0].peakShare, 1);
assert(summarize(precise).next_steps.some(step => step.includes('100% of the traced peak')));
for (const [bookkeeping, share] of [[10, 0.5], [15, 0.333], [0, null], [undefined, null]]) {
  const summary = summarize({ ...precise, tracemalloc_peak_mb: bookkeeping });
  assert.equal(summary.retention.findings[0].share_of_traced_peak, share);
}

for (const [name, { python, typescript }] of Object.entries(cases)) {
  // Consume the exact memory fields that the Python report test checks, including omissions.
  const row = { time_s: 0, share: 0, python_s: 0, native_s: 0, system_s: 0, samples: 0,
    rss_growth_mb: 0, rss_release_mb: 0, ...python };
  const p = parse({ ...profiles.legacy, schema: 3, memory_snapshot_at_exit: true,
    files: { [script]: { 1: row } } }, name);
  const entry = p.files[script][1];
  assert.equal(retentionGrowing(entry.retention?.points ?? []), typescript.pointsGrowing, name);
  assert.equal(isGrowingRetention(entry, p), typescript.status === 'growing', name);
  assert.equal(diagnose(p)[0].status, typescript.status, name);
  const summary = summarize(p);
  assert.equal(summary.retention.findings[0].status, typescript.status, name);
  assert.equal(summary.lines[0].suspected_leak, typescript.status === 'growing' ? true : undefined, name);
}

for (const [name, invalid] of Object.entries({
  unknownSchema: { ...precise, schema: 4 },
  missingSchema: { ...precise, schema: undefined },
  invalidMode: { ...precise, memory_mode: 'unknown' },
  missingFiles: { ...precise, files: undefined },
  negativeTime: { ...precise, wall_s: -1 },
  wrongUnits: { ...precise, peak_traced_mb: '100 MB' },
  invalidLine: { ...precise, files: { [script]: { 0: precise.files[script][1] } } },
  missingEvents: { ...precise, gc: { ...precise.gc, events: undefined } },
  shortPoint: { ...precise, timeline: [[0, 1]] },
  unknownBackend: { ...memray, allocation_backend: { ...memray.allocation_backend, backend: 'unknown' } },
  lostAtExit: { ...lost, memory_snapshot_at_exit: true },
  scopedAtExit: { ...scoped, memory_snapshot_at_exit: true },
  inconsistentGuard: { ...fastCompleted, memory_guard: { ...fastCompleted.memory_guard, stop_reason: 'interrupted' } },
  additiveDomains: { ...memray, allocation_backend: { ...memray.allocation_backend, domain_totals_additive: true } },
})) {
  const json = JSON.stringify(invalid);
  assert.throws(() => assertProfile(JSON.parse(json), name), assert.AssertionError, name);
  assert.equal(parseProfile(json), undefined, name);
}

// Schema describes structure. A valid shape can still reference a missing stack.
const dangling = { ...precise, timeline: [[0, 0, 0]], timeline_stacks: [0] };
assertProfile(dangling);
assert.equal(parseProfile(JSON.stringify(dangling)), undefined);

// The parser passes through service metadata that the producer schema checks.
const { timeOnlyService } = profiles;
const run = timeOnlyService.run;
const badCall = { ...timeOnlyService, run: { ...run, service: { ...run.service, call: 'one' } } };
assert.throws(() => assertProfile(badCall), /\/run\/service\/call/);
assert.deepEqual(parseProfile(JSON.stringify(badCall)), badCall);

// A malformed depth survives the reader and reaches the summary unchanged.
const badDepth = { ...precise, frames: 'four' };
assert.throws(() => assertProfile(badDepth), /\/frames/);
const parsedDepth = parseProfile(JSON.stringify(badDepth));
assert.deepEqual(parsedDepth, badDepth);
assert.throws(() => summarize(parsedDepth), /\/run\/traceback_frames/);

// Windowed growth only describes the selected samples, even for a scoped trace.
assert.equal(diagnose(scoped)[0].status, 'retained');
assert.equal(diagnose(scoped, { from: 0, to: 3 })[0].status, 'growing');

// Additive fields stay compatible, even when they are unknown to the reader.
parse({ ...precise, future_field: 42 }, 'additive profile field');

console.log(`PASS profile contracts: ${Object.keys(profiles).length} profiles, ${Object.keys(cases).length} retention cases`);
