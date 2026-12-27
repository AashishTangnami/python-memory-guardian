# HTTP requests without a timeout

`io-wait.http-no-timeout` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `maybe-incorrect`

A stalled peer can hold a worker indefinitely when a request has no timeout.

## Reported example

```python
import requests

response = requests.get(url)
```

## Alternative

```python
import requests

response = requests.get(url, timeout=(3, 10))
```

Choose connect and read timeouts for the endpoint and handle `requests.Timeout`. These values do not set a total deadline. Check whether retrying the operation is safe.

## Detection and limits

PMG recognizes `requests.get`, `post`, `put`, `patch`, `delete`, `head`, `options` and `request` through imports. It skips calls with `**kwargs` or a `timeout` keyword, even `timeout=None`. A session method or another HTTP library is outside this rule.

## Configure this rule

Inspect the full diagnostic with `pmg explain io-wait.http-no-timeout`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"io-wait.http-no-timeout": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[io-wait.http-no-timeout] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
