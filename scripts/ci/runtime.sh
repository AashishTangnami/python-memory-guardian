#!/bin/bash
# Runtime job: lint, build, backend parity, every suite of `npm test`, then the checks of the two
# packages: the VSIX, and the wheel of the pip package installed in a new virtual environment.
# Expects dependencies installed (the CI image does this: npm ci, src/python/libs, acceptance and
# quality requirements, uv).
cd "$(dirname "$0")/../.." || exit 2
source scripts/ci/lib.sh
step npm run lint
step npm run compile
step npm run test:parity
npm_script_steps test:runtime test:guard
step npm run package -- --out guardian.vsix
step python tests/packaging/package_test.py guardian.vsix
step npm run build:python
step python tests/packaging/wheel_test.py --with-lsp
evidence guardian.vsix dist/python tests/profiler/out
finish
