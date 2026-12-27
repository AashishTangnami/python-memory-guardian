# Build and install the extension

Build a `.vsix` to install the extension in VS Code. For the command line, see [the Python package](python.md). To publish them, see [Release and publish](releases.md).

## What you are building

The extension ships as **`.vsix` files** (zip archives that VS Code installs). There are two kinds:

| Package | Contains | Built with | Who it's for |
|---|---|---|---|
| **Universal** | TypeScript client (bundled), Python server, profiler, bundled `pygls` | `npx vsce package` | Everyone. The Python backend works on every OS |
| **Platform-specific** | everything above **plus** the Rust server binary for one OS/CPU | `npx vsce package --target <platform>` | Users who choose the Rust backend |

You can ship the universal package alone. The Rust backend then isn't available, but everything else works; users need Python 3.9+ on the machine where the extension runs. If you also publish platform-specific packages, the Marketplace gives each user the one matching their machine, and uses the universal package as the fallback for every other platform.

Valid platforms: `win32-x64`, `win32-arm64`, `linux-x64`, `linux-arm64`, `linux-armhf`, `alpine-x64`, `alpine-arm64`, `darwin-x64`, `darwin-arm64`. To find your own machine's platform:

```bash
node -p "process.platform + '-' + process.arch"   # e.g. linux-x64, darwin-arm64, win32-x64
```

On Alpine Linux, use `alpine-x64` or `alpine-arm64` instead of `linux-*`.

### Prerequisites for a build

You need these tools only to **build** a package from the source repository. If you already have a `.vsix` file, go to [Install a package](#install-a-package); you then need only VS Code and Python 3.9+.

[Prerequisites](development.md#prerequisites) lists the tools: Node.js 22+, Python 3.9+ and uv, and Rust 1.80+ **only** for platform-specific packages. The VS Code CLI is for command-line installs. Packaging also needs internet access, because it downloads the packages pinned in `requirements.txt` from PyPI. `vsce` needs no global install: it is a dev dependency, so `npx vsce …` works after `npm ci`.

## Build a package

### Universal package

Run these commands from the repository root, the folder containing `package.json`:

```bash
npm ci                     # exact dependency versions from package-lock.json
npx vsce package           # -> python-memory-guardian-<version>.vsix
```

`npm run package` runs the same command. `vsce package` automatically runs the `vscode:prepublish` script first. That script bundles the version-pinned packages from `requirements.txt` into `src/python/libs/`, and bundles the TypeScript client into `dist/extension.js`. A successful run ends with:

```
 DONE  Packaged: python-memory-guardian-<version>.vsix
```

It doesn't matter which Python version you package with. `requirements.txt` pins versions compatible with the oldest supported Python (3.9) and lists every dependency explicitly, so the bundle is consistent and works on 3.9 through 3.14. The `vendor:python` script uses uv with Python 3.9 as its target. Don't replace it with an unpinned install of `pygls`; that can select dependencies incompatible with Python 3.9 and 3.10.

To see exactly what went into the package:

```bash
npx vsce ls --tree
```

The package holds only what the extension loads at runtime and what the Marketplace page shows: `package.json`, `README.md`, `CHANGELOG.md`, `LICENSE`, the icon, `dist/extension.js`, the policy schema, the Python files of `src/python` (the launchers, the `memory_guardian` package with `messages.json`, the profiler) with its bundled packages and their licences, and in a platform-specific package `bin/guardian-server`. `.vscodeignore` is an allow-list: it leaves everything out and names each of these with a `!` line, so a new file in the repository is not packed until it is named there. `tests/packaging/package_test.py` fails on any other file in the VSIX. The guides in `docs/` are not packed; on the Marketplace, the README's links to them point to the repository, which must therefore be public.

The client and its npm dependencies (such as `vscode-languageclient`) are bundled by esbuild into `dist/extension.js`, so `node_modules/` is not packed. If `dist/extension.js` is missing, the extension can't start, so always let `vsce package` run its prepublish step. Generated root-level VSIX and source-archive files are ignored by Git.

### Build and install in one step (macOS, Linux)

For a local development install, run the helper instead:

```bash
node scripts/install-local.js
```

It runs `npm ci`, packages the current manifest version (including the Python vendoring and TypeScript prepublish steps), then runs `code --install-extension <vsix> --force`. It stops if any step fails. Run `node scripts/install-local.js --dry-run` to print the steps without changing anything. Set `PMG_CODE_CLI=code-insiders` if you use VS Code Insiders; the normal `code` CLI must otherwise be on `PATH`. Reload the VS Code window after installation. This installs into the local VS Code profile; use the appropriate remote window or CLI for a remote extension host. On Windows, use the manual steps in this section.

### Optional: a package with the Rust backend for your machine

```bash
npm run build:rust
mkdir -p bin
cp src/rust/target/release/guardian-server bin/        # Windows: copy ...\guardian-server.exe bin\
npx vsce package --target linux-x64                       # use YOUR platform from above
```

The result is `python-memory-guardian-linux-x64-<version>.vsix`. Only install it on a matching machine. A VSIX for a Dev Container must match the **container's** platform. Delete `bin/` before building the universal package again, so the binary doesn't end up in it. To build for other platforms, see [Rust packages for other platforms](marketplace.md#rust-packages-for-other-platforms).

## Install a package

Use this section after building a package, or when someone has given you a `.vsix` file. You do not need Node.js, uv, or Rust just to install an existing package.

**From the VS Code interface:**
1. Open the Extensions view (**Ctrl+Shift+X**, or **Cmd+Shift+X** on macOS).
2. Click the **⋯** menu (*Views and More Actions*), then **Install from VSIX…**. The Command Palette's **Extensions: Install from VSIX…** does the same.
3. Pick the `.vsix` file and reload the window when prompted.

**From the command line:**

```bash
code --install-extension python-memory-guardian-<version>.vsix
```

### Check that it works

1. Open a folder that contains Python files. The repository's `tests/fixtures/static/` folder works well.
2. Open `native_patterns.py`. Warnings should appear within a second.
3. Open **View → Output → Python Memory Guardian**. You should see an `Interpreter profile: {...}` line.
4. Open `tests/fixtures/profiler/holders_workload.py`, run **Python Memory Guardian: Profile Current File**, and choose **precise**. The inline labels should include `held by Service.history`.
5. If you installed a platform-specific package, set `"pythonMemoryGuardian.backend": "rust"` and repeat step 2.

**To test in a clean environment,** without your other extensions or settings:

```bash
code --user-data-dir /tmp/pmg-clean --extensions-dir /tmp/pmg-ext \
     --install-extension python-memory-guardian-<version>.vsix
code --user-data-dir /tmp/pmg-clean --extensions-dir /tmp/pmg-ext tests/fixtures/static
```

On Windows, use folders such as `%TEMP%\pmg-clean` and `%TEMP%\pmg-ext`.

### Install into containers and remote machines

The extension runs where your code runs: in the container, WSL or the SSH host. It must therefore be installed **there**, not just on your laptop.

| Setup | How to install a local `.vsix` there |
|---|---|
| Dev Container / Codespace | Open the container window, then use **Extensions → ⋯ → Install from VSIX…** in that window. Alternatively, run `code --install-extension /path/in/container/file.vsix` in its integrated terminal |
| WSL / Remote-SSH | Same: install from the remote window, or with `code --install-extension` in the remote terminal |
| Plain Docker (editor on host) | Install normally on the host. The extension stays on the host and reaches into the container through [container mode](../guides/containers.md#docker-or-compose-with-vs-code-on-the-host) |

The `.vsix` file has to be reachable from the remote side. Put it inside the project folder, or copy it in (e.g. `docker cp file.vsix <container>:/tmp/`).

`devcontainer.json`'s `"extensions"` list only accepts Marketplace IDs, not `.vsix` paths. Until the extension is on the Marketplace, install the `.vsix` manually as above after the container starts.

For the Rust backend in a container, see the [container notes](../guides/containers.md#dev-containers-and-codespaces).

### Share with your team without the Marketplace

1. Build the packages you need (universal, and one per platform for the Rust backend).
2. Put them where your team can download them: a GitHub Release, a shared drive, or an internal artifact store.
3. Teammates install them as above.

Installs from a `.vsix` **don't auto-update**. Announce new versions, and have teammates install the new file.

### Update or uninstall a local install

```bash
code --install-extension python-memory-guardian-<version>.vsix          # newer version replaces older
code --install-extension python-memory-guardian-<version>.vsix --force  # reinstall the same version
code --uninstall-extension your-publisher-id.python-memory-guardian
code --list-extensions --show-versions | rg python-memory-guardian
```

The ID is `<publisher>.<name>` from `package.json`.
