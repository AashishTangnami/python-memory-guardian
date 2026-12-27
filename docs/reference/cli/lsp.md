# pmg lsp

Start the Python Language Server Protocol server over standard input and output. Use this when configuring a client that launches its own server. The [VS Code extension](../../getting-started/vscode.md) bundles its own dependencies.

From the root of a local checkout, install the optional server packages into the interpreter your client uses.

```bash
python -m pip install ".[lsp]"
pmg lsp
```

The server waits for the client's LSP initialization request. Set the executable to `pmg` and the argument list to `["lsp"]`. For a one-off terminal scan use [`pmg check`](check.md).

No additional arguments are accepted. Missing dependencies or extra arguments produce exit status 2. A normal server shutdown returns 0. See [static analysis](../../concepts/static-analysis.md) for the editor lifecycle.
