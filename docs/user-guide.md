# User guide

New to PMG? [Install the command](getting-started/installation.md) and [follow a warning through to a measured result](tutorial/check.md). For a project of your own, start with [the commands](reference/cli/index.md), [the rule index](06-rules.md) or [your project policy](08-project-policy.md).

<a id="python-memory-guardian-user-guide"></a>
<a id="contents"></a>

## Work in VS Code

- <a id="1-quick-start"></a>**[Your first profile in VS Code](getting-started/vscode.md)**
    - <a id="requirements"></a>[Requirements](getting-started/vscode.md#requirements)
    - <a id="step-1-install"></a>[Step 1: install](getting-started/vscode.md#step-1-install)
    - <a id="step-2-select-the-interpreter"></a>[Step 2: select the interpreter](getting-started/vscode.md#step-2-select-the-interpreter)
    - <a id="step-3-see-static-findings"></a>[Step 3: see static findings](getting-started/vscode.md#step-3-see-static-findings)
    - <a id="step-4-run-a-profile"></a>[Step 4: run a profile](getting-started/vscode.md#step-4-run-a-profile)
- <a id="2-using-the-extension"></a>**[Check and profile a script](guides/vscode.md)**
    - <a id="interpreter-and-backend"></a>[Interpreter and backend](guides/vscode.md#interpreter-and-backend)
    - <a id="static-warnings"></a>[Static warnings](guides/vscode.md#static-warnings)
    - <a id="profile-a-script"></a>[Profile a script](guides/vscode.md#profile-a-script)
- <a id="the-report"></a>**[Read a report](guides/report.md)**
    - <a id="overview"></a>[Overview](guides/report.md#overview)
    - <a id="memory-diagnosis"></a>[Memory diagnosis](guides/report.md#memory-diagnosis)
    - <a id="stack-explorer"></a>[Stack Explorer](guides/report.md#stack-explorer)
    - <a id="compare"></a>[Compare](guides/report.md#compare)
- <a id="inline-labels"></a>**[Read inline labels and warnings](guides/annotations.md)**
    - <a id="how-a-profile-changes-warnings"></a>[How a profile changes warnings](guides/annotations.md#how-a-profile-changes-warnings)
    - <a id="run-summary"></a>[Run summary](guides/annotations.md#run-summary)
- <a id="commands-and-settings"></a>**[VS Code commands and settings](reference/settings.md)**

## Work from a terminal

- <a id="4-profiler-command-line"></a>**[pmg profile](reference/cli/profile.md)**
    - <a id="profiler-options"></a>[Profiler options](reference/cli/profile.md#profiler-options)
    - <a id="script-arguments"></a>[Script arguments](reference/cli/profile.md#script-arguments)
    - <a id="run-a-module--m"></a>[Run a module: `-m`](reference/cli/profile.md#run-a-module--m)
    - <a id="when-the-profile-is-written"></a>[When the profile is written](reference/cli/profile.md#when-the-profile-is-written)
    - <a id="command-line-examples"></a>[Command-line examples](reference/cli/profile.md#command-line-examples)
- <a id="see-the-result-without-the-editor-pmg-report"></a>**[pmg report](reference/cli/report.md)**

## Run in other environments

- <a id="3-containers-and-remote-machines"></a>**[Containers and remote machines](guides/containers.md)**
    - <a id="dev-containers-and-codespaces"></a>[Dev Containers and Codespaces](guides/containers.md#dev-containers-and-codespaces)
    - <a id="docker-or-compose-with-vs-code-on-the-host"></a>[Docker or Compose with VS Code on the host](guides/containers.md#docker-or-compose-with-vs-code-on-the-host)
    - <a id="wsl-and-remote-ssh"></a>[WSL and Remote-SSH](guides/containers.md#wsl-and-remote-ssh)
    - <a id="what-was-tested-with-containers"></a>[What was tested with containers](guides/containers.md#what-was-tested-with-containers)
    - <a id="run-the-profiler-in-a-container-by-hand"></a>[Run the profiler in a container by hand](guides/containers.md#run-the-profiler-in-a-container-by-hand)
- <a id="service-mode-one-profile-per-call"></a>**[Profile a running service](guides/services.md)**
    - <a id="profile-a-service-that-runs-in-a-container"></a>[Profile a service that runs in a container](guides/services.md#profile-a-service-that-runs-in-a-container)

## Get help

- <a id="5-troubleshooting"></a>**[Troubleshooting](troubleshooting.md)**
    - <a id="extension-problems"></a>[Extension problems](troubleshooting.md#extension-problems)
    - <a id="container-problems"></a>[Container problems](troubleshooting.md#container-problems)
