# Change a static rule

The Python and Rust servers must produce the same diagnostic code, range, severity, message, and related information.

1. Add or edit its wording in `src/python/memory_guardian/messages.json`. Use a `sized` variant (with `{placeholders}` from `probe.py`) and a `neutral` variant, and write a `short` text: one line without a full stop, the pattern and then the usual fix after a semicolon, with only the placeholders of the finding that `neutral` uses. The check command prints it by default; `cli_test.py` fails for a rule without one.
2. Implement the detection in `src/python/memory_guardian/rules/` (Python `ast`), usually in `visitor.py`. Use [`Visitor.add`](../../src/python/memory_guardian/rules/visitor.py#L87) or return [Finding](../../src/python/memory_guardian/rules/model.py#L18) objects from a separate pass. Keep protocol imports in `memory_guardian/lsp.py`.
3. Mirror it in the module of the same name in `src/rust/src/` (tree-sitter). To check node shapes, install the optional development tools (see [Install and build](development.md#install-and-build)) and print the parse tree; don't guess them. Read a child with `field` or `call_args` and a parent with `outer` (all in `syntax.rs`), not with `child_by_field_name` or `Node::parent`: tree-sitter keeps a node for every pair of redundant parentheses, `ast` has none, and these helpers step over it. The parity test runs each fixture again with every expression in parentheses and fails on a rule that misses one.
4. Add the code to `RULE_TRAITS` in `src/python/memory_guardian/rules/tables.py` and `src/rust/src/tables.rs` with its evidence strength and fix safety (see the [rules reference](../06-rules.md#evidence-strength-and-fix-safety)); `static_regression_test.py` fails if a code is missing or the two tables differ.
5. Add positive **and** negative cases to a fixture in `tests/fixtures/static/`, marked with `# expect: <code>`.
6. Run `npm run build:rust && PMG_REQUIRE_RUST=1 npm run test:parity`. Both servers must produce the same output.
7. Add the code, and its group if it is new, to the `rules` properties in `schemas/memory-guardian-policy.schema.json`, so that the editor offers it in a [project policy](../08-project-policy.md) file. The servers accept the new code in a policy without this step, because they read the codes from `messages.json`; `policy_test.py` fails if the schema's list and the codes differ.
8. Run `npm run lint:python`. The fixtures are only parsed, never run, so the tests pass on a case that reads a name before it is assigned (`total = total + x` with no earlier `total`), but Ruff rejects it as an undefined name and `npm run lint` fails on every CI runner. Pass such a name in as a function parameter. Ruff also reports an `except ... as exc` name used inside a lambda or nested function, because Python unbinds it when the handler ends; when that use is the case under test, mark the line `# noqa: F821`.

9. Add the rule page and examples, update the [rule index](../06-rules.md) and run the [documentation checks](documentation.md#check-a-change).

The [rules reference](../06-rules.md) lists the current codes. Runtime profiling lives separately in `src/python/pmg_profile.py` and `src/python/pmg_profiler/`.

## Change the project policy format

The [project policy](../08-project-policy.md) is loaded twice: by `src/python/memory_guardian/rules/policy.py` and by `src/rust/src/policy.rs`. Both must accept the same files, report the same problems in the same order with the same text, and apply the same result. A change to the format needs all of these:

1. Both loaders (`load`), and where the value is used: `analyze` for levels and suppression, the visitors' call hook for name lists and declared rules.
2. Text that a finding shows goes in the `_policy` entry of `src/python/memory_guardian/messages.json`, not in either server. Problem strings are written in both loaders; the parity test compares them.
3. `schemas/memory-guardian-policy.schema.json`, which gives completion and checks in the editor. Its top level rejects unknown keys, as the loaders do.
4. The fixtures in `tests/fixtures/static/`: `policy_cases.py` with `policy_cases.policy.json` (a `# next: code level` comment states what the following line reports), and `policy_invalid.policy.json` with the expected problems in `policy_invalid.problems.json`.
5. The [project policy guide](../08-project-policy.md).

Two differences between the JSON parsers are closed on the Python side: `_strict` in `policy.py` rejects what `serde_json` rejects (a lone surrogate escape, a number outside the float range, more than 127 levels of nesting). Trimming in suppression comments is spaces and tabs only in both servers, because Python and Rust disagree on what else is white space.

## Change a profile or summary contract

1. Check a report from the [Python writer](../../src/python/pmg_profiler/report.py#L8), the [runtime parser](../../src/typescript/profile/parse.ts#L7) and the [summary builder](../../src/typescript/summary/summary.ts). Record the observed behavior in [contract tests](../../tests/client/test_contracts.js) before changing a contract. The [schema and parser cover different checks](../reference/formats.md).
2. Edit the [profile schema](../pmg-profile.schema.json) or [summary schema](../pmg-summary.schema.json) and the [field reference](../reference/formats.md). Each schema works on its own. The profile version enum lists readable versions. Its default selects the Python writer version. Keep shared mode choices in sync with the summary and [extension settings](../../package.json).
3. Run `npm run generate:contracts` and review both [Python](../../src/python/pmg_profiler/_contract.py) and [TypeScript](../../src/typescript/contracts.ts) outputs. Commit changed outputs with the schemas. This command only generates version and choice constants. Update the affected writer, TypeScript interfaces, runtime checks and test fixtures for changes to other fields.
4. Run `npm run check:contracts` and `npm test`. The [shared validator](../../scripts/contracts.js) uses Ajv in strict mode during development. The installed extension and standalone profiler use the checked-in constants and need no schema files at runtime.
