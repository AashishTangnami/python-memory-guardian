# Project policy

A project policy is a file in your repository that changes how the static analysis treats your code. With it you can set the level of a rule, control suppression comments, teach the analysis two kinds of names from your own code, and declare rules of your own. The same file applies in the editor for everyone who opens the repository, and on the command line for a CI job.

## Start in three steps

1. Create a file named `.memory-guardian.json` in the top folder of your repository.
2. In the empty file, press Ctrl+Space and choose **Starter policy**. Or paste this:

   ```json
   {
     "version": 1,
     "rules": {
       "heap-inflation": "error"
     },
     "suppression": {
       "require_reason": true
     }
   }
   ```

3. Save the file. The Python files that are open show their findings under the policy at once: a `fetchall()` finding is now an error, and a `# memory-guardian: ignore` comment needs a reason after it.

That is a complete policy. To check every file of the project, in a terminal or in a CI job, run the [check command](#check-from-the-command-line).

If an entry is wrong, the editor underlines it while you type, and a warning message names each entry that the analysis could not use. The other entries still apply.

## The file

Every key is optional, and a repository without the file behaves as before. A file that uses every key:

```json
{
  "version": 1,
  "rules": {
    "heap-inflation": "error",
    "memory-swell": "info",
    "memory-swell.list-once": "off"
  },
  "suppression": {
    "require_reason": true,
    "forbid": ["heap-inflation"]
  },
  "names": {
    "blocking_calls": ["mycorp.http.fetch_page"],
    "unbounded_queues": ["mycorp.queues.WorkQueue"]
  },
  "disallowed_calls": [
    {"id": "no-fetch-all", "call": "mycorp.db.fetch_all", "message": "Use mycorp.db.iter_rows().", "level": "error"}
  ],
  "required_arguments": [
    {"id": "subprocess-timeout", "call": "subprocess.run", "arguments": ["timeout"], "level": "error"}
  ]
}
```

The editor checks the file against a schema while you type, offers completion for its keys and rule codes, and marks a rule code that does not exist. The file may have a `"$schema"` key; the analysis does not read it.

| Key | Purpose | Section |
|---|---|---|
| `rules` | set the level of a rule or a group of rules, or turn it off | [Levels](#levels) |
| `suppression` | require a reason in `ignore` comments, or forbid them for some rules | [Suppression comments](#suppression-comments) |
| `names` | add your own blocking functions and queue classes to two built-in rules | [Names from your code](#names-from-your-code) |
| `disallowed_calls`, `required_arguments` | declare rules of your own for calls | [Rules of your own](#rules-of-your-own) |
| `exclude` | files that the check command leaves out | [Leave files out of the check](#leave-files-out-of-the-check) |

## Which file applies

A policy applies to the Python files in its folder and below. When several policy files are above a Python file, the nearest one applies, and the others are not merged into it. A file with no policy above it gets the built-in behaviour.

The editor reads every `.memory-guardian.json` in the workspace folders and in the folders above them, so a policy at the top of a repository applies when you open one of its subfolders. It skips files inside `node_modules` and files larger than 1 MB. It restarts the language server when a policy file is created, changed, deleted, renamed or moved; several changes in a row give one restart. Five seconds after it starts, it also reads the files once more, so a change that came before the editor's file watcher was running is not lost.

The search below the workspace folders stops at 200 files or after 5 seconds; the output channel **Python Memory Guardian** says so when that happens. Policy files in the workspace folders themselves and above them are read without the search.

## Levels

`rules` maps a rule code or a rule group to a level.

| Level | Effect |
|---|---|
| `off` | the rule reports nothing |
| `hint`, `info`, `warning`, `error` | the finding is reported at this severity |

A group is the part of a code before its first dot: `memory-swell` names every `memory-swell.*` rule. An exact code wins over its group. A rule that the policy does not name keeps its [default level](06-rules.md#rules).

A level that the policy sets is not changed by a profile. Without a policy, a profile [raises hot lines and lowers cold ones](02-using-the-extension.md#how-a-profile-changes-warnings); a finding whose level comes from the policy keeps that level, and still shows the measured evidence in its message.

## Suppression comments

A suppression comment can name the rules it silences and give a reason:

```python
rows = cur.fetchall()  # memory-guardian: ignore[heap-inflation] the table has 20 rows
```

- `# memory-guardian: ignore` with no brackets silences every finding that starts on the line.
- `ignore[code, group]` silences only the named codes or groups.
- The text after `ignore` or after `]` is the reason.

The policy can restrict these comments:

| Key | Effect |
|---|---|
| `suppression.require_reason` | `true`: a comment with no reason silences nothing |
| `suppression.forbid` | codes or groups that a comment cannot silence |

When the policy rejects a comment, the finding is reported and its message ends with the cause: `Not suppressed: the project policy requires a reason after `ignore`.` or `Not suppressed: the project policy does not allow this rule to be ignored.`

## Names from your code

Two rules recognize calls by name. `names` adds your own names to them:

| Key | Rule | Add |
|---|---|---|
| `blocking_calls` | [`single-thread-stall.async-blocking`](06-rules.md#rules) | functions that block and must not be called inside `async def` |
| `unbounded_queues` | [`memory-swell.unbounded-queue`](06-rules.md#rules) | queue classes whose `maxsize` argument is unlimited when omitted or `0` |

Write each name in full, as the module path and the name: `mycorp.http.fetch_page`. The analysis resolves import aliases in each file, so `from mycorp.http import fetch_page as fp` followed by `fp(url)` matches.

## Rules of your own

`disallowed_calls` reports every call of a function. `required_arguments` reports a call that does not pass the named keyword arguments.

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | lowercase letters, digits and hyphens; unique in the file. The finding's code is `policy.<id>` |
| `call` | yes | the full name of the function, such as `subprocess.run` |
| `arguments` | yes, for `required_arguments` | keyword arguments that the call must pass |
| `message` | no | your text for the finding. Without it the finding says that the call is not allowed, or names the missing arguments |
| `level` | no | default `warning` |

A finding of your own rule reads `Project policy `subprocess-timeout`: subprocess.run() must pass `timeout=`.` Its code belongs to the group `policy`, so `rules`, `suppression.forbid` and `ignore[...]` can name `policy` or `policy.<id>`.

What these rules can and cannot see:

- They match the name after import aliases are resolved, in one file. `import subprocess as sp` then `sp.run(cmd)` matches `subprocess.run`.
- A method call on an object does not match: `runner.run(cmd)` is not `subprocess.run`, because the analysis does not know the type of `runner`.
- A name that the file binds locally (a parameter or variable named `subprocess`) does not match.
- Some checks are built in and need no rule of your own. For example, `io-wait.http-no-timeout` already reports a `requests` call without `timeout=`; see the [rules reference](06-rules.md#performance-and-data-engineering-rules).
- `required_arguments` counts keyword arguments only. An argument passed by position counts as missing, and a call with `**options` is not reported because the analysis cannot see what it passes.

## Leave files out of the check

`exclude` is a list of glob patterns. The [check command](#check-from-the-command-line) leaves out a file when a pattern matches its path relative to the folder of the policy file, or the name of any folder or file in that path:

```json
{
  "exclude": ["tests", "*_test.py", "integrations/{{*"]
}
```

| Pattern | Leaves out |
|---|---|
| `tests` | every folder named `tests`, at any depth |
| `*_test.py` | every file whose name ends in `_test.py` |
| `integrations/{{*` | the folders in `integrations` whose name starts with `{{`, such as a cookiecutter template, which is not Python until it is rendered |

Use `/` in patterns, also on Windows. `*` matches any characters, `/` included. Case follows the platform: Windows ignores it. The editor still analyses a file that you open; `exclude` applies only to the check command. The command option `--exclude` does the same for one run.

## Problems in the policy file

An entry that the analysis cannot use is ignored, and the rest of the file still applies. The editor shows one warning message per policy file that lists each problem, for example ``Python Memory Guardian policy .memory-guardian.json: `rules`: unknown rule or group `heap-inflaton` ``. A file that is not valid JSON is ignored as a whole.

## Check from the command line

The editor shows findings for the files that are open. `pmg_check.py` runs the same analysis on every file of a folder and sets an exit status, for a terminal, a CI job or a pre-commit hook.

### Get the command

The command is the file `src/python/pmg_check.py` with the files beside it (`probe.py`, `_vendor.py`, `messages.json` and the `rules` folder). It needs Python 3.9 or later and no package. Get it in one of two ways:

- Clone or download [the repository](https://github.com/AashishTangnami/python-memory-guardian). Nothing has to be built or installed.
- Use the copy in the installed extension: the `src/python` folder inside the extension's folder.

### Run it

```
python path/to/src/python/pmg_check.py
```

Without arguments it checks the Python files in the current folder and below. It prints one line per finding and ends with one line that states the result:

```
app/db.py:2:16: warning heap-inflation load() › `cur` — ⚠️ Heap Inflation candidate (CPython 3.13.0): fetchall() materializes the remaining result rows at once. [...]
app/jobs.py:5:12: error policy.subprocess-timeout export() — Project policy `subprocess-timeout`: subprocess.run() must pass `timeout=`.
Files checked: 2. Findings: error 1, warning 1. Result: fail, 1 at or above error.
```

(The first message is shortened here; the command prints the whole text on one line.)

The findings go to standard output. Problems (a file that cannot be analysed, a policy entry that cannot be used) and the result line go to standard error.

```
python path/to/src/python/pmg_check.py [--policy FILE] [--fail-on LEVEL] [--format text|json] [--exclude GLOB ...] [PATH ...]
```

| Option | Effect |
|---|---|
| `PATH` | a Python file, or a folder searched for `*.py` files; the default is the current folder. In a folder search, folders whose name starts with `.`, and `node_modules`, `venv` and `__pycache__`, are skipped. A file that you name is analysed whatever its name, and a file named twice is analysed once |
| `--policy FILE` | use this policy for every file. Without it, each file uses the nearest `.memory-guardian.json` above it |
| `--exclude GLOB` | leave out files and folders that match, relative to the `PATH` they were found under; a file named as a `PATH` is matched relative to the current folder. Repeat it for several patterns. The policy's [`exclude`](#leave-files-out-of-the-check) list applies too, and the result line then says how many files it left out |
| `--fail-on LEVEL` | the lowest level that fails the run: `hint`, `info`, `warning` or `error` (default `error`). Findings below it are printed and do not fail the run |
| `--format` | `text` (default): one line per finding, `path:line:column: level code message`. `json`: a list of objects with `path`, `line`, `column`, `end_line`, `end_column`, `level`, `code` and `message`. Lines and columns start at 1, and columns count characters |

| Exit status | Result line | Meaning |
|---|---|---|
| 0 | `Result: pass` | no finding at or above `--fail-on` |
| 1 | `Result: fail` | at least one finding at or above `--fail-on` |
| 2 | `Result: not complete` | a policy file has a problem or cannot be read, a path does not exist, a folder cannot be listed, or a file could not be read or analysed. Each problem is printed. The other files are still analysed and printed |

A policy problem fails the run so that a typing error in the policy cannot let a CI job pass. For the same reason an empty `--policy` value, such as an unset variable in a CI script, is an error and not a request for the nearest file.

The numbers that some messages quote (object sizes, the Python version) come from the Python that runs the command.

### In a CI job

A GitHub Actions job that fails on a finding at the level `error`. The second checkout puts the command in a folder whose name starts with a dot, so the check skips the command's own source:

```yaml
steps:
  - uses: actions/checkout@v4
  - uses: actions/checkout@v4
    with:
      repository: AashishTangnami/python-memory-guardian
      path: .memory-guardian-tool
      # ref: a release tag, so that a new release does not change the result of your job
  - uses: actions/setup-python@v5
    with:
      python-version: "3.12"
  - run: python .memory-guardian-tool/src/python/pmg_check.py
```

### As a pre-commit hook

[pre-commit](https://pre-commit.com) passes the changed Python files as paths:

```yaml
repos:
  - repo: local
    hooks:
      - id: python-memory-guardian
        name: Python Memory Guardian
        entry: python path/to/src/python/pmg_check.py
        language: system
        types: [python]
```

## Limits

- The analysis reads one file at a time. A policy cannot express a rule about how two files use each other.
- Rules of your own match calls by name only. They cannot check the value of an argument or the type of an object.
- Calls in parameter annotations, in annotated assignments, in decorators and in default values are checked. Calls in a return annotation are not.
- A suppression comment is matched on the line where the finding starts. The marker text inside a string literal on that line also counts.
- A file with an expression nested deeper than about 400 levels is not analysed. Only generated code reaches that depth, for example one expression that chains hundreds of `+` operators or method calls. The editor shows no findings for such a file; the check command reports it and exits with status 2.
- The command line uses the Python server. The Rust server applies the same policy in the editor. The two servers are tested against each other, and three known differences remain, all rare: the Rust server does not see the call in a statement that starts with `type(x).` and assigns (its parser reads it as a type alias), identifiers written with compatibility characters such as full-width letters match only in the Python server, and a policy file with a number beyond the floating-point range or more than 127 levels of nesting is read differently.
- The editor matches a Python file to a policy folder by comparing their addresses as text. A file opened through a path that is spelled differently from the folder (a symbolic link, or other letter case on a case-insensitive disk) is not matched.
