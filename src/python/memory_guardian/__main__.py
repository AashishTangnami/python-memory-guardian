"""`python -m memory_guardian ...` is the `pmg` command."""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
