# Reviewed versions

Version pins identify reviewed upstream packages, not proof that a server is
connected, running or exercised in this checkout. Keep tool runtimes separate
from product dependencies. Setup and upgrades require their own authorized task.

| Component | Reviewed version | Meaning |
|---|---|---|
| Python tooling | 3.10+ | Template tooling minimum; product/tool servers may require newer interpreters. |
| jsonschema | See `requirements-dev.txt` | Direct validation dependency; not a production lockfile. |
| Graphify | See `.graphify-version` | Reviewed package reference; no implicit install or graph coverage. |
| Headroom | See `.headroom-version` | Reviewed package reference; no implicit proxy or server setup. |
| Rust stable | 1.100.0 (`0ef1bc386`, compiler date 2026-11-09) | Stable channel manifest dated 2026-11-12; use only for a selected Rust product. |
| Obsidian application | 1.15.1 | Official desktop release published 2026-11-12; app installation is optional for Markdown file access. |
| `obsidian-mcp` | 2.0.1 | npm package version; Node.js 22+, MIT; third-party file-based server, separate from the app. |
| Caveman | 4.1.0 source package | Vendored commit `b4ee71d557d96e3cbc14f88fa6e953a1362865f5`; main revision after release tag v4.1.0. |

## Upstream verification

Release metadata was checked on 2026-11-15 in Europe/Kyiv (2026-11-14 UTC).
These are a reviewed snapshot, not a promise that the versions remain latest.

- Rust: [official stable manifest](https://static.rust-lang.org/dist/channel-rust-stable.toml).
- Obsidian: [official v1.15.1 release](https://github.com/obsidianmd/obsidian-releases/releases/tag/v1.15.1)
  and [desktop metadata](https://raw.githubusercontent.com/obsidianmd/obsidian-releases/master/desktop-releases.json).
- `obsidian-mcp`: [npm version metadata](https://registry.npmjs.org/obsidian-mcp/latest)
  and [source repository](https://github.com/StevenStavrakis/obsidian-mcp).
  npm reports 2.0.1 while the repository's latest tagged release is v2.0.0;
  npm is the version source here. No REST plugin is required for this server.
  [Optional setup and verification](OBSIDIAN_MCP.md) uses the pinned package.
- Caveman: [release metadata](https://api.github.com/repos/JuliusBrussee/caveman/releases/latest)
  and [vendored commit](https://github.com/JuliusBrussee/caveman/commit/b4ee71d557d96e3cbc14f88fa6e953a1362865f5).

Runtime acceptance is separate: successful initialize/list/call proves only the
actual tested package, configured root and operation. Release metadata alone
does not prove a connected host, real UI, product MCP or binary compatibility.
