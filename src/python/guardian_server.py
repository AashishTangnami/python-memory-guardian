"""
Python Memory Guardian - launcher of the language server for the VS Code client.

The server is memory_guardian/lsp.py. This file stays beside the memory_guardian folder, so that
running it by path puts that folder's parent first on sys.path, and beside _vendor.py and libs/.
"""
import _vendor  # noqa: F401  (must come first: puts src/python/libs on sys.path)

from memory_guardian.lsp import main

if __name__ == "__main__":
    main()
