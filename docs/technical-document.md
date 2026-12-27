# Technical guide

Use the [feature map](feature-map.md) to trace a command to its implementation and tests. Use this guide to understand a measurement, inspect the files from a run or change PMG.

[User guide](user-guide.md) · [Command reference](reference/cli/index.md) · [Rules](06-rules.md) · [Project policy](08-project-policy.md)

<a id="python-memory-guardian-technical-document"></a>
<a id="contents"></a>

## How PMG works

- <a id="1-overview"></a>**[Architecture overview](concepts/overview.md)**
    - <a id="problems-that-pmg-finds"></a>[Problems that PMG finds](concepts/overview.md#problems-that-pmg-finds)
    - <a id="parts-of-pmg"></a>[Parts of PMG](concepts/overview.md#parts-of-pmg)
- <a id="2-static-analysis"></a>**[Static analysis](concepts/static-analysis.md)**
    - <a id="how-it-works"></a>[How it works](concepts/static-analysis.md#how-it-works)
    - <a id="rules"></a>[Rules](concepts/static-analysis.md#rules)
    - <a id="two-language-servers"></a>[Two language servers](concepts/static-analysis.md#two-language-servers)
    - <a id="project-policy"></a>[Project policy](concepts/static-analysis.md#project-policy)
- <a id="3-runtime-profiler"></a>**[Runtime profiler](concepts/runtime-profiler.md)**
    - <a id="how-a-profile-starts"></a>[How a profile starts](concepts/runtime-profiler.md#how-a-profile-starts)
    - <a id="memory-modes"></a>[Memory modes](concepts/runtime-profiler.md#memory-modes)
    - <a id="how-the-profiler-measures-time"></a>[How the profiler measures time](concepts/runtime-profiler.md#how-the-profiler-measures-time)
    - <a id="how-fast-mode-measures-memory"></a>[How fast mode measures memory](concepts/runtime-profiler.md#how-fast-mode-measures-memory)
    - <a id="how-precise-mode-measures-memory"></a>[How precise mode measures memory](concepts/runtime-profiler.md#how-precise-mode-measures-memory)
    - <a id="native-memory-estimate"></a>[Native memory estimate](concepts/runtime-profiler.md#native-memory-estimate)
    - <a id="allocation-by-call-path"></a>[Allocation by call path](concepts/runtime-profiler.md#allocation-by-call-path)
    - <a id="phases"></a>[Phases](concepts/runtime-profiler.md#phases)
    - <a id="precise-mode-for-one-function"></a>[Precise mode for one function](concepts/runtime-profiler.md#precise-mode-for-one-function)
    - <a id="comparison-of-two-runs"></a>[Comparison of two runs](concepts/runtime-profiler.md#comparison-of-two-runs)

## Control a run

- <a id="4-memory-guard"></a>**[Memory guard](advanced/memory-guard.md)**
    - <a id="budget-and-reserve"></a>[Budget and reserve](advanced/memory-guard.md#budget-and-reserve)
    - <a id="monitoring-by-platform"></a>[Monitoring by platform](advanced/memory-guard.md#monitoring-by-platform)
    - <a id="stops-exit-codes-and-saved-evidence"></a>[Stops, exit codes and saved evidence](advanced/memory-guard.md#stops-exit-codes-and-saved-evidence)
- <a id="5-allocator-capture"></a>**[Allocator capture](advanced/allocator-capture.md)**
    - <a id="what-a-capture-holds"></a>[What a capture holds](advanced/allocator-capture.md#what-a-capture-holds)
    - <a id="how-to-interpret-it"></a>[How to interpret it](advanced/allocator-capture.md#how-to-interpret-it)
    - <a id="files-limits-and-cost"></a>[Files, limits and cost](advanced/allocator-capture.md#files-limits-and-cost)
- <a id="6-cooperative-diagnostics"></a>**[Cooperative diagnostics](advanced/diagnostics.md)**
    - <a id="workload-growth-and-retention"></a>[Workload growth and retention](advanced/diagnostics.md#workload-growth-and-retention)
    - <a id="allocation-copies-and-structures"></a>[Allocation, copies and structures](advanced/diagnostics.md#allocation-copies-and-structures)
    - <a id="thread-process-and-asynchronous-conflicts"></a>[Thread, process and asynchronous conflicts](advanced/diagnostics.md#thread-process-and-asynchronous-conflicts)
    - <a id="validation-and-limits-of-cooperative-diagnostics"></a>[Validation and limits of cooperative diagnostics](advanced/diagnostics.md#validation-and-limits-of-cooperative-diagnostics)

## Interpret the data

- <a id="7-files-and-report"></a>**[Files and report](concepts/files.md)**
    - <a id="files-in-pmg"></a>[Files in .pmg](concepts/files.md#files-in-pmg)
    - <a id="the-report"></a>[The report](concepts/files.md#the-report)
- <a id="8-profile-and-summary-format"></a>**[Profile and summary formats](reference/formats.md)**
    - <a id="run-fields"></a>[Run fields](reference/formats.md#run-fields)
    - <a id="memory-totals"></a>[Memory totals](reference/formats.md#memory-totals)
    - <a id="timeline"></a>[Timeline](reference/formats.md#timeline)
    - <a id="files-and-lines"></a>[Files and lines](reference/formats.md#files-and-lines)
    - <a id="retention-decisions"></a>[Retention decisions](reference/formats.md#retention-decisions)
    - <a id="functions"></a>[Functions](reference/formats.md#functions)
    - <a id="call-stacks-time"></a>[Call stacks (time)](reference/formats.md#call-stacks-time)
    - <a id="memory-stacks"></a>[Memory stacks](reference/formats.md#memory-stacks)
    - <a id="largest-objects"></a>[Largest objects](reference/formats.md#largest-objects)
    - <a id="garbage-collection-and-cooperative-diagnostics"></a>[Garbage collection and cooperative diagnostics](reference/formats.md#garbage-collection-and-cooperative-diagnostics)
    - <a id="summary-contract"></a>[Summary contract](reference/formats.md#summary-contract)
    - <a id="allocator-backend-fields"></a>[Allocator backend fields](reference/formats.md#allocator-backend-fields)
- <a id="9-accuracy-cost-and-limits"></a>**[Accuracy, cost and limits](concepts/accuracy.md)**
    - <a id="how-to-read-the-results"></a>[How to read the results](concepts/accuracy.md#how-to-read-the-results)
    - <a id="cost"></a>[Cost](concepts/accuracy.md#cost)
    - <a id="limits"></a>[Limits](concepts/accuracy.md#limits)
    - <a id="comparison-with-scalene"></a>[Comparison with Scalene](concepts/accuracy.md#comparison-with-scalene)
    - <a id="measurement-record"></a>[Measurement record](concepts/accuracy.md#measurement-record)

## Contribute

- <a id="10-development"></a>**[Development setup](contributing/development.md)**
    - <a id="prerequisites"></a>[Prerequisites](contributing/development.md#prerequisites)
    - <a id="one-command"></a>[One command](contributing/development.md#one-command)
    - <a id="install-and-build"></a>[Install and build](contributing/development.md#install-and-build)
    - <a id="rust-backend"></a>[Rust backend](contributing/development.md#rust-backend)
    - <a id="run-a-development-build"></a>[Run a development build](contributing/development.md#run-a-development-build)
    - <a id="debug-each-part"></a>[Debug each part](contributing/development.md#debug-each-part)
    - <a id="project-layout"></a>[Project layout](contributing/development.md#project-layout)
- <a id="change-a-static-rule"></a>**[Change a static rule](contributing/changes.md)**
    - <a id="change-the-project-policy-format"></a>[Change the project policy format](contributing/changes.md#change-the-project-policy-format)
    - <a id="change-a-profile-or-summary-contract"></a>[Change a profile or summary contract](contributing/changes.md#change-a-profile-or-summary-contract)
- <a id="11-tests-and-ci"></a>**[Tests and CI](contributing/testing.md)**
    - <a id="run-tests"></a>[Run tests](contributing/testing.md#run-tests)
    - <a id="memory-guard-witnesses"></a>[Memory guard witnesses](contributing/testing.md#memory-guard-witnesses)
    - <a id="lint-and-ci-jobs"></a>[Lint and CI jobs](contributing/testing.md#lint-and-ci-jobs)
- <a id="acceptance-validation"></a>**[Acceptance validation](contributing/acceptance.md)**
    - <a id="saved-evidence"></a>[Saved evidence](contributing/acceptance.md#saved-evidence)
    - <a id="tool-impact"></a>[Tool impact](contributing/acceptance.md#tool-impact)
    - <a id="current-coverage-limits"></a>[Current coverage limits](contributing/acceptance.md#current-coverage-limits)
    - <a id="acceptance-gate"></a>[Acceptance gate](contributing/acceptance.md#acceptance-gate)
- <a id="12-build-and-install"></a>**[Build and install the extension](contributing/extension.md)**
    - <a id="what-you-are-building"></a>[What you are building](contributing/extension.md#what-you-are-building)
    - <a id="prerequisites-for-a-build"></a>[Prerequisites for a build](contributing/extension.md#prerequisites-for-a-build)
    - <a id="build-a-package"></a>[Build a package](contributing/extension.md#build-a-package)
    - <a id="universal-package"></a>[Universal package](contributing/extension.md#universal-package)
    - <a id="build-and-install-in-one-step-macos-linux"></a>[Build and install in one step (macOS, Linux)](contributing/extension.md#build-and-install-in-one-step-macos-linux)
    - <a id="optional-a-package-with-the-rust-backend-for-your-machine"></a>[Optional: a package with the Rust backend for your machine](contributing/extension.md#optional-a-package-with-the-rust-backend-for-your-machine)
    - <a id="install-a-package"></a>[Install a package](contributing/extension.md#install-a-package)
    - <a id="check-that-it-works"></a>[Check that it works](contributing/extension.md#check-that-it-works)
    - <a id="install-into-containers-and-remote-machines"></a>[Install into containers and remote machines](contributing/extension.md#install-into-containers-and-remote-machines)
    - <a id="share-with-your-team-without-the-marketplace"></a>[Share with your team without the Marketplace](contributing/extension.md#share-with-your-team-without-the-marketplace)
    - <a id="update-or-uninstall-a-local-install"></a>[Update or uninstall a local install](contributing/extension.md#update-or-uninstall-a-local-install)
- <a id="the-python-package"></a>**[The Python package](contributing/python.md)**
    - <a id="what-the-python-package-holds"></a>[What the Python package holds](contributing/python.md#what-the-python-package-holds)
    - <a id="build-the-python-package"></a>[Build the Python package](contributing/python.md#build-the-python-package)
    - <a id="install-and-run-the-python-package"></a>[Install and run the Python package](contributing/python.md#install-and-run-the-python-package)
    - <a id="check-the-python-package"></a>[Check the Python package](contributing/python.md#check-the-python-package)

## Release procedures

- <a id="13-release-and-publish"></a>**[Prepare a release](contributing/releases.md)**
    - <a id="prepare-a-release"></a>[Prepare a release](contributing/releases.md#prepare-a-release)
    - <a id="create-a-publisher-one-time"></a>[Create a publisher (one time)](contributing/releases.md#create-a-publisher-one-time)
    - <a id="replace-the-placeholders-one-time"></a>[Replace the placeholders (one time)](contributing/releases.md#replace-the-placeholders-one-time)
    - <a id="release-steps"></a>[Release steps](contributing/releases.md#release-steps)
- <a id="publish-to-the-marketplace"></a>**[Publish to the Marketplace](contributing/marketplace.md)**
    - <a id="choose-how-you-will-authenticate"></a>[Choose how you will authenticate](contributing/marketplace.md#choose-how-you-will-authenticate)
    - <a id="method-a-manual-upload-in-the-browser"></a>[Method A: manual upload in the browser](contributing/marketplace.md#method-a-manual-upload-in-the-browser)
    - <a id="method-b-vsce-publish-with-a-personal-access-token"></a>[Method B: `vsce publish` with a Personal Access Token](contributing/marketplace.md#method-b-vsce-publish-with-a-personal-access-token)
    - <a id="rust-packages-for-other-platforms"></a>[Rust packages for other platforms](contributing/marketplace.md#rust-packages-for-other-platforms)
    - <a id="method-c-automated-releases-with-github-actions-and-entra-id"></a>[Method C: automated releases with GitHub Actions and Entra ID](contributing/marketplace.md#method-c-automated-releases-with-github-actions-and-entra-id)
    - <a id="method-d-trusted-publishing-not-available-yet"></a>[Method D: Trusted Publishing (not available yet)](contributing/marketplace.md#method-d-trusted-publishing-not-available-yet)
    - <a id="check-the-release"></a>[Check the release](contributing/marketplace.md#check-the-release)
- <a id="publish-to-pypi"></a>**[Publish to PyPI](contributing/pypi.md)**
    - <a id="set-up-pypi-one-time"></a>[Set up PyPI (one time)](contributing/pypi.md#set-up-pypi-one-time)
    - <a id="rehearse-on-testpypi"></a>[Rehearse on TestPyPI](contributing/pypi.md#rehearse-on-testpypi)
    - <a id="release-to-pypi"></a>[Release to PyPI](contributing/pypi.md#release-to-pypi)
- <a id="release-updates"></a>**[Release updates](contributing/updates.md)**
    - <a id="version-numbers"></a>[Version numbers](contributing/updates.md#version-numbers)
    - <a id="pre-releases"></a>[Pre-releases](contributing/updates.md#pre-releases)
    - <a id="unpublish-or-remove"></a>[Unpublish or remove](contributing/updates.md#unpublish-or-remove)
    - <a id="packaging-and-publishing-problems"></a>[Packaging and publishing problems](contributing/updates.md#packaging-and-publishing-problems)
    - <a id="publishing-sources"></a>[Publishing sources](contributing/updates.md#publishing-sources)

## Look up a term or past result

- <a id="appendix-a-glossary"></a>**[Glossary](glossary.md)**
- <a id="appendix-b-release-records"></a>**[Release records](contributing/records.md)**
    - <a id="verification-of-the-packaging-procedures-october-1-2026"></a>[Verification of the packaging procedures (October 1, 2026)](contributing/records.md#verification-of-the-packaging-procedures-october-1-2026)
    - <a id="1120-december-16-2026"></a>[1.12.0 (December 16, 2026)](contributing/records.md#1120-december-16-2026)
    - <a id="1111-december-15-2026"></a>[1.11.1 (December 15, 2026)](contributing/records.md#1111-december-15-2026)
    - <a id="193-december-10-2026"></a>[1.9.3 (December 10, 2026)](contributing/records.md#193-december-10-2026)
    - <a id="192-december-9-2026"></a>[1.9.2 (December 9, 2026)](contributing/records.md#192-december-9-2026)
    - <a id="191-december-9-2026"></a>[1.9.1 (December 9, 2026)](contributing/records.md#191-december-9-2026)
    - <a id="190-december-9-2026"></a>[1.9.0 (December 9, 2026)](contributing/records.md#190-december-9-2026)
    - <a id="180-december-9-2026"></a>[1.8.0 (December 9, 2026)](contributing/records.md#180-december-9-2026)
    - <a id="170-december-9-2026"></a>[1.7.0 (December 9, 2026)](contributing/records.md#170-december-9-2026)
    - <a id="160-december-9-2026"></a>[1.6.0 (December 9, 2026)](contributing/records.md#160-december-9-2026)
    - <a id="154-december-9-2026"></a>[1.5.4 (December 9, 2026)](contributing/records.md#154-december-9-2026)
    - <a id="153-december-9-2026"></a>[1.5.3 (December 9, 2026)](contributing/records.md#153-december-9-2026)
    - <a id="151-and-152-november-18-2026"></a>[1.5.1 and 1.5.2 (November 18, 2026)](contributing/records.md#151-and-152-november-18-2026)
    - <a id="150-november-18-2026"></a>[1.5.0 (November 18, 2026)](contributing/records.md#150-november-18-2026)
    - <a id="142-october-4-2026"></a>[1.4.2 (October 4, 2026)](contributing/records.md#142-october-4-2026)
    - <a id="141-october-4-2026"></a>[1.4.1 (October 4, 2026)](contributing/records.md#141-october-4-2026)
    - <a id="140-october-3-2026"></a>[1.4.0 (October 3, 2026)](contributing/records.md#140-october-3-2026)
