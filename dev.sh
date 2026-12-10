#!/bin/sh
# Development mode in one command, on Linux and macOS, and on Windows in Git Bash or WSL:
#
#   ./dev.sh                    set up, build, open the VS Code development window, rebuild on change
#   ./dev.sh path/to/project    the same, with your own folder in the development window
#   ./dev.sh --check            set up and build, then run the linters and every test suite
#   ./dev.sh --help             the other options
#
# In Command Prompt or PowerShell on Windows, run dev.cmd; it takes the same arguments.
# The steps are in scripts/dev.js, which both files start, so the three systems do the same thing.
here=$(cd "$(dirname "$0")" && pwd) || exit 1
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js was not found. Install Node.js 22 or later (https://nodejs.org) and run this again." >&2
  exit 1
fi
exec node "$here/scripts/dev.js" "$@"
