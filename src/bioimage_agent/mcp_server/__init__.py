"""Product MCP server (connection packet §5): eight tools and three resource templates over the shared App.

* :func:`build_mcp_server` — the handle the API mounts at ``/mcp`` (streamable
  HTTP, stateful sessions, JSON responses) and whose ``lifespan()`` it enters.
* :func:`run_stdio` — ``bia mcp --transport stdio``: bridges to the running
  server when ``/health/ready`` answers, otherwise serves an embedded App.
* :func:`connect_in_process` / :func:`measure_cold_start` — in-process SDK
  clients: the Studio assistant's tool session and the Cold start receipt.
"""

from .inprocess import InProcessCaller, connect_in_process, measure_cold_start
from .server import McpServerHandle, build_mcp_server
from .stdio import run_stdio

__all__ = [
    "InProcessCaller",
    "McpServerHandle",
    "build_mcp_server",
    "connect_in_process",
    "measure_cold_start",
    "run_stdio",
]
