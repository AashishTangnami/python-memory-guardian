---
title: Home
hide:
  - navigation
  - toc
---

<div class="hero" markdown>

<div markdown>

# Where does your Python program use memory?

Python Memory Guardian (PMG) flags expensive patterns in your editor or terminal. Run a profile to see which lines use time, which objects stay alive and whether a change helps.

[Get started](getting-started/installation.md){ .md-button .md-button--primary }
[Follow the tutorial](tutorial/check.md){ .md-button }

</div>

<figure markdown>

[![Report showing peak process memory and the memory timeline](images/report-overview.png)](guides/report.md)

<figcaption>One pipeline, two implementations. The first holds rows in lists. The second streams them.</figcaption>
</figure>

</div>

## Try PMG in your project

Install from GitHub with Git and Python 3.9 or later. Use the Python environment that runs your application.

```bash
python -m pip install git+https://github.com/AashishTangnami/python-memory-guardian
pmg check .
```

The checker reads Python files without running them. To **execute a script** and open its report, replace `app.py` with a script you trust.

```bash
pmg profile app.py
pmg report --open
```

## What do you want to do?

<div class="grid cards" markdown>

-   [Understand a warning](06-rules.md)

    Look up a diagnostic code, compare examples and check when the alternative is safe.

-   [Profile in VS Code](getting-started/vscode.md)

    Select your interpreter and see measured time and memory beside your code.

-   [Investigate a memory peak](guides/report.md#memory-diagnosis)

    Follow a peak to a line and check which objects remain at the end.

-   [Check changes in CI](guides/ci.md)

    Set project rules and decide which findings should fail a build.

-   [Look up a command](reference/cli/index.md)

    Find flags, defaults, exit codes and examples for each `pmg` command.

-   [Understand the measurements](concepts/accuracy.md)

    Learn what sampling misses and when precise mode is worth its overhead.

</div>

To work on PMG itself, start with the [architecture overview](concepts/overview.md), [feature map](feature-map.md) or [development setup](contributing/development.md).
