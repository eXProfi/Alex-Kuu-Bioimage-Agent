#!/usr/bin/env bash
# Start the Bioimage Agent Studio server (POSIX counterpart of run.bat).
# Arguments are passed to `bia serve`, for example: ./run.sh --no-browser --port 8770
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
  echo "The project environment .venv is missing. Build it first: ./build.sh (or: uv sync --frozen)" >&2
  exit 127
fi

exec .venv/bin/python -m bioimage_agent serve "$@"
