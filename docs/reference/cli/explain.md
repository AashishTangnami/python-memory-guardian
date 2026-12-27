# pmg explain

Look up the code in brackets at the end of a [check result](check.md). This command needs no source file.

```text
pmg explain [CODE ...]
```

```bash
pmg explain
pmg explain memory-swell
pmg explain heap-inflation io-wait.http-no-timeout
```

- No argument lists the [built-in rules](../../06-rules.md) with short summaries.
- A group such as `memory-swell` lists its members.
- A code prints the full advice, evidence strength, fix safety, suppression syntax and policy example. You can request several codes.
- A `policy.` code points to the [project policy](../../08-project-policy.md#rules-of-your-own) where the project defines its message.

A specific rule may contain placeholders such as `{name}`. Use `pmg check --format full app.py` to see those names filled in from a file.

The command exits with status 0 on success or 2 for an unknown code or group.
