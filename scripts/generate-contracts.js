// Keep the runtime independent of the documentation tree and the schema validator.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { profile, summary } = require('./contracts');
const settings = require('../package.json').contributes.configuration.properties;

const check = process.argv[2] === '--check';
if (process.argv.length !== (check ? 3 : 2)) throw new Error('Usage: node scripts/generate-contracts.js [--check]');

const version = profile.properties.schema;
const choices = {
  MEMORY_MODES: profile.properties.memory_mode.enum,
  MONITORING_MODES: profile.properties.monitoring.properties.requested.enum,
  ALLOCATION_BACKENDS: profile.$defs.allocationBackend.properties.backend.enum,
};
const format = summary.properties.format.const;
assert(version.enum.every(Number.isSafeInteger) && version.enum.includes(version.default), 'Invalid profile writer version');
assert.equal(typeof format, 'string');
assert.deepEqual(summary.properties.run.properties.memory_mode.enum, choices.MEMORY_MODES, 'Summary memory modes differ from profile');
for (const [setting, values] of Object.entries({
  memoryMode: choices.MEMORY_MODES, monitoring: choices.MONITORING_MODES, allocationBackend: choices.ALLOCATION_BACKENDS,
})) {
  assert(values.length && values.every(value => typeof value === 'string'), setting);
  assert.deepEqual(settings['pythonMemoryGuardian.profile.' + setting].enum, values, 'Manifest choices differ for ' + setting);
}

function output(relative, lines) {
  const file = path.resolve(__dirname, '..', relative);
  const text = lines.join('\n') + '\n';
  if (check) {
    if (!fs.existsSync(file) || fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n') !== text) {
      console.error(relative + ' is stale. Run npm run generate:contracts and review the diff.');
      process.exitCode = 1;
    }
  } else {
    fs.writeFileSync(file, text);
  }
}

const header = 'Generated from docs/pmg-*.schema.json by npm run generate:contracts. Do not edit.';
const list = values => values.map(value => JSON.stringify(value)).join(', ');
output('src/python/pmg_profiler/_contract.py', [
  '# ' + header,
  'SCHEMA = ' + version.default,
  ...Object.entries(choices).map(([key, values]) => key + ' = (' + list(values) + ',)'),
]);
output('src/typescript/contracts.ts', [
  '// ' + header,
  ...Object.entries({ PROFILE_VERSIONS: version.enum, ...choices })
    .map(([key, values]) => 'export const ' + key + ' = [' + list(values) + '] as const;'),
  'export const SUMMARY_FORMAT = ' + JSON.stringify(format) + ';',
]);
