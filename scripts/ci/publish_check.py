"""
Before the Python package is uploaded: stop for the things that an upload makes permanent. A version
on PyPI can never be replaced, so these are checked first, in .github/workflows/publish-python.yml.

    python scripts/ci/publish_check.py [TAG]

- LICENSE, which goes into the package, still has the placeholder for the copyright holder.
- TAG, when given and not empty, is not `v` and the version of the package.

Exit status: 0, or 1 with one line per problem on standard error.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER = "<copyright holder>"


def problems(tag: str) -> list:
    found = []
    version = re.search(r'(?m)^__version__ = "([^"]+)"$',
                        (ROOT / "src/python/memory_guardian/__init__.py").read_text(encoding="utf-8")).group(1)
    if PLACEHOLDER in (ROOT / "LICENSE").read_text(encoding="utf-8"):
        found.append(f"LICENSE still says {PLACEHOLDER}; put the name of the copyright holder there "
                     "(docs/05-build-and-release.md, Replace the placeholders)")
    if tag and tag != "v" + version:
        found.append(f"the tag is {tag}, and the version of the package is {version}: the tag must be v{version}")
    return found


if __name__ == "__main__":
    found = problems(sys.argv[1] if len(sys.argv) > 1 else "")
    for line in found:
        print("publish_check: " + line, file=sys.stderr)
    sys.exit(1 if found else 0)
