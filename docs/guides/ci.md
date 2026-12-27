# Run checks in CI

A GitHub Actions job that fails on a finding at the level `error`:

```yaml
steps:
  - uses: actions/checkout@v4
  - uses: actions/setup-python@v5
    with:
      python-version: "3.12"
  - run: pip install git+https://github.com/AashishTangnami/python-memory-guardian   # add @<commit>, so that a later change does not alter the result of your job
  - run: pmg check
```

To use a checkout of the tool and no install, put it in a folder whose name starts with a dot, so that the check skips the tool's own source, and run `python .memory-guardian-tool/src/python/pmg_check.py`:

```yaml
  - uses: actions/checkout@v4
    with:
      repository: AashishTangnami/python-memory-guardian
      path: .memory-guardian-tool
```

## As a pre-commit hook

[pre-commit](https://pre-commit.com) passes the changed Python files as paths. The repository has a hook, `pmg-check`. pre-commit installs the Python package into an environment of its own and runs `pmg check`:

```yaml
repos:
  - repo: https://github.com/AashishTangnami/python-memory-guardian
    rev: <a tag or a commit that has .pre-commit-hooks.yaml>
    hooks:
      - id: pmg-check
        # args: [--fail-on, warning]    # the default fails on a finding at the level error
```

Each file is checked under the nearest `.memory-guardian.json`, and the policy's `exclude` list applies. With a checkout of your own instead, use a local hook:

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
