#!/usr/bin/env bash
# Build and verify Bioimage Agent Studio (POSIX counterpart of build.bat).
# scripts/build_product.py checks the UI catalogs and runs every build step;
# its exit code is returned unchanged.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ -x .venv/bin/python ]]; then
  python=.venv/bin/python
elif command -v python3 >/dev/null 2>&1; then
  python=python3
elif command -v python >/dev/null 2>&1; then
  python=python
else
  echo "Python is unavailable. Install Python 3.12 (https://www.python.org/downloads/) or create .venv in the project." >&2
  exit 127
fi

exec "$python" scripts/build_product.py
