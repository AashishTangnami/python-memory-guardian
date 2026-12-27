# Recreating clients inside a loop

`io-wait.client-in-loop` · **Warning** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `structural` / `maybe-incorrect`

Constructing a fresh client for each item can discard connection pools and repeat setup.

## Reported example

```python
import requests

for url in urls:
    with requests.Session() as client:
        consume(client.get(url, timeout=10))
```

## Alternative

```python
import requests

with requests.Session() as client:
    for url in urls:
        consume(client.get(url, timeout=10))
```

Only share clients where cookies, credentials and connection state may be reused. Keep a separate lifetime for each identity. Close the client even when a request fails.

## Detection and limits

PMG checks construction of known clients inside loops. These include SQLAlchemy `create_engine`, boto3 `client` and `resource`, `requests.Session`, `httpx.Client` and `AsyncClient`, `pymongo.MongoClient` and Azure `BlobServiceClient`. A factory outside the loop can hide this work. Whether a client opens a connection immediately depends on the library.

## Configure this rule

Inspect the full diagnostic with `pmg explain io-wait.client-in-loop`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"io-wait.client-in-loop": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[io-wait.client-in-loop] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
