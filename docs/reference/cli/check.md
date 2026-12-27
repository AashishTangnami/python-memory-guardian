# pmg check

The editor shows findings for the files that are open. The check command runs the same analysis on every file of a folder and sets an exit status, for a terminal, a CI job or a pre-commit hook. It runs on Python 3.9 or later with the standard library.

## Get the command

[Install PMG](../../getting-started/installation.md) in your project environment so the interpreter probes match your program.

```bash
pmg check --fail-on warning app
```

This checks the `app` folder and fails on warnings or errors. It prints lower levels as well.

You can also run the command without an install. `src/python/pmg_check.py` is the same command as `pmg check`: it takes the same options and gives the same output and exit status. Keep the file beside the `memory_guardian` folder, which holds the command with the rules, the messages and the interpreter probe. You get both from a clone of the repository, where nothing has to be built, or from the `src/python` folder inside the folder of the installed extension.

```bash
python path/to/src/python/pmg_check.py
```

## Run it

```
pmg check [--policy FILE] [--fail-on LEVEL] [--format concise|full|json] [--exclude GLOB ...] [PATH ...]
```

Without arguments it checks the Python files in the current folder and below. It prints one line per finding, with the rule code last in brackets, and ends with one line that states the result:

```
app/db.py:2:16: warning: load() › `cur` — fetchall() loads all remaining result rows at once; iterate the cursor or use fetchmany()  [heap-inflation]
app/jobs.py:5:12: error: export() — Project policy `subprocess-timeout`: subprocess.run() must pass `timeout=`.  [policy.subprocess-timeout]
Each line is a summary. --format full prints the whole message of each finding; pmg explain CODE explains one rule.
Files checked: 2. Findings: error 1, warning 1. Result: fail, 1 at or above error.
```

The findings go to standard output. Problems (a file that cannot be analysed, a policy entry that cannot be used), the line about summaries and the result line go to standard error.

Each line is a summary: the function and the name that the finding is about, the pattern, and the usual fix after the semicolon. It is the same text on every Python. The editor shows a longer message for the same finding, with the cost, the conditions of the fix and the alternatives. To read it:

```
pmg explain heap-inflation      # the whole message of one rule, how to silence it, how to change its level
pmg explain memory-swell        # the rules of one group
pmg explain                     # every rule with its summary
pmg check --format full         # the whole message on the line of each finding
```

`pmg explain` exists only in the Python package; with `pmg_check.py`, use `--format full`.

| Option | Effect |
|---|---|
| `PATH` | a Python file, or a folder searched for `*.py` files; the default is the current folder. In a folder search, folders whose name starts with `.`, and `node_modules`, `venv` and `__pycache__`, are skipped. A file that you name is analysed whatever its name, and a file named twice is analysed once |
| `--policy FILE` | use this policy for every file. Without it, each file uses the nearest `.memory-guardian.json` above it |
| `--exclude GLOB` | leave out files and folders that match, relative to the `PATH` they were found under; a file named as a `PATH` is matched relative to the current folder. Repeat it for several patterns. The policy's [`exclude`](../../08-project-policy.md#leave-files-out-of-the-check) list applies too, and the result line then says how many files it left out |
| `--fail-on LEVEL` | the lowest level that fails the run: `hint`, `info`, `warning` or `error` (default `error`). Findings below it are printed and do not fail the run |
| `--format` | `concise` (default): `path:line:column: level: summary  [code]`. `full`: `path:line:column: level code message`, with the whole message of the editor on the one line; this was the only text format before 1.11.0, and `text` is still accepted as its name. `json`: a list of objects with `path`, `line`, `column`, `end_line`, `end_column`, `level`, `code`, `summary` and `message`. Lines and columns start at 1, and columns count characters. For a rule that your policy declares, the summary and the message are the same text |

A script should read `--format json`. The two text formats are for people; their wording can change with a release.

| Exit status | Result line | Meaning |
|---|---|---|
| 0 | `Result: pass` | no finding at or above `--fail-on` |
| 1 | `Result: fail` | at least one finding at or above `--fail-on` |
| 2 | `Result: not complete` | a policy file has a problem or cannot be read, a path does not exist, a folder cannot be listed, or a file could not be read or analysed. Each problem is printed. The other files are still analysed and printed |

A policy problem fails the run so that a typing error in the policy cannot let a CI job pass. For the same reason an empty `--policy` value, such as an unset variable in a CI script, is an error and not a request for the nearest file.
