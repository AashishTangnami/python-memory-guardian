// Development only. The profiler and extension never load Ajv or the docs tree.
const assert = require('node:assert/strict');
const Ajv2020 = require('ajv/dist/2020');
const profile = require('../docs/pmg-profile.schema.json');
const summary = require('../docs/pmg-summary.schema.json');
const ajv = new Ajv2020({ strict: true });

function validator(schema, filename) {
  const check = ajv.compile(schema);
  return (value, context) => {
    if (!check(value)) {
      const error = check.errors[0];
      const label = context ? `${context} (${filename})` : filename;
      assert.fail(`${label} ${error.instancePath || '/'} ${error.message} ${JSON.stringify(error.params)}`);
    }
  };
}

module.exports = {
  profile, summary,
  assertProfile: validator(profile, 'profile.json'),
  assertSummary: validator(summary, 'summary.json'),
};
