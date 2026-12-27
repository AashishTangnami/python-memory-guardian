# Enforce a rule in CI

Suppose your team wants to review every new one-use list. First try the policy on the same example, without changing the policy of the rest of the repository.

## Set one rule to error

Save the following JSON as `tutorial-policy.json` beside `generators.py`.

```json
{
  "version": 1,
  "rules": {
    "memory-swell.list-once": "error"
  }
}
```

```bash
pmg check --policy tutorial-policy.json generators.py
```

Expect the default check to fail with exit status **1**. The file deliberately contains the eager example. The runtime choice of `--mode streaming` has no effect on a static check. Exit status **2** indicates an incomplete check, such as a policy error.

## Apply it to a project

In your own project, merge the rule into the nearest `.memory-guardian.json` for your application. Run `pmg check` on that folder. The editor and CI can now use the same rule level.

Review the [suppression policy](../08-project-policy.md#suppression-comments) before you silence a finding. A snapshot can be important when an input changes during iteration.

Continue with [CI and pre-commit](../guides/ci.md), or [try the workloads](../examples/generators.md) with your own input size.
