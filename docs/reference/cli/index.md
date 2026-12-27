# Command-line reference

After [installation](../../getting-started/installation.md), use `pmg --version` to check the environment and `pmg --help` to list the available commands. `python -m memory_guardian` accepts the same arguments.

| Command | Purpose | Runs the target program? |
|---|---|---|
| [`pmg check`](check.md) | Scan paths and enforce project policy | No |
| [`pmg explain`](explain.md) | Explain a rule or list a group | No |
| [`pmg profile`](profile.md) | Run a script or module and write a profile | **Yes** |
| [`pmg report`](report.md) | Read a profile or compare it with another | No |
| [`pmg service-path`](service-path.md) | Find the startup hook for a service | No |
| [`pmg lsp`](lsp.md) | Start the Python language server | No |

Use `--help` after `check`, `explain`, `profile` or `report` for their options. An unknown command or a command that cannot start exits with status 2.

## A typical session

```bash
pmg check app.py
pmg explain heap-inflation
pmg profile --memory fast app.py
pmg report --open
```

The first two commands work without a profile. The last command reads `.pmg/profile.json` from the current directory. [Try the tutorial](../../tutorial/check.md) for a complete example.
