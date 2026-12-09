#!/usr/bin/env bash
# Start the product MCP server over stdio (POSIX counterpart of run-mcp.bat).
# It proxies to a running `bia serve` when one answers, otherwise it embeds the App.
# Standard output carries MCP messages only; diagnostics go to standard error.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
  echo "The project environment .venv is missing. Build it first: ./build.sh (or: uv sync --frozen)" >&2
  exit 127
fi

exec .venv/bin/python -m bioimage_agent mcp --transport stdio "$@"
