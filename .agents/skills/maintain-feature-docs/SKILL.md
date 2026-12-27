---
name: maintain-feature-docs
description: Keep this repository's feature map and relevant guides synchronized whenever application code, tests, scripts, build files, or code-related configuration changes.
---

# Maintain feature documentation

Apply this skill to every code-related change in this repository. Make a meaningful documentation edit in the same change, including for internal implementation updates. Choose the document that explains the changed behavior, contract, dependency, build step, or test workflow. Do not add filler text simply to satisfy this requirement.

## Documentation targets

- `docs/feature-map.md` is the canonical implemented-feature map. Update it when a change affects a trigger, command, editor event, setting, CLI action, view, processing path, result, failure path, shared dependency, process boundary, backend difference, schema, rule, or build-time resource relationship. Update its feature-to-code table and test references when the corresponding paths or symbols change. Keep planned and unused capabilities separate from implemented ones.
- Each topic has one home. Update its page and link to it from related tasks. Use `mkdocs.yml` for navigation. Keep `docs/user-guide.md` and `docs/technical-document.md` as linked indexes with their legacy anchors.
  - `docs/index.md`, `docs/getting-started/` and `docs/tutorial/` cover installation and the first complete workflow. `docs/examples/` covers specific workloads.
  - `docs/guides/` covers editor tasks, reports, annotations, services, containers and CI. Use `docs/troubleshooting.md` for problems and remedies.
  - `docs/06-rules.md` indexes the rules. Each `docs/reference/rules/<code>.md` has the trigger, a reported example and alternative, limitations, evidence, fix safety, policy and suppression. Keep both Python examples consistent with the analyzer.
  - `docs/08-project-policy.md` covers policy and suppression. `docs/reference/cli/` covers commands, arguments and exit codes. `docs/reference/settings.md` covers VS Code commands and defaults.
  - `docs/concepts/` covers analysis, measurements, cost and limits. Use short, active sentences in Simplified Technical English where possible. `docs/advanced/` covers memory guard, allocator capture and cooperative diagnostics. For fields update `docs/reference/formats.md` and the matching `docs/pmg-*.schema.json`.
  - `docs/contributing/` covers development, tests, documentation, packaging, publishing and verification records. `docs/glossary.md` defines technical terms.
  - `README.md` is also the Marketplace page. Update it for changes to the summary, requirements, first-run steps or documentation links.
  - Keep headings unique within a document and check incoming links after moves. Register new pages in `mkdocs.yml`.
- Update `CHANGELOG.md` when a user-visible release change warrants a release note.
- For internal changes that leave the feature overview intact, document the changed implementation relationship in the relevant dependency graph or developer guide. Do not alter the overview merely to record an internal refactor.

## Method

1. Inspect the code diff and follow affected calls and data contracts through the extension (`src/typescript`), Python server and profiler (`src/python`), Rust server (`src/rust/src`), manifest/build files, and tests as applicable. Use code as the authority; existing docs are cross-checks.
2. Before finishing, edit the relevant documentation in the same working tree. For feature-map changes, keep Mermaid diagrams compact and top-down, with at most five nodes horizontally; label every edge with the actual call, data flow, validation, render, publish, or build-time relationship. Distinguish runtime and data flow from build-time dependencies. Show process boundaries, important branches and failures, and Python/Rust alternatives where they affect behavior. Preserve the existing overview, colors, font, and line style unless the behavior or user request calls for changing them. Do not invent a relationship or omit a verified dependency to simplify the drawing.
3. Keep links, paths, symbols, feature-to-code rows, and relevant test names accurate. Provide code references for changed implementation relationships. Mark inferred relationships explicitly. If a dependency is shared intentionally, describe it as sharing; call it harmful coupling only when code evidence shows a concrete coordination or failure risk.
4. Verify the affected documentation against the final code diff. Follow `docs/contributing/documentation.md` to run `python scripts/check_docs.py` and the strict MkDocs build. Check Mermaid syntax or rendering where tools are available and report any verification limit. Do not report a feature as implemented solely because it appears in a plan or old documentation.

Finish a code task only after its matching documentation change is complete. If a proposed edit has no documentable effect, explain that exception to the user instead of adding misleading text.
