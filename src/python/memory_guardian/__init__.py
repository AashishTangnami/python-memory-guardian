"""
Python Memory Guardian - the installable package: the static analysis and the `pmg` command.

  rules/         the analysis and the project policy (standard library only)
  messages.json  the message texts; the Rust server embeds the same file
  probe.py       facts measured on the interpreter that runs it; the editor also runs it as a script
  check.py       the check command, for a terminal, a CI job or a pre-commit hook
  lsp.py         the language server; it alone needs pygls and lsprotocol
  explain.py     `pmg explain`: the whole message of a rule that the check command printed in one line
  report.py      `pmg report`: a profile as a summary on the terminal, or as the HTML report
  report_page.html   that report: the page of the extension, built by scripts/build-report.js
  cli.py         the `pmg` command (also `python -m memory_guardian`): check, explain, profile, report,
                 lsp, service-path

Importing this package loads none of its modules, so the checker and the rules never load the
server's packages. The profiler is not part of it: pmg_profile.py, pmg_profiler/ and
pmg_diagnostics.py stay beside this folder under their own names, in a checkout and in site-packages.
"""

# The one version of the Python side: the language server reports it, `pmg --version` prints it, and
# the pip package takes its version from this line (pyproject.toml, [tool.hatch.version]).
# Keep in step with package.json; tests/static/server_lifecycle_test.py fails when they differ.
__version__ = "1.12.14"
