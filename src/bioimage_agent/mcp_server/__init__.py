"""Product MCP server (connection packet §5): seven tools and three resource templates over the shared App.

* :func:`build_mcp_server` — the handle the API mounts at ``/mcp`` (streamable
  HTTP, stateful sessions, JSON responses) and whose ``lifespan()`` it enters.
* :func:`run_stdio` — ``bia mcp --transport stdio``: bridges to the running
  server when ``/health/ready`` answers, otherwise serves an embedded App.
"""

from .server import McpServerHandle, build_mcp_server
from .stdio import run_stdio

__all__ = ["McpServerHandle", "build_mcp_server", "run_stdio"]
