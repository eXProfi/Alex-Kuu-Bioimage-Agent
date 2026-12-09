# Optional local Obsidian MCP

The project vault is `knowledge/`: ordinary Markdown, usable directly without
Obsidian running. Reviewed versions are Obsidian application **1.15.1** and the
separate third-party npm package **`obsidian-mcp` 2.0.1** (Node.js 22+). This
file-based server does not need an Obsidian REST plugin. See
[VERSIONS](VERSIONS.md) for upstream sources and version-source distinctions.

## Explicit local setup

Use an existing Node.js 22+ installation. Before connecting, inspect the package,
client permissions and intended root. When setup is actually requested, create
the vault marker explicitly from the project root:

```powershell
New-Item -ItemType Directory -Path 'knowledge/.obsidian' -Force
```

On POSIX, `mkdir -p knowledge/.obsidian` creates the same marker. Preserve
existing vault settings. Do not expose the whole repository or a home directory
by default; choose the smallest intended vault, check resolved containment and
exclude credentials/private data.

The reviewed launch command is:

```text
npx -y obsidian-mcp@2.0.1 serve --vault project=/ABSOLUTE/PROJECT/knowledge
```

Replace the path with the actual absolute vault path; quote the whole
`project=...` argument in a shell if it contains spaces. `npx` may download the
pinned package into its cache. This is an explicit setup action, not an
automatic template install or a global package installation.

Configure only the chosen local client's server entry using its documented
format. This generic command/argv payload is illustrative, not an active file:

```json
{
  "command": "npx",
  "args": [
    "-y", "obsidian-mcp@2.0.1", "serve",
    "--vault", "project=/ABSOLUTE/PROJECT/knowledge"
  ],
  "cwd": "/ABSOLUTE/PROJECT"
}
```

Windows clients may require `npx.cmd`; use absolute Windows paths with proper
JSON escaping. Do not put credentials in arguments/config or copy machine-local
paths into the template. Reconnect/restart the chosen client only as its setup
requires; a valid config is not proof of a loaded server.

## Permissions and real verification

The server advertises mutation tools and has **no read-only switch**. For a read
workflow, configure the host to expose/allow only `obsidian_list_vaults`,
`obsidian_search_vault` and `obsidian_read_note`, denying other operations. Review
the actual catalog on upgrades. Host tool permissions are not an OS sandbox and
do not constrain separately authorized direct-file access.

Verify live MCP `initialize` and `tools/list`, inspect the advertised schemas,
then call the real tools:

1. `obsidian_list_vaults` with `{}`: confirm the expected `project` alias/root.
2. `obsidian_search_vault`: use the advertised vault/query/mode/limit fields for
   a bounded known match. An empty search is not note-reading evidence.
3. `obsidian_read_note`: read a known note such as `README.md` from `project`,
   follow pagination and compare returned text with the exact vault file.

Successful protocol negotiation alone is not read success. A temporary fixture
can check rejection of traversal and unknown vault IDs without risking project
data. Do not test mutation by writing/deleting a real note merely for a smoke.
When a write is authorized, reread current content and use the returned `etag`
in the advertised `if_match` field. A conflict requires rereading/reconciling,
not blindly retrying stale text.

This setup is optional. When the server is unavailable, read the same scoped
Markdown files directly and report the fallback when relevant. Removing a local
client connection does not delete the vault. No app/server runtime claim follows
from these instructions or release metadata; record actual tested operations.
