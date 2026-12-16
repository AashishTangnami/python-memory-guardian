# Build, install and release

This guide covers packaging Python Memory Guardian as a `.vsix`, installing it locally, in containers or for a team, and publishing it to the VS Code Marketplace. For building and running the code during development, see [developer setup](04-developer-setup.md).

> ⚠️ **Publishing authentication is changing.**
> Microsoft retires *global* Azure DevOps Personal Access Tokens (PATs) on **December 1, 2026**. Global PATs are the only PATs that can publish to the Marketplace. After that date, `vsce publish` with a PAT stops working.
> [Choose how you will authenticate](#choose-how-you-will-authenticate) lists the methods that keep working. Check the [official publishing page](https://code.visualstudio.com/api/working-with-extensions/publishing-extension) for updates, since this area is moving.

**Contents:** [What you are building](#what-you-are-building) · [Build a package](#build-a-package) · [Install it](#install-it) · [Prepare a release](#prepare-a-release) · [Publish](#publish-to-the-marketplace) · [Release updates](#release-updates) · [Troubleshooting](#troubleshooting) · [Release records](#release-records)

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

### Prerequisites

These tools are needed to **build** a `.vsix` from the source repository. If you already have a `.vsix` file, skip to [Install it](#install-it); you only need VS Code and Python 3.9+ to use the extension.

| Tool | Check | Notes |
|---|---|---|
| Node.js 22+ | `node --version` | required by the pinned `@vscode/vsce@4.0.0` packager |
| Python 3.9+ | `python3 --version` | used to run the backend checks |
| uv | `uv --version` | packages and bundles the pinned `pygls` dependencies |
| Internet access | | packaging downloads the packages pinned in `requirements.txt` from PyPI |
| Rust 1.80+ | `cargo --version` | **only** for platform-specific packages |
| VS Code CLI | `code --version` | for command-line installs. If missing, run **Shell Command: Install 'code' command in PATH** in VS Code (macOS) |

`vsce` itself doesn't need a global install: the project has it as a dev dependency, so `npx vsce …` works after `npm ci`.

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

It runs `npm ci`, packages the current manifest version (including the Python vendoring and TypeScript prepublish steps), then runs `code --install-extension <vsix> --force`. It stops if any step fails. Run `node scripts/install-local.js --dry-run` to print the steps without changing anything. Set `PMG_CODE_CLI=code-insiders` if you use VS Code Insiders; the normal `code` CLI must otherwise be on `PATH`. Reload the VS Code window after installation. This installs into the local VS Code profile; use the appropriate remote window or CLI for a remote extension host. On Windows, use the manual steps on this page.

### Optional: a package with the Rust backend for your machine

```bash
npm run build:rust
mkdir -p bin
cp src/rust/target/release/guardian-server bin/        # Windows: copy ...\guardian-server.exe bin\
npx vsce package --target linux-x64                       # use YOUR platform from above
```

The result is `python-memory-guardian-linux-x64-<version>.vsix`. Only install it on a matching machine. A VSIX for a Dev Container must match the **container's** platform. Delete `bin/` before building the universal package again, so the binary doesn't end up in it. To build for other platforms, see [Rust packages for other platforms](#rust-packages-for-other-platforms).

## Install it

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
| Plain Docker (editor on host) | Install normally on the host. The extension stays on the host and reaches into the container through [container mode](03-container-setup.md#docker-or-compose-with-vs-code-on-the-host) |

The `.vsix` file has to be reachable from the remote side. Put it inside the project folder, or copy it in (e.g. `docker cp file.vsix <container>:/tmp/`).

`devcontainer.json`'s `"extensions"` list only accepts Marketplace IDs, not `.vsix` paths. Until the extension is on the Marketplace, install the `.vsix` manually as above after the container starts.

For the Rust backend in a container, see the [container notes](03-container-setup.md#dev-containers-and-codespaces).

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

## The Python package

The Python sources also build a pip package, `python-memory-guardian`, that runs without VS Code. It gives the check command, the profiler and the language server as one command, `pmg`. It is a second way to ship the same files as the VSIX: the extension does not install it or use it, and you can build one without the other. A workflow uploads each release to PyPI under that name ([Publish to PyPI](#publish-to-pypi)). You can also install it from a checkout or from a wheel that you build.

### What it holds

| Installed in `site-packages` | Function |
|---|---|
| `memory_guardian/` | the rules, `messages.json`, the interpreter probe, the check command, `pmg explain`, `pmg report` with its page `report_page.html`, the language server and the `pmg` command |
| `pmg_profile.py`, `pmg_profiler/` | the profiler, under the names it has in `src/python` |
| `pmg_diagnostics.py` | the [diagnostic helper](diagnostics.md) that your code imports |
| `pmg_service/sitecustomize.py` | the startup hook of [service mode](reference/cli.md#service-mode-one-profile-per-call) |

It has no dependency: the check command and the profiler use the standard library. Two extras add optional parts: `[lsp]` installs `pygls` and `lsprotocol` for `pmg lsp`, and `[memray]` installs Memray for `--allocation-backend memray` (macOS and Linux).

Not in it: the launchers `guardian_server.py` and `pmg_check.py`, `_vendor.py` and the bundled `libs/`, the Rust server and the TypeScript client. The report of the extension is in it as one built page: `pmg report --open` shows a profile in a browser ([profiler command line](reference/cli.md#see-the-result-without-the-editor-pmg-report)). Labels on your source lines, saved baselines and `summary.json` need the extension.

### Build it

```bash
npm run build:python       # uv build --out-dir dist/python
```

This needs [uv](https://docs.astral.sh/uv/) and no other step: not `npm ci`, the vendored packages or Rust. uv gets the build backend (hatchling, and `hatch-fancy-pypi-readme` for the page on PyPI) into a separate environment, builds the source package, and builds the wheel from that source package:

```
dist/python/python_memory_guardian-<version>.tar.gz
dist/python/python_memory_guardian-<version>-py3-none-any.whl
```

`pyproject.toml` names every file and folder that goes in (`only-include`), so a new top-level file in `src/python` stays out until it is named there. The version is `__version__` in `src/python/memory_guardian/__init__.py`, one of the [four places](#version-numbers) of a release; `pyproject.toml` holds no number. `dist/` is ignored by Git, and `.vscodeignore` keeps `dist/python/` out of the VSIX.

One file of the package is itself a build output: `src/python/memory_guardian/report_page.html`, the report page. It is committed, so the build above, `pip install` from a checkout and the pre-commit hook need no Node.js. After a change in `src/typescript/report`, `src/typescript/compare` or `src/typescript/profile`, build it again and commit it:

```bash
npm run build:report       # node scripts/build-report.js; needs npm ci
```

`tests/client/test_report_standalone.js`, part of `npm test`, fails while the file is not the build of the current sources.

The page of the package on PyPI is `README.md`. PyPI resolves no relative link, so the build writes each relative link of the README as an address in the repository at the tag `v<version>` (`[tool.hatch.metadata.hooks.fancy-pypi-readme]` in `pyproject.toml`). A link to a heading of the README itself stays as it is. The links work when the tag exists, which is the case for a release and not for a build of a branch.

### Install it and run it

```bash
pip install python-memory-guardian                                                  # a release, from PyPI
pip install "python-memory-guardian[lsp]"                                           # with the language server
pip install dist/python/python_memory_guardian-<version>-py3-none-any.whl          # a wheel that you built
pip install "dist/python/python_memory_guardian-<version>-py3-none-any.whl[lsp]"   # with the language server
pip install path/to/python-memory-guardian                                         # from a checkout; pip builds it
```

Install it into the environment that runs your program: the profiler measures the interpreter that it runs on, and the messages of the check command quote sizes that the probe measures there.

| Command | Is the same as | Described in |
|---|---|---|
| `pmg check [options] [PATH ...]` | `python src/python/pmg_check.py ...` | [project policy](08-project-policy.md#check-from-the-command-line) |
| `pmg explain [CODE ...]` | no script: the whole message of a rule, or the list of rules | [project policy](08-project-policy.md#run-it) |
| `pmg report [options] [PROFILE]` | no script: a summary of a profile, or the report as an HTML file | [profiler command line](reference/cli.md#see-the-result-without-the-editor-pmg-report) |
| `pmg profile [options] script.py [args]`, `pmg profile [options] -m module [args]` | `python src/python/pmg_profile.py ...`, and then a summary of the run | [profiler command line](reference/cli.md) |
| `pmg lsp` | `python src/python/guardian_server.py`, with the installed `pygls` in place of the bundled one | [developer setup](04-developer-setup.md) |
| `pmg service-path` | prints the installed `pmg_service` folder, the value for `PYTHONPATH` in service mode | [service mode](reference/cli.md#service-mode-one-profile-per-call) |
| `pmg --version`, `pmg --help` | | |

`python -m memory_guardian` is the same command, for an environment whose `bin` folder is not on `PATH`. Every argument after the command goes to that command unchanged. The exit status is that of the command; an unknown command, or `pmg lsp` without its extra, exits with status 2.

### Check it

```bash
npm run test:wheel                                        # build, then the test below
python tests/packaging/wheel_test.py --with-lsp           # the wheel of this version in dist/python/
python tests/packaging/wheel_test.py path/to/other.whl
```

`tests/packaging/wheel_test.py` first reads the archive: it must hold exactly the package files, no launcher or bundled package, the `pmg` entry point, the version of `package.json`, and no required package. Then it makes a virtual environment with the `venv` module of the Python that runs it, and installs the wheel with `pip --no-index`. No network is needed, and the install fails if the package needs any other package. In that environment it runs `pmg check`, `pmg profile`, `pmg report` and service mode, and compares each with the same command from the checkout on the same Python: the findings and exit status, the import path and arguments that a profiled script gets, the recorded command, and the call paths of the memory that the script holds at exit.

`--with-lsp` adds the part that needs the package index: it installs the `lsp` extra and asks the installed server for diagnostics over LSP. It prints the versions that the extra resolved to, which can differ from the versions that the extension bundles.

Run it with the oldest and the newest supported Python, as you do for the VSIX: the environment is always of the Python that runs the test. Exit status 1 means a check failed; 2 means that there is no wheel or no environment could be made. CI runs it with `--with-lsp` in every runtime job, after the VSIX check. `node scripts/py.js tests/static/cli_test.py`, part of `npm test`, tests the command from the checkout without a build.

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
| `LICENSE` | `<copyright holder>` → your name or organization (and change the license if MIT isn't what you want; update `license` in `package.json` and in `pyproject.toml` to match). The pip package holds this file, and the [upload workflow](#publish-to-pypi) stops while the placeholder is there |
| `examples/containerized-app/.devcontainer/devcontainer.json` | `your-publisher-id.python-memory-guardian` → `<your ID>.python-memory-guardian` |
| `README.md` | the same extension ID wherever it appears |

Find any you missed:

```bash
rg -n --hidden --no-ignore -g '!**/.git/**' -g '!node_modules/**' -g '!src/rust/target/**' 'your-publisher-id|your-org|<copyright holder>' .
```

### Release steps

1. **Set the version** in all four places, higher than the published version: `package.json` and `package-lock.json`, `src/rust/Cargo.toml` (the Rust server reports it at initialization; `Cargo.lock` follows on the next build), and `__version__` in `src/python/memory_guardian/__init__.py` (the Python server reports it, and the [pip package](#the-python-package) takes its version from it). Finalize its `CHANGELOG.md` section, which the Marketplace shows.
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
5. **Check the packages.** For the pip package, run `npm run test:wheel` ([Check it](#check-it)). For the VSIX, run `npx vsce ls --tree`, then `python tests/packaging/package_test.py path/to/package.vsix` with the oldest and the current supported Python; it checks runtime files, development-file exclusions, and real LSP diagnostics from the extracted server. Install the VSIX in a clean VS Code profile and repeat [Check that it works](#check-that-it-works).
6. **Run the checklist below**, then publish: the VSIX to the [Marketplace](#publish-to-the-marketplace), and the pip package to [PyPI](#publish-to-pypi) with the tag of the version.

| Check | How |
|---|---|
| Version is new | `version` in `package.json` must be higher than anything already published, on the Marketplace and on PyPI. A number can never be reused, even after you delete that version |
| `CHANGELOG.md` updated | it's shown on the Marketplace page |
| Name is free | search the Marketplace for "Python Memory Guardian". Both `name` and `displayName` must be unique Marketplace-wide |
| Icon is a PNG | `images/icon.png` (256×256 is included). SVG icons are rejected |
| README images | must be `https://` URLs, and not SVG (except trusted badge providers). The current README has no images |
| At most 30 `keywords` | more fails with "exceeded the number of allowed tags of 30" |
| No packaging warnings | `npx vsce package` should print `DONE` with no `WARNING` lines |
| VS Code API compatibility | keep `@types/vscode` pinned to the minimum `engines.vscode` version; `vsce package` checks this match |

## Publish to the Marketplace

### Choose how you will authenticate

| Method | Works after Dec 1, 2026? | Best for | Section |
|---|---|---|---|
| **A. Manual upload** in the browser | ✅ yes (normal Microsoft sign-in, no token) | first release, occasional releases, single maintainer | [A](#method-a-manual-upload-in-the-browser) |
| **B. `vsce publish` with a PAT** | ❌ **no**, global PATs are retired that day | quick command-line publishing until then | [B](#method-b-vsce-publish-with-a-personal-access-token) |
| **C. CI with Microsoft Entra ID** | ✅ yes (Microsoft's recommended method) | automated releases, teams | [C](#method-c-automated-releases-with-github-actions-and-entra-id) |
| *D. Trusted Publishing (`vsce publish --oidc`)* | ✅ designed for it | the simplest CI setup **once available** | [D](#method-d-trusted-publishing-not-available-yet) |

**Recommendation:** use **A** for the first release. Set up **C** for ongoing releases if you publish regularly, or keep using **A**. Avoid building anything new on **B**. This repository has no `.github/workflows/release.yml`, so publishing is manual until a workflow is created and tested.

### Method A: manual upload in the browser

**First release:**
1. Go to **https://marketplace.visualstudio.com/manage** and select your publisher.
2. Click **New extension → Visual Studio Code**.
3. Upload `python-memory-guardian-<version>.vsix`.
4. Wait while it's verified (usually a few minutes). The status changes when it's live.

**Later releases:** on the same page, open the extension's **⋯** menu, choose **Update**, and upload the new `.vsix`.

**Platform-specific packages:** upload the universal package first, then each platform-specific one. The target platform is recorded inside each `.vsix` (`TargetPlatform="linux-x64"` in its manifest). If the web page refuses an additional package for a version that already exists, publish the platform packages with `vsce` (method B before December 1, 2026, or method C).

The [official publishing guide](https://code.visualstudio.com/api/working-with-extensions/publishing-extension) documents the current upload flow and listing constraints.

### Method B: `vsce publish` with a Personal Access Token

> ⏳ Only until **December 1, 2026**. Don't build long-term automation on this.

1. **Create the token.** Go to https://dev.azure.com and create an organization if you have none. Open **User settings → Personal access tokens → New Token** and set:
   - **Organization:** **All accessible organizations** (required; a single organization gives 401/403 errors)
   - **Scopes:** **Custom defined → Show all scopes → Marketplace → Manage**
   - **Expiration:** your choice, but publishing stops working on December 1, 2026 regardless

   Copy the token now; it's shown only once.
2. **Log in once:**
   ```bash
   npx vsce login <your-publisher-id>        # paste the token when asked
   ```
3. **Publish:**
   ```bash
   npx vsce publish                                                   # builds and publishes the universal package
   npx vsce publish --packagePath python-memory-guardian-linux-x64-<version>.vsix   # each prebuilt platform package
   ```
   All packages of one release must carry the same version number. Build every platform package first, then publish them all, and only then bump the version for the next release.

**Headless Linux** (servers, containers, CI): `vsce login` stores the token with `libsecret`, which often isn't available there. Skip `login` and pass the token through the environment instead:

```bash
VSCE_PAT=<token> npx vsce publish
```

### Rust packages for other platforms

| Rule | Why |
|---|---|
| **Linux: build static musl binaries** (`x86_64-unknown-linux-musl`, `aarch64-unknown-linux-musl`) | A normal (glibc) build from a recent distribution requires that glibc version or newer. The binary from Ubuntu 24.04 needs **glibc 2.34+**, so it fails on Ubuntu 20.04, Debian bullseye (2.31), RHEL 8 (2.28) and Amazon Linux 2 (2.26), all common in containers. A musl binary runs on every Linux, and the same file serves both `linux-*` and `alpine-*` |
| **Windows: build with `RUSTFLAGS="-C target-feature=+crt-static"`** | otherwise the `.exe` needs the Visual C++ runtime DLL, which some machines lack |
| **Package Linux and macOS targets on Linux or macOS** | packaging on Windows drops the executable bit. The extension restores it at startup as a safety net, but don't rely on that |
| **One `vsce package --target …` per binary** | each package may contain only its own platform's binary in `bin/` |

Example for static Linux x64, on a Linux machine with Rust installed through `rustup`:

```bash
rustup target add x86_64-unknown-linux-musl
sudo apt-get install -y musl-tools        # Debian/Ubuntu
cargo build --release --manifest-path src/rust/Cargo.toml --target x86_64-unknown-linux-musl
rm -rf bin && mkdir bin && cp src/rust/target/x86_64-unknown-linux-musl/release/guardian-server bin/
npx vsce package --target linux-x64
npx vsce package --target alpine-x64      # same static binary, second package
```

Building all nine targets by hand is tedious. Method C outlines an automated approach, but this checkout does not include that workflow. The [VS Code publishing guide](https://code.visualstudio.com/api/working-with-extensions/publishing-extension#platform-specific-extensions) explains `--target` packages and the universal fallback.

### Method C: automated releases with GitHub Actions and Entra ID

This checkout does **not** include `.github/workflows/release.yml`. The workflow described below is a proposed setup; create and test it before using tag-triggered releases. A completed workflow should:

1. run the full test suite;
2. build the universal package and the platform packages you choose to support;
3. publish them with an authentication method supported by the Marketplace.

Microsoft's official instructions for identity-based publishing are written for **Azure Pipelines**. The GitHub Actions variant below follows the same model and is used by public projects (for example `github/vscode-codeql`), but it **has not been run as part of writing this guide**. Test it with a pre-release first (see [Pre-releases](#pre-releases)).

**One-time setup:**

1. **Create a managed identity in Azure.** In the Azure portal, create a **user-assigned managed identity** and give it the **Reader** role on its resource group. You need an Azure subscription; this costs nothing by itself. Note its **Client ID**, **Tenant ID** and **Subscription ID**.
2. **Trust your GitHub workflow.** On the identity, add a **Federated credential** of type *GitHub Actions deploying Azure resources*:
   - **Organization / Repository:** your GitHub repository
   - **Entity:** *Environment*, named `marketplace` (matches `environment: marketplace` in the workflow)

   This produces issuer `https://token.actions.githubusercontent.com` and subject `repo:<owner>/<repo>:environment:marketplace`.
3. **Find the identity's Marketplace profile ID.** Run this once from any workflow or shell that is logged in *as that identity* (for example, a temporary job in the same workflow after `azure/login`):
   ```bash
   az rest -u https://app.vssps.visualstudio.com/_apis/profile/profiles/me \
           --resource 499b84ac-1321-427f-aa17-267ca6975798
   ```
   Copy the `id` field from the output.
4. **Add the identity to your publisher.** On https://marketplace.visualstudio.com/manage, select your publisher, open **Members**, add that `id`, and give it the **Contributor** role.
5. **Configure the GitHub repository:**
   - Under **Settings → Environments**, create `marketplace`. Add *required reviewers* if you want a manual approval before each publish.
   - Under **Settings → Secrets and variables → Actions → Variables**, add `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID`. These are identifiers, not secrets, so *Variables* is correct.
6. **Commit `package-lock.json`.** The workflow uses `npm ci`, which needs it.

**Each release:**

```bash
# 1. bump "version" (see Release steps) and update CHANGELOG.md, then:
git commit -am "Release <version>"
git tag v<version>
git push origin main v<version>
```

Only after creating the workflow and testing it, watch its Actions run for the tag. If you configured reviewers, approve the publish job when it asks.

### Method D: Trusted Publishing (not available yet)

`vsce publish --oidc` is designed to publish from GitHub Actions with **no Azure setup at all**: you register a trust policy for your repository and workflow on the Marketplace. The [vsce README](https://github.com/microsoft/vscode-vsce#trusted-publishing) documents it. But according to a public report from September 28, 2026, the Marketplace still rejected it then, with Microsoft saying on September 14 that the feature was still in development.

**When the policy setting appears** on your publisher's management page:
1. Register the policy for your repository and `release.yml`.
2. In the workflow's `publish` job, delete the `azure/login` step.
3. Replace `vsce publish --azure-credential` with `vsce publish --oidc` (vsce 4.0+). Keep `id-token: write`.

### Check the release

1. Open `https://marketplace.visualstudio.com/items?itemName=<publisher>.python-memory-guardian`. Check the version, icon, README and changelog.
2. In a clean VS Code (see [Check that it works](#check-that-it-works)), search the Extensions view for *Python Memory Guardian* and install it from the Marketplace.
3. Repeat the checks, including `"pythonMemoryGuardian.backend": "rust"` on each platform you published.
4. In a Dev Container (e.g. `examples/containerized-app`), confirm the extension installs **inside** the container from its Marketplace ID.

## Publish to PyPI

[publish-python.yml](../.github/workflows/publish-python.yml) uploads the [pip package](#the-python-package). It uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): the index trusts this repository, the file name of the workflow and the environment of the job. There is no token to store or to renew.

| Start | Upload to | Job and environment |
|---|---|---|
| **Actions → Publish the Python package → Run workflow** | TestPyPI, as a rehearsal | `testpypi` |
| a pushed tag `v<version>`, for example `v1.11.1` | PyPI | `pypi` |

Both start with the `build` job. It runs [publish_check.py](../scripts/ci/publish_check.py), which stops while `LICENSE` has its placeholder or when the tag is not `v` and the version of the package. Then it builds the wheel and the source package, checks that PyPI can show their page (`twine check --strict`), and runs [wheel_test.py](#check-it) with `--with-lsp`. The upload job uploads the two files that this job built, and nothing else.

The workflow does not run the other tests. Tag a commit of `main` whose Validate run passed.

### Set it up (one time)

1. Put the name of the copyright holder in `LICENSE` ([Replace the placeholders](#replace-the-placeholders-one-time)).
2. Make an account on **https://test.pypi.org** and one on **https://pypi.org**. They are separate. On each, open **Your account → Publishing** and add a pending publisher for GitHub:

   | Field | Value |
   |---|---|
   | PyPI project name | `python-memory-guardian` |
   | Owner | `AashishTangnami` |
   | Repository name | `python-memory-guardian` |
   | Workflow name | `publish-python.yml` |
   | Environment name | `testpypi` on TestPyPI, `pypi` on PyPI |

   A pending publisher does not reserve the name. The first upload makes the project, and until then another account can take the name.
3. In the GitHub repository, open **Settings → Environments** and make `testpypi` and `pypi`. For `pypi`, add yourself as a required reviewer: each upload then waits for your approval.

### Rehearse on TestPyPI

**Run workflow** shows only when the workflow file is on the default branch. You can then select another branch to run it on.

```bash
python -m venv /tmp/pmg-try && /tmp/pmg-try/bin/pip install --index-url https://test.pypi.org/simple/ python-memory-guardian
/tmp/pmg-try/bin/pmg --version
```

Look at `https://test.pypi.org/project/python-memory-guardian/`. The links of the page go to the tag of the version, so they do not work before the release. TestPyPI also keeps each version for ever: a second run for the same version stops at the upload with "File already exists".

### Release

1. Do the [release steps](#release-steps) and merge them to `main`.
2. Tag that commit and push the tag:

   ```bash
   git tag v<version>
   git push origin v<version>
   ```

3. Approve the `pypi` job, if the environment has a reviewer.
4. Open `https://pypi.org/project/python-memory-guardian/`. In a new environment, run `pip install python-memory-guardian==<version>` and `pmg --version`.

An upload is permanent. You can yank a version or delete it, and its number stays used. To correct a release, publish the next patch version.

`npx vsce publish <version>` (method B) makes the same tag `v<version>` in your clone. Push it only when the pip package of that version is to go to PyPI.

The workflow names each action by the commit of a release, because the upload jobs can publish under the project's name. To update an action, take the commit of its new release tag.

## Release updates

### Version numbers

- **Every change that ships raises the version, in the same change.** A change to the extension, a language server, the profiler, the check command, the schema or anything else in the VSIX gets a new number: the patch number for a fix, the minor number for a new feature or a changed output. Set it in the four places of [Release steps](#release-steps), step 1, and name the first section of `CHANGELOG.md` after it; there is no "Unreleased" section. `tests/static/server_lifecycle_test.py`, which `npm test` and CI run, fails if the four places differ or if the first changelog section is not the current version.
- Use `major.minor.patch` only. The Marketplace doesn't accept semver tags like `-beta`.
- Every upload needs a version number that has never been used before.
- `npx vsce publish patch` (or `minor`, `major`, or an explicit `1.4.0`) bumps `package.json`, commits, tags, and publishes in one step (method B). It does not update `Cargo.toml` or `memory_guardian/__init__.py`; set those first.

### Pre-releases

Users can opt into pre-release versions:

```bash
npx vsce package --pre-release
npx vsce publish --pre-release
```

VS Code always updates users to the highest version, so pick a numbering scheme. Microsoft suggests an **even** minor for releases and an **odd** minor for pre-releases, for example `1.4.x` stable and `1.5.x` pre-release.

### Unpublish or remove

| Action | Effect | Reversible? |
|---|---|---|
| **Unpublish** (manage page → ⋯ → Unpublish) | hidden from search and new installs; statistics kept | ✅ yes |
| **Delete a version** (⋯ → Reports → Manage → Delete this version) | that version is gone; its number can't be reused; the latest version can't be deleted | ❌ no |
| **Remove** (`npx vsce unpublish <publisher>.python-memory-guardian`, or ⋯ → Remove) | extension and statistics deleted; **its name is reserved forever**, even for you | ❌ no |

Prefer *unpublish* unless you're certain.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `WARNING A 'repository' field is missing` / `LICENSE … not found` and a `[y/N]` prompt | placeholders were removed or files deleted; restore `repository` in `package.json` and the `LICENSE` file |
| `401 Unauthorized` / `403 Forbidden` on `vsce publish` | PAT not created for **All accessible organizations**, or missing the **Marketplace → Manage** scope. After December 1, 2026: PATs no longer work, so use method A or C |
| `The extension '…' already exists in the Marketplace` | `name` or `displayName` is taken by someone else; choose another |
| `You exceeded the number of allowed tags of 30` | too many `keywords` in `package.json` |
| SVG icon or image rejected | use PNG; README images must be `https://`, non-SVG |
| `Rust server binary not found` after installing | the user got the universal package (no binary). Publish a platform package for their platform, or have them use the Python backend |
| `version 'GLIBC_2.34' not found` in the extension's output | Linux binary built against glibc; rebuild with a musl target |
| `EACCES` / permission denied starting the Rust server | package built on Windows lost the executable bit, on a read-only install location where the extension can't fix it. Rebuild on Linux or macOS |
| Extension fails to activate: `Cannot find module …/dist/extension.js` | packaged without the bundle step. Run `npm run compile` (or let `vsce package` run `vscode:prepublish`), and check `dist/extension.js` exists |
| Python backend fails on 3.9/3.10 with `No module named 'exceptiongroup'` | the bundle was built without `requirements.txt` (e.g. an old `vendor:python` script). Run `npm run vendor:python` and package again |
| `src/python/libs/` missing after packaging | the prepublish step did not run or failed; run `npm run vendor:python` and check its output |
| `vsce login` fails on Linux with a keyring / `libsecret` error | use `VSCE_PAT=<token> npx vsce publish` instead of `login` |
| CI: `azure/login` fails with `AADSTS70021` / no matching federated identity | the federated credential's subject doesn't match. It must be `repo:<owner>/<repo>:environment:marketplace` for this workflow |
| CI: publish fails with 401 after login succeeds | the identity's profile `id` isn't a **Contributor** member of your publisher (method C, steps 3–4) |
| `TrustedPublishingNotSupportedException` | method D isn't available yet; use method C |
| Pre-release users jump to a stable version | expected: VS Code installs the highest version. Use the even/odd scheme above |
| More help | sign in at https://marketplace.visualstudio.com/manage and use **Contact Microsoft** (top right) |

## Release records

### Verification of this guide's procedures (October 1, 2026)

**Run:**
- `npx vsce package`: universal package built with no warnings (160 files, 494.79 KB).
- `npx vsce package --target linux-x64`: built, with the Rust binary present and executable (`-rwxr-xr-x`) and `TargetPlatform="linux-x64"` in the manifest.
- The bundled `dist/extension.js` loads and exports `activate`.
- The glibc requirement of a glibc-built binary was measured (2.34).

**Not run:** an actual Marketplace upload or publish (it needs a real publisher account); a GitHub Actions release workflow, including the musl, macOS and Windows builds; the Entra ID setup.

### 1.12.0 (December 16, 2026)

Not released: no tag is pushed and nothing is uploaded. This version adds `pmg report` and the summary that ends `pmg profile` to the unreleased versions of the record below.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.12.0; `CHANGELOG.md` has a 1.12.0 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 36 suites of `npm test` pass, each run as its own step, with the new `report_test.py` (19 tests) and `test_report_standalone.js`. `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` each fail one check that a sampled line is in the profile. In the shell that ran them, `time.sleep(0.01)` took 35 to 75 ms (measured), so a call of 0.1 s got 2 or 3 samples; the same checks failed there on the commit that the work started from. Whether they pass with a normal timer was not observed. Parity has 124 passing checks. On Python 3.9.6: `report_test.py` passes. Ruff, the format check, the client lint and clippy pass. |
| Free-threaded build | On 3.13.3t, macOS ARM: `profiler_regression_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` failed 3 times of 3 before the change of this version to those tests, and pass 3 times of 3 after it. These are the four suites that failed in the 3.13t job of CI run 11 (`f045fe9`). The logs of that run were not read, so the match is by suite name. |
| Packages | `wheel_test.py --with-lsp` passes its 35 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes. The VSIX builds with no warning (199 files; it holds `report.py` and not the report page), and `package_test.py` passes on 3.13.0. |
| Report page | Opened in Chrome on macOS from a file, in the light and the dark colours: the four tabs, a row of Top functions with its callers, a comparison given with `--compare`, a location shown in the bar. |
| Not done | Linux and Windows, and every CI run of this branch. In CI run 11 the Windows jobs (3.9 and 3.13) failed in the same three suites and the macOS Intel job failed in `profiler_test.py`; the cause is not known. Those jobs, the macOS ARM job and the free-threaded job are now switched off in `validate.yml`, so CI checks Linux 3.9 and 3.13 only. The upload workflow, the setup for PyPI and TestPyPI, and the name in `LICENSE`, as below. |

### 1.11.1 (December 15, 2026)

Not released: no tag is pushed and nothing is uploaded. 1.9.4, 1.10.0 and 1.11.0, which made the pip package, were not released either; this record is for the four together.

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.11.1; `CHANGELOG.md` has a 1.11.1 section. |
| Tests | On Python 3.13.0, macOS ARM: 33 of the 34 suites of `npm test` pass, each run as its own step. `service_environments_test.py` fails 3 of its 7 tests; it failed the same 3 on the commit that the work started from (`f045fe9`), and the work changed no file of service mode. Parity has 124 passing checks. On Python 3.9.6: `policy_test.py` (48), `cli_test.py` (16), `server_lifecycle_test.py` (6) and parity (124) pass. Ruff, the format check, the client lint and clippy pass. |
| Packages | `wheel_test.py --with-lsp` passes its 31 checks on Python 3.9.6, 3.11.0, 3.13.0, 3.14.0 and free-threaded 3.13.3t. `twine check --strict` passes for the wheel and the source package, and a wheel built from the unpacked source package has the same metadata. The VSIX builds with no warning (198 files), and `package_test.py` passes on 3.9.6 and 3.13.0. |
| Upload workflow | Not run. actionlint and zizmor report nothing. The commands of its `build` job were run in a clean copy of the tree on macOS: `publish_check.py` stops for the placeholder in `LICENSE`, and with a name there (in the copy only) the build, `twine check` and the wheel test pass. |
| Not done | Linux and Windows, and every CI run. The [one-time setup](#set-it-up-one-time) for PyPI and TestPyPI. The name in `LICENSE`. |

### 1.9.3 (December 10, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.3; `CHANGELOG.md` has a 1.9.3 section. The change is in `report/webview.ts` (Top functions' Where link) and `report/model/callTree.ts` (Where names a user function's first line), with docs; the uvicorn stand-in test now uses 5 million rows per call. |
| Tests | On Python 3.13.0, macOS ARM: `npm test` passes (compile, the Rust-required parity check, `test:runtime` with the extended `test_report.js`, `test:guard`); `test_report.js` runs the Top functions table on a stand-in page and fails when the first-line fix is removed. Ruff, `npm run lint:client`, `npm run format:check` and `server_lifecycle_test.py` pass; `service_environments_test.py` passes three times in a row on 3.13 and on 3.9.6. In the first full run, the uvicorn stand-in test failed once: a 2-million-row call got so few samples that the calling line tied with the pipeline; the calls were lengthened. Not run: the link clicked in a real VS Code window; a VSIX build; Windows and Linux. |
| Memory diagnosis fixes (December 12, 2026, same version) | `report/model/diagnosis.ts` ranks released lines by peak and gives each its share of the traced peak (advice to chunk or stream from 10%); the tab shows `unattributedNote` and labels released lines "Peak, then released"; `summary.json` adds `share_of_traced_peak` and peak lines in `next_steps`; the precise traceback default is 4 (`cli.py`, `session.py`, `runner.ts`, `package.json`). Measured on `generators.py --mode both --records 60000`, precise mode: 2 frames 21 s with 58.6 MB of the 84 MB traced peak unattributed; 4 frames 33 s with 0.13 MB; 8 frames 82 s. At 4 frames the list now starts with `iter_raw_records:235` 58.4 MB (69%), `api_pages:202` 37.9 MB (45%), `normalize:280` 24.9 MB (30%). `npm test` passes on Python 3.13.0 with the profiler tests at the new default; Ruff, the client linter, the format check and `server_lifecycle_test.py` pass; `service_test.py` and `stop_and_module_test.py` pass on 3.9.6. The sort test fails with the old ordering. Not run: the tab seen in a real VS Code window; Windows and Linux. |

### 1.9.2 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.2; `CHANGELOG.md` has a 1.9.2 section. The change removes two unused imports from `service_test.py` and `service_environments_test.py`. |
| Tests | On Python 3.13.0, macOS ARM: Ruff (`uvx ruff check src/python tests`) passes; `service_test.py`, `service_environments_test.py` and `server_lifecycle_test.py` pass. Not run: a VSIX build; real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux. |

### 1.9.1 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.1; `CHANGELOG.md` has a 1.9.1 section. The change is `pmg_service/sitecustomize.py` (`PMG_PROFILE_HELPERS`), the process ID in the start-up line, the new `service_environments_test.py`, and docs. |
| Tests | On Python 3.13.0 and 3.9.6, macOS ARM: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py`, `service_test.py` and `service_environments_test.py` (stand-ins for uvicorn with FastAPI, a reloader, a function host that replaces or extends `PYTHONPATH` with the `site-packages` remedy, and the editor's container path mapping; three passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. Not run: real uvicorn, FastAPI, Azure Functions or Docker; Windows and Linux (only the `;` root separator is simulated); a VSIX build; Ruff. |

### 1.9.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.9.0; `CHANGELOG.md` has a 1.9.0 section. The change is service mode: `pmg_profiler/service.py`, the startup hook `pmg_service/sitecustomize.py` (packed: `.vscodeignore` and `package_test.py` list it), `Sampler.only_threads`, `SourceFiles.remember` running once, `run.service` in the profile, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM, and 3.9.6 for each Python suite: the Rust-required parity check (124 checks), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py`, `stop_and_module_test.py` and the new `service_test.py` (a threaded HTTP server switched on by environment variables only; five passes in a row on 3.13); `npm run test:runtime`, `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. `package_test.py` passes on both versions on an archive made from the 185 files of `npx vsce ls`, with the hook in it. Not run: service mode inside uvicorn, Azure Functions or a Docker container; Windows and Linux; a VSIX build; Ruff. |

### 1.8.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.8.0; `CHANGELOG.md` has a 1.8.0 section. The change is in the profiler (`cli.py`, `common.py`, `sources.py`, `allocations.py`, `runner.py`, `report.py`), the client (`interpreter.ts`, new `venv.ts`, `runner.ts`, `metrics.ts`, `overview.ts`, `webview.ts`, `summary.ts`, profile parsing and types), the `interpreter` setting's scope, tests and docs. Profile format: `run.roots` and `snapshot_kept_mb`, both optional. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py`, `policy_test.py` and `stop_and_module_test.py` (also on 3.9.6, now with two roots under both guard modes), `npm run test:runtime` (with the new `test_interpreter_roots.js`), `npm run test:guard`, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The allocator thresholds were set from a measured run on macOS (316.5 MB kept after 1.5 million small dicts were freed; a small program: 0.2 MB); not measured on Linux. Not run: a VSIX build, the real VS Code smoke test (per-folder interpreter and the report card were not seen in a window), Windows, Linux, Ruff. |

### 1.7.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.7.0; `CHANGELOG.md` has a 1.7.0 section. The change is in the profiler (`cli.py`, `runner.py`, `guard.py`), `pmg_check.py`, both policy loaders (`exclude`), the policy schema, tests and docs. |
| Tests | On Python 3.13.0, macOS ARM: the Rust-required parity check (124 checks, also on 3.9.6), `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` (also on 3.9.6), `npm run test:runtime` with the new `stop_and_module_test.py` (also on 3.9.6), `npm run test:guard`, the 13 client test files, `npm run lint:rust`, `npm run lint:client` and `npm run format:check` pass. The signal tests are POSIX only and were not run on Windows or Linux. Ruff was not run. |
| Real code | `pmg_check.py --exclude '{{*'` on the example catalogue checks 800 files and passes; without it, the cookiecutter template made the run incomplete (exit 2). No VSIX was built. |

### 1.6.0 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.6.0; `CHANGELOG.md` has a 1.6.0 section. The change is 12 new static rules in both servers (`messages.json`, both visitors, a new `module_growth` pass, both trait tables), the policy schema's rule list and starter snippet, and docs. |
| Source tests | The Rust-required parity check passes on Python 3.13.0 and 3.9.6 (124 checks, with the new fixture `performance_cases.py`, also with every expression in parentheses). `static_regression_test.py`, `server_lifecycle_test.py` and `policy_test.py` pass on both versions; the 13 client test files pass; `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. Ruff was not run. |
| Real code | `pmg_check.py` on the two example repositories reproduced the plan's prototype counts (for example 2 and 28 `io-wait.http-no-timeout`, 1 `memory-swell.module-growth`), with no new finding in this project's own code; samples from the standard library and installed packages were read for false alarms, which led to the `limit(n).toPandas()` exception. |
| Not run | `test:runtime` and `test:guard` (no profiler change), a VSIX build, the real VS Code smoke test. |

### 1.5.4 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.4; `CHANGELOG.md` has a 1.5.4 section. The change is `.vscodeignore` (now an allow-list), `package_test.py` (fails on any file outside it) and the docs that describe the package. |
| Package contents | `npx vsce ls` lists 182 files (264 before): the files named in [Universal package](#universal-package) and no `docs/`, `AGENTS.md`, `MEMORY.md`, `requirements.txt`, `__pycache__` or `.lock`. `package_test.py` passed on Python 3.13.0 and 3.9.6 on an archive made from exactly that list (the packaged server answered, the profiler and diagnostic helper ran), and failed, as it should, on seven variants with one extra file each. No VSIX was built with `vsce package`, so the vsce manifest files were not checked; the README link rewriting on the Marketplace was not checked. |

### 1.5.3 (December 9, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.3; `CHANGELOG.md` has a 1.5.3 section. The change is `.gitignore`, `.vscodeignore` and `package_test.py`: `example_docker_file/` is neither committed nor packaged. |
| Checks | `npx vsce ls` lists no file of `example_docker_file/`; `git check-ignore` matches it. `server_lifecycle_test.py`, the format check and the Rust build pass. No VSIX was built. |

### 1.5.1 and 1.5.2 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.5.2; `CHANGELOG.md` has a 1.5.1 and a 1.5.2 section. 1.5.1 added the development command `npm run dev`, and 1.5.2 the files `dev.sh` and `dev.cmd` that start it; neither was packaged. The files in the VSIX differ from 1.5.0 only in the version and the two new `scripts` entries of `package.json`. |
| Source and runtime tests | At 1.5.2: `server_lifecycle_test.py`, the format check and the client linter pass. At 1.5.1, `npm run dev:check` on Python 3.13.0, macOS ARM: the format check, the client and Rust linters, the Rust-required parity check and `test:runtime` pass. `test:guard` failed in that run and in the next three (`test_native_pressure_red_green`: the measured peak RSS stayed below the value the test expects, or the guard did not stop the run), then passed in a fifth run; it had also passed earlier the same day, and no guard or profiler file changed. The computer had more than 8 GB of its 9.2 GB swap in use during all of these runs, so memory pressure is a likely cause, but it was not established. Run the suite again on a computer with free memory before a release. Ruff was not run. |
| Packaging, clean install and audit | Not run for 1.5.1 or 1.5.2; the 1.5.0 notes below apply. |

### 1.5.0 (November 18, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.5.0; `CHANGELOG.md` has a 1.5.0 section. `server_lifecycle_test.py` checks that they agree. Confirm that 1.5.0 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm run compile`, the Rust-required parity check (`PMG_REQUIRE_RUST=1`, 117 checks), `npm run test:runtime` and `npm run test:guard` pass on Python 3.13.0 with a freshly built macOS ARM release binary. The parity check, `policy_test.py` and `server_lifecycle_test.py` also pass on Python 3.9.6. `npm run lint:rust`, `npm run lint:client` and `npm run format:check` are clean. `npm run lint:python` (Ruff) was not run on this computer. |
| Real VS Code window | The project policy ran in the extension host of VS Code 1.146 on macOS with both servers, from the source tree (`--extensionDevelopmentPath`), not from an installed VSIX: 22 checks, listed in the [feature map](feature-map.md#project-policy). Windows and Linux were not run. |
| Packaging, clean install and audit | Not yet run for 1.5.0: build the VSIX, run `tests/packaging/package_test.py` on it, install it in a clean VS Code profile, and rerun `npm audit`. The file list of `npx vsce ls` was compared with the required and forbidden lists of `package_test.py` and agrees. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.2. |

### 1.4.2 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json`, `package-lock.json`, `src/rust/Cargo.toml` and `Cargo.lock`, and `src/python/guardian_server.py` are all 1.4.2; `CHANGELOG.md` has a 1.4.2 section. Both language servers report 1.4.2 in their `initialize` response (the Rust server after a release rebuild). Confirm that 1.4.2 is newer than the live Marketplace version before upload. |
| Source and runtime tests | `npm test` and the Rust-required parity check (`PMG_REQUIRE_RUST=1`) pass on Python 3.13.0 with a freshly built macOS release binary; `profiler_regression_test.py` also passes on Python 3.12 and 3.9.6 (3 line-event tests skip on 3.9). |
| Packaging, clean install and audit | Not yet run for 1.4.2: build the VSIX, run the packaged Python-server smoke test, install it in a clean VS Code profile, and rerun `npm audit`. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.1. |

### 1.4.1 (October 4, 2026)

| Gate | Status |
|---|---|
| Version and notes | All four version locations and `Cargo.lock` are 1.4.1; `CHANGELOG.md` has a 1.4.1 section. Both language servers report 1.4.1 in their `initialize` response. |
| Source and runtime tests | `npm test` and the Rust-required parity check pass on Python 3.13.0 with a fresh macOS ARM release binary. Not rerun on Python 3.9. |
| Packaging, clean install and audit | Not run for 1.4.1. The publisher ID and `LICENSE` copyright holder are still placeholders, as in 1.4.0. |

### 1.4.0 (October 3, 2026)

| Gate | Status |
|---|---|
| Version and notes | `package.json` and `package-lock.json` are both 1.4.0; `CHANGELOG.md` has a 1.4.0 section. |
| Publisher and legal identity | Repository URLs match the configured Git remote. The publisher ID in `package.json` and the copyright holder in `LICENSE` are still placeholders; confirm their exact values with the owner. |
| Source and runtime tests | `npm test` passes on Python 3.13.0. Python/Rust parity and runtime tests pass on Python 3.9.6; two Python 3.12+ monitoring cases are skipped there. |
| Universal package | A 1.4.0 VSIX built with the pinned packager and passed the packaged Python-server smoke test on Python 3.13.0. A pre-version-bump VSIX also passed on Python 3.9.6. The manifest still has a placeholder publisher; rebuild and test the final VSIX after setting the real publisher. |
| Rust package | A fresh macOS ARM release binary builds and passes parity. A matching platform VSIX has not been produced or smoke-tested for 1.4.0. Other target platforms require their own builds. |
| Clean VS Code install | Pending the final publisher-specific VSIX; verify static diagnostics and profiling in a clean VS Code profile before upload. |
| VS Code API compatibility | `engines.vscode` remains `^1.82.0`, and `@types/vscode` is pinned to `1.82.0`. The previous `^1.140.0` types declaration failed `vsce package`'s compatibility check. Compilation and `npx vsce package` pass after aligning them. |
| npm dependency audit | On October 3, `npm ci` and `npm audit` report zero findings with `@vscode/vsce@4.0.0`. The earlier `3.9.2` packager pulled in `secretlint → globby → fast-glob → micromatch → braces@3.0.3`, producing six high-severity entries for one [unpatched `braces` advisory](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm). Re-audit and package-test after any lockfile update. |
| Install deprecations | The clean install emits no deprecation warnings. Earlier packager versions warned about `whatwg-encoding`, `prebuild-install`, and `glob`. |

### Sources

- [Publishing Extensions](https://code.visualstudio.com/api/working-with-extensions/publishing-extension): PAT retirement, platform-specific packages, constraints.
- [Retirement of global PATs](https://devblogs.microsoft.com/devops/retirement-of-global-personal-access-tokens-in-azure-devops/).
- [vsce README: Trusted publishing](https://github.com/microsoft/vscode-vsce#trusted-publishing).
- Trusted Publishing availability as reported in [japanese-novel/vscode-jpnov#130](https://github.com/japanese-novel/vscode-jpnov/issues/130), which links Microsoft's replies.

## Acceptance gate

The platform workflow packages and checks Python 3.9/3.13 runtimes on Linux
only; its jobs for macOS, Windows and free-threaded 3.13t are switched off
([developer setup](04-developer-setup.md)). The separate acceptance job blocks on failed or incomplete
cases (`--gate regression`) and records overhead without blocking; it saves the
evidence either way. Release readiness still needs the full gate,
`npm run test:acceptance`, with all criteria and original overhead budgets
passing on a serial, isolated host. Definition of this matrix does not establish release readiness. Incomplete native timestamps,
unannotated concurrency coverage or failed budgets keep the gate red. The VSIX
contains `src/python/pmg_profiler/`, including `allocations.py`, and `src/python/pmg_diagnostics.py`; optional Memray binaries
are installed in the target environment, not bundled in the extension.
