# MCP Python SDK 2.x notes

Verified 2026-12-09 with `mcp` 2.3.0 (locked in `uv.lock`).

- Client result models use snake_case attributes: `InitializeResult.server_info`, `Tool.input_schema`, `CallToolResult.is_error` (1.x used camelCase attribute names). JSON on the wire is unchanged.
- `from mcp import ClientSession, StdioServerParameters` and `from mcp.client.stdio import stdio_client` still work.
- The SDK client negotiates a 2025-era protocol revision; `obsidian-mcp` 2.0.1 accepts it with a `LEGACY_MCP_PROTOCOL` warning on stderr.

Source: real stdio sessions against `obsidian-mcp@2.0.1` from the project venv. Product MCP code lives in `src/bioimage_agent/mcp_server/`.

- On Windows the SDK's stdio client cannot start a bare `run-mcp.bat`: it fails with `FileNotFoundError` even when the working directory holds the file. Give hosts the absolute launcher path or the interpreter argv; the Studio shows the server-provided `StatusInfo.mcp_stdio_command` (`<python> -m bioimage_agent mcp --server-url <origin>`) for `claude mcp add`. Verified 2026-12-09 with `scripts/mcp_smoke.py`.
- The `httpx` and `httpx2` loggers write one INFO line per JSON-RPC message of the streamable HTTP client; the product sets them to WARNING outside DEBUG.
