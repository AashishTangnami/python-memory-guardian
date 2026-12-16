# Python Memory Guardian guides

Choose the guide for the task you are doing. Each topic has one home.

| Goal | Guide |
|---|---|
| Install the `pmg` command and check a folder | [README](../README.md#on-the-command-line), then [check from the command line](08-project-policy.md#check-from-the-command-line) |
| Install and try the extension | [Quick start](01-quickstart.md) |
| Use the report, labels, Compare tab, run summary and settings | [Using the extension](02-using-the-extension.md) |
| Work in a container, WSL, or over SSH | [Container and remote setup](03-container-setup.md) |
| Build, test, debug, or change the source | [Developer setup](04-developer-setup.md) |
| Package a VSIX, install it locally or for a team, or publish to the Marketplace | [Build, install and release](05-build-and-release.md) |
| Look up a warning and its rule | [Rules reference](06-rules.md) |
| Set rule levels for a project, declare rules of your own, and check files in CI | [Project policy](08-project-policy.md) |
| Run the profiler from a terminal, and its options and exit codes | [Profiler command line](reference/cli.md) |
| See a profile without VS Code: a summary on the terminal, or the report in a browser | [`pmg report`](reference/cli.md#see-the-result-without-the-editor-pmg-report) |
| Profile a running service or API, one profile per request | [Service mode](reference/cli.md#service-mode-one-profile-per-call), [in a container](03-container-setup.md#profile-a-service-that-runs-in-a-container) |
| Limit profiling memory and understand budget stops | [Memory guard](memory-guard.md) |
| Read `.pmg/profile.json` from a script | [Profile format](reference/profile-format.md) and [profile schema](pmg-profile.schema.json) |
| Understand how PMG works and how far to trust its numbers | [Technical description](07-technical-design.md) |
| Find where a feature lives in the code (contributors) | [Feature map](feature-map.md) |
| Read `.pmg/summary.json` from a script or agent | [Summary schema](pmg-summary.schema.json) |
