# Reading a whole stored object

`text-inflation.whole-object` · **Info** · [Evidence and fix safety](../../06-rules.md#evidence-strength-and-fix-safety) · `syntactic` / `manual`

A full response body can briefly coexist with a second copy in the decoder or output buffer.

## Reported example

```python
output.write(response["Body"].read())
```

## Alternative

```python
body = response["Body"]
while chunk := body.read(65536):
    output.write(chunk)
```

Use a byte stream that supports sized reads. Keep its cleanup in the owner. If you decode text across chunks, use an incremental decoder.

## Detection and limits

PMG checks `.readall()` except on `self`, and the `response["Body"].read()` pattern used by boto3. Both calls must have no arguments. A sized read stays quiet.

## Configure this rule

Inspect the full diagnostic with `pmg explain text-inflation.whole-object`. To change its [project level](../../08-project-policy.md#levels), add this entry to `.memory-guardian.json`.

```json
{"version": 1, "rules": {"text-inflation.whole-object": "error"}}
```

For an intentional exception, put `# memory-guardian: ignore[text-inflation.whole-object] your reason` on the first line of the finding if your [suppression policy](../../08-project-policy.md#suppression-comments) permits it.
