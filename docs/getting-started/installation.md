# Install PMG

The command line works independently of VS Code. For the editor commands and inline labels, follow the [VS Code quick start](vscode.md).

## Choose your Python environment

Use CPython 3.9 or later with pip. Activate the virtual environment that contains the packages your program imports. PMG uses that interpreter for both the profiler and the size estimates in warnings.

=== "Install from GitHub"

    Install Git first. The [first PyPI release](../contributing/pypi.md) is on hold. The package name is `python-memory-guardian`. The name `pmg` on PyPI belongs to another project.

    ```bash
    python -m pip install git+https://github.com/AashishTangnami/python-memory-guardian
    ```

=== "Use a local checkout"

    Run this in the folder that contains `pyproject.toml`. The tutorial uses the example files in this checkout.

    ```bash
    python -m pip install .
    ```

    Reinstall after you change the Python sources. The [package guide](../contributing/python.md) covers wheels and optional dependencies.

## Verify the installation

```bash
pmg --version
pmg --help
```

Expect `pmg` followed by the version, then a list of commands. If your shell cannot find `pmg`, try `python -m memory_guardian --version`. If that works, check the environment's scripts folder on your PATH. You can also use `python -m memory_guardian` in place of `pmg`.

## Check a folder

Run this from the root of a Python project.

```bash
pmg check .
```

The last line reports how many files PMG checked and whether any findings reached the [failure threshold](../reference/cli/check.md#run-it). A warning can appear in a passing check.

[Find your first warning](../tutorial/check.md){ .md-button .md-button--primary }
