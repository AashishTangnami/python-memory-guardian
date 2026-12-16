"""
Python Memory Guardian - static check from the command line, for CI and pre-commit hooks.

    python src/python/pmg_check.py [--policy FILE] [--fail-on LEVEL] [--format text|json]
                                   [--exclude GLOB ...] [PATH ...]

Launcher for memory_guardian/check.py, which holds the command and describes its options and exit
status. Keep this file beside the memory_guardian folder. It needs Python 3.9 or later and nothing
else.
"""
import sys

from memory_guardian.check import main

if __name__ == "__main__":
    sys.exit(main())
