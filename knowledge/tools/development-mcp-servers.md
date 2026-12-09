# Development MCP servers for this project

Configured 2026-12-09 at Claude Code *local* scope (private to the owner, stored in the user's Claude config, not shipped in the repository) after the owner asked to use Obsidian, Headroom and Graphify:

| Server | Command | Verified |
|---|---|---|
| `obsidian` | `npx.cmd -y obsidian-mcp@2.0.1 serve --vault project=<repo>/knowledge` | 2026-12-09: `initialize`, `tools/list`, `obsidian_list_vaults` → `project`, `obsidian_search_vault`, `obsidian_read_note` of `README.md` matched the file |
| `headroom` | `headroom mcp serve` (Headroom 0.41.0) | see Headroom note in the task evidence |
| `graphify` | `graphify-mcp <repo>/graphify-out/graph.json` (Graphify 0.9.91) | requires a code-only graph built with `graphify update .` |

Tools of newly added servers load in the next Claude Code session; during the session that added them, the same servers were driven through a scripted SDK client. The product MCP server (`bia mcp`) is separate and is the only MCP that proves product behaviour ([PRODUCT_MCP](../../docs/PRODUCT_MCP.md)).
