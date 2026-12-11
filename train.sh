#!/usr/bin/env bash
# Teach the segmentation model from saved corrections (POSIX counterpart of train.bat).
# Arguments are passed to `bia train`, for example: ./train.sh --project F4 --epochs 5 --dry-run
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
  echo "The project environment .venv is missing. Build it first: ./build.sh (or: uv sync --frozen)" >&2
  exit 127
fi

exec .venv/bin/python -m bioimage_agent train "$@"
