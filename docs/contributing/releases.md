# Release checklist

> ⚠️ **Publishing authentication is changing.**
> Microsoft retires *global* Azure DevOps Personal Access Tokens (PATs) on **December 1, 2026**. Global PATs are the only PATs that can publish to the Marketplace. After that date, `vsce publish` with a PAT stops working.
> [Choose how you will authenticate](marketplace.md#choose-how-you-will-authenticate) lists the methods that keep working. Check the [official publishing page](https://code.visualstudio.com/api/working-with-extensions/publishing-extension) for updates, since this area is moving.

## Prepare a release

### Create a publisher (one time)

A publisher is your identity on the Marketplace. Every extension belongs to one.

1. Sign in with a Microsoft account at **https://marketplace.visualstudio.com/manage**.
2. Click **Create publisher**.
3. Fill in:
   - **ID:** lowercase and unique, for example `acme-tools`. It appears in the extension's URL and **can never be changed**.
   - **Name:** the display name shown on your listing; also unique.
4. Click **Create**.

### Replace the placeholders (one time)

The published extension ID is `<publisher>.python-memory-guardian`. The manifest's publisher ID is still a placeholder and must match a publisher you control before a real release.

| File | Change |
|---|---|
| `package.json` → `publisher` | `your-publisher-id` → your publisher **ID** |
| `package.json` → `repository`, `bugs`, `homepage` | Confirm the URLs still match the configured Git remote. |
| `LICENSE` | Done: it names Aashish Tangnami, as `authors` in `pyproject.toml` does; keep the two the same. To change the license, update `license` in `package.json` and in `pyproject.toml` to match. The pip package holds this file, and the [upload workflow](pypi.md) stops if the placeholder `<copyright holder>` comes back |
| `examples/containerized-app/.devcontainer/devcontainer.json` | `your-publisher-id.python-memory-guardian` → `<your ID>.python-memory-guardian` |
| `README.md` | the same extension ID wherever it appears |

Find any you missed:

```bash
rg -n --hidden --no-ignore -g '!**/.git/**' -g '!node_modules/**' -g '!src/rust/target/**' 'your-publisher-id|your-org|<copyright holder>' .
```

### Release steps

1. **Set the version** in all four places, higher than the published version: `package.json` and `package-lock.json`, `src/rust/Cargo.toml` (the Rust server reports it at initialization; `Cargo.lock` follows on the next build), and `__version__` in `src/python/memory_guardian/__init__.py` (the Python server reports it, and the [pip package](python.md) takes its version from it). Finalize its `CHANGELOG.md` section, which the Marketplace shows.
2. **Build and test:**

   ```bash
   npm ci
   npm run build:rust
   npm test
   PMG_REQUIRE_RUST=1 npm run test:parity
   ```

   Rust is needed to verify both static-analysis backends. If you only distribute the Python backend, the Rust build is optional, but `npm run test:parity` will otherwise skip the Rust comparison. If you changed `requirements.txt`, also run `npm run vendor:python && npm run test:parity` on Python 3.9 (`PMG_PYTHON=/path/to/python3.9`).
3. **Audit dependencies.** Review both `npm audit` and `npm audit --omit=dev`. The full audit includes the development-only VSIX packaging tool; the production-only audit checks the Node dependency tree shipped with the extension. Do not treat a production-only clean result as a fix for a vulnerable build tool.

   Do not run `npm audit fix --force`: it downgrades `@typescript-eslint/parser` to a release that does not support the project's eslint, and `npm ci` then fails. `package.json` has an `overrides` block that gives `@vscode/vsce` and `@typescript-eslint/typescript-estree` `minimatch` 11.0.8 or later, because both ask for the 10.x line, which has no fix for [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249). Remove an entry once that package asks for a fixed `minimatch` itself. After any change to the block, compare `npx vsce ls` before and after: the packager uses `minimatch` to apply `.vscodeignore`.
4. **Build the packages**: the universal VSIX, and platform VSIXs if you distribute the Rust backend.
5. **Check the packages.** For the pip package, run `npm run test:wheel` ([Check it](python.md#check-the-python-package)). For the VSIX, run `npx vsce ls --tree`, then `python tests/packaging/package_test.py path/to/package.vsix` with the oldest and the current supported Python; it checks runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Install the VSIX in a clean VS Code profile and repeat [Check that it works](extension.md#check-that-it-works).
6. **Run the checklist below**, then publish: the VSIX to the [Marketplace](marketplace.md), and the pip package to [PyPI](pypi.md) with the tag of the version.

| Check | How |
|---|---|
| Version is new | `version` in `package.json` must be higher than anything already published, on the Marketplace and on PyPI. A number can never be reused, even after you delete that version |
| `CHANGELOG.md` updated | it's shown on the Marketplace page |
| Name is free | search the Marketplace for "Python Memory Guardian". Both `name` and `displayName` must be unique Marketplace-wide |
| Icon is a PNG | `images/icon.png` (256×256 is included). SVG icons are rejected |
| README images | must be `https://` URLs, and not SVG (except trusted badge providers). The README has badges from `img.shields.io`, a trusted provider, and PNG screenshots from `docs/images/`, whose relative paths `vsce` writes as addresses in the repository |
| At most 30 `keywords` | more fails with "exceeded the number of allowed tags of 30" |
| No packaging warnings | `npx vsce package` should print `DONE` with no `WARNING` lines |
| VS Code API compatibility | keep `@types/vscode` pinned to the minimum `engines.vscode` version; `vsce package` checks this match |
