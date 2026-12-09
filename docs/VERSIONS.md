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

## Product runtime (Bioimage Agent Studio, task_0002)

Locked versions of the product, read on 2026-12-09 from `uv.lock` (Python,
resolved for Python 3.12, CPU PyTorch index) and `web/pnpm-lock.yaml` (web).
The lockfiles are the source of truth; this table names the packages that
matter for behaviour, provenance and licences ([THIRD_PARTY](../THIRD_PARTY.md)).

| Component | Locked version | Meaning |
|---|---|---|
| Python | 3.12 (`requires-python >=3.12,<3.13`) | Product interpreter; uv installs it for `.venv`, the image uses `python:3.12-slim-bookworm`. |
| uv | 0.11.26 | Produced `uv.lock`; pinned in `docker/Dockerfile.cpu` as `ghcr.io/astral-sh/uv:0.11.26` with index digest `sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5`. |
| Cellpose | 3.1.1.3 | Default engine, `nuclei` model. |
| Cellpose `nuclei` weights | `nucleitorch_0` SHA-256 `89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303`; `size_nucleitorch_0.npy` SHA-256 `a79107c9f284b569dd65f3a7363014d613a3403241c062822f07b6f026b4d3ef` | Downloaded by Cellpose 3.1.1.3 from `https://www.cellpose.org/models/` on 2026-12-09; the image build verifies both hashes. |
| PyTorch | 2.15.0+cpu | From `https://download.pytorch.org/whl/cpu`; CUDA profile arrives with task_0008. |
| NumPy, SciPy, scikit-image | 2.0.2, 1.18.1, 0.26.0 | Arrays, baseline engine, measurements. |
| pandas | 3.1.2 | Measurement tables. |
| zarr, numcodecs, fsspec, aiohttp | 3.4.2, 0.17.1, 2026.9.0, 3.14.5 | Remote and local OME-Zarr (NGFF 0.4, zarr v2 layout). |
| tifffile, imagecodecs, Pillow | 2026.4.11, 2026.3.6, 13.0.0 | TIFF/OME-TIFF, compression, PNG. |
| opencv-python-headless, fastremap, fill-voids | 5.1.0.95, 1.21.0, 2.1.2 | Cellpose dependencies. |
| FastAPI, Starlette, Uvicorn | 0.166.0, 1.10.0, 0.56.0 | Server and REST/WebSocket API. |
| mcp | 2.3.0 | Official MCP Python SDK. |
| Pydantic, pydantic-settings | 2.14.4, 2.16.4 | Domain models and settings. |
| httpx, Typer, platformdirs | 0.29.0, 0.29.3, 4.14.10 | HTTP client, CLI, data directory. |
| Ruff, pytest, jsonschema | 0.17.6, 9.2.0, 4.26.0 | Development group only (not in the image). |
| Node.js | 22.12 or newer (`engines`); image build stage `node:24-bookworm-slim`; development machine 24.22.1 | Web build only; not in the runtime image. |
| pnpm | 10.34.0 (`packageManager`, through Corepack) | Web dependency manager. |
| React, React DOM | 19.3.1 | Web UI. |
| OpenSeadragon | 6.1.1 | Image and label viewer. |
| Apache ECharts, ZRender | 6.1.0, 6.1.0 | Charts. |
| TanStack Query, Table, Virtual | 5.108.7, 9.3.1, 3.14.33 | Server state and the measurement table. |
| i18next, react-i18next | 27.2.11, 18.0.3 | English and Russian catalogs. |
| zustand, lucide-react | 5.1.0, 1.89.0 | Presentation state, icons. |
| `@fontsource/inter`, `@fontsource/jetbrains-mono` | 5.3.1, 5.3.1 | Bundled fonts. |
| Vite, TypeScript, Vitest | 8.4.2, 7.0.2, 5.1.2 | Web build and unit tests. |
| Playwright, `@axe-core/playwright` | 1.65.2, 4.14.1 | Screenshots and accessibility scan. |

The Docker Hub tags `python:3.12-slim-bookworm` and `node:24-bookworm-slim`
could not be checked against Docker Hub from the development machine on
2026-12-09 (its TLS certificate failed verification there); the first image
build records their digests.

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
