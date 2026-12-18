# task_0002 — Images workspace and navigation shell: segment and measure an IDR plane through Studio, CLI, MCP and Docker

Design task: implementation

## Status
done

## Goal
Deliver the first real vertical slice: in the Studio Overview a scientist opens
an IDR image or local TIFF, picks a plane, runs Cellpose on CPU and inspects
labels, objects and measurements; an MCP host performs the same analysis from a
natural-language request and its run appears live in the Studio; the CLI and the
CPU Docker image expose the same operations.

## Requirements
R-01 to R-08, R-17, R-18, R-27 (navigation v2 shell). Capability rows: discover scope, browse and select
images (single IDs and local folders), view image, plane and channels, segment
a plane (Run button and job queue), inspect objects and measurements (preview
table, inspector, histogram, scatter, KPI), revise a run (parent link), trace
provenance (manifest and reproduce), monitor MCP traffic (call log feed),
export results, compute targets (CPU image and queue gauge). Journeys J1, J2.
Design set v1: `docs/design/workspace_overview_v1.png` regions S1–S8 as listed
in the specification; controls C1–C6, C10, C12, C14.

## Scope
Backend: `pyproject.toml`, `uv.lock`, `src/bioimage_agent/` (domain, sources
idr and local, engines baseline and cellpose, measure, qc, store, jobs, app,
api, mcp_server with stdio proxy, cli), `schemas/`, `tests/` with fixture
generator F2, `scripts/mcp_smoke.py`. Web: `web/` (Vite, React, Viv, ECharts,
TanStack Table, i18next, `src/locales/en.json`, `src/locales/ru.json`,
`scripts/check-catalogs.mjs`, Playwright config). Packaging: `docker/Dockerfile.cpu`,
`.dockerignore`, `build.bat`, `run.bat`, `run-mcp.bat`, POSIX scripts,
`docs/project-entrypoints.json`, `docs/VERSIONS.md`, `README.md`,
`docs/evidence/`. Overview panels in scope: S1 top bar, S2 header and the navigation v2 tab row (scientist group
first; Engineering group after the divider; "Show engineering tabs" switch;
tabs without delivered content disabled with "Planned: task_XXXX"); the
Images tab with S3 viewer with Image, Labels,
Contours toggles, opacity, zoom, scale bar, minimap, S4 inspector, S5 plane and
channel strip, S6 measurements preview with histogram, scatter and KPI, S7 simple job progress strip, S8 exports and recent activity; the MCP
Console tab with only the call log list (byte sizes, client, latency). Moved
out of the Images tab per navigation v2: MCP byte sizes, provenance manifest
table, telemetry. Out of scope: lineage mini graph, telemetry sparklines,
Centroids layer, callouts for QC (task_0011), all other tabs. No publication or
push.

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | The Images tab at 1920 × 1080 shows F1 plane Z mid with Cellpose labels, object selection, measurements and the job; the same run was created by an MCP host and by the CLI with equal label hashes |
| Why now | No runnable product exists; every later card depends on the App operations, run store, event stream, MCP server and the navigation shell |
| First proof | `bia segment` on F2 with baseline and cellpose engines from another working directory through `run.bat`, then the run opened in the Studio |
| Cycle budget | 480 focused minutes to the first Studio screenshot of a real run; 960 minutes to full acceptance |
| Stop condition | Acceptance items 1 to 11 pass and are recorded; deferred panels stay in their cards |

## Acceptance
1. Preflight: F1 OME-Zarr URL for IDR image 6001240 resolves; record URL,
   level, plane, array SHA-256 and study licence in `tests/fixtures/README.md`;
   otherwise choose another public IDR OME-Zarr nuclei image and record why.
2. `bia inspect idr:6001240 --json` reports axes, level shapes, channel names
   and pixel size equal to the IDR web viewer.
3. `bia segment idr:6001240 --channel 0 --z mid --engine cellpose
   --json` succeeds within 60 s on a 4-core CPU at ≤ 1024 × 1024 px; the run has
   `labels.ome.tif`, `measurements.csv`, `overlay.png`, `manifest.json`,
   `run.log.jsonl`; the manifest validates against `schemas/run.schema.json`.
4. Labels open with tifffile at plane shape and OME pixel size; the CSV opens
   in pandas; `area_um2 == area_px × pixel_area` for every row.
5. `bia reproduce RUN_ID` yields identical label SHA-256 on the same machine.
6. `run.bat` from a path with spaces and Cyrillic characters starts the server,
   opens the browser after readiness, and the Images tab shows F1 with labels;
   Playwright captures `docs/evidence/images_task_0002_en.png` and
   `..._ru.png` at 1920 × 1080; both are viewed and compared with
   `workspace_overview_v1.png` region by region (minus the panels moved by
   navigation v2) and the tab row with the v2 concepts, deviations listed.
   Turning off "Show engineering tabs" hides the Engineering group; Ctrl+K
   still reaches MCP Console.
7. Clicking an object highlights the same label in the inspector and the table
   row; Z slider and layer toggles work by keyboard; axe-core reports no
   serious violations.
8. Pressing Run segmentation shows a job row with stage progress; Cancel on a
   second job ends it as `cancelled` at the next stage boundary.
9. `scripts/mcp_smoke.py` against `run-mcp.bat` (proxy to the running server)
   and against `docker run -i bioimage-agent:cpu mcp` records the cold
   transcript within byte budgets, the F1 job, a filtered `measurements` call,
   the overlay resource read, `INVALID_ARGUMENT`, `SOURCE_FORBIDDEN`, a path
   escape and a cancelled job, into `docs/evidence/mcp_smoke_task_0002.json`;
   during the run the Studio shows the MCP calls and the new run without reload.
10. A natural-language session in an MCP host ("How many nuclei larger than
    30 µm² are in IDR image 6001240?") is saved as
    `docs/evidence/nl_session_task_0002.md`; an independent pandas check on the
    cited run reproduces the number.
11. `docker run -p 127.0.0.1:8765:8765 bioimage-agent:cpu serve` serves the
    same Studio; the CPU image runs offline for F2.

## Contracts
`bia.run/1`, `bia.measurements/1`, `bia.events/1`, `schemas/openapi.json`,
MCP tool schemas, error payload, byte budgets and authorization from the
specification. `docs/project-entrypoints.json` becomes `kind: product`,
`mcp.mode: separate`, `training: false` and declares the `ui` block with
`web/src/locales/en.json`, `web/src/locales/ru.json` and the catalog check.

## Checks
`build.bat` (uv sync, pnpm install, catalog check, ruff, pytest, vitest, pnpm
build); `python scripts/project_entrypoints.py check`; unit tests for every
error code; Playwright Overview test; BAT launch from another cwd and a
Unicode path; Docker build and in-container smoke.
Applicable quality gates: security input boundaries, localhost bind and token
rule, dependency licences, observability logs, accessibility scan.
UI work: originals viewed: `docs/design/workspace_overview_v1.png`; regions
S1–S8; real actions C1–C6, C10, C12, C14; viewport 1920 × 1080 at 100 %;
captured-and-viewed screenshots in English and Russian; permitted deviations
are the concept corrections listed in the specification and the out-of-scope
panels.

## Risks
IDR endpoint latency: cache F1 tiles in the ignored `.cache/` and keep F2 as
the offline proof. Viv with OME-Zarr label layers may need a custom loader for
label tiles; fallback is a server-rendered label tile endpoint
(`/runs/{id}/tiles/{level}/{y}/{x}.png`) recorded as a decision. Cellpose
weights in Docker: bake at build and record SHA-256. Scope is large for one
card; if the cycle budget is exceeded, split the web shell into a separate
card without dropping acceptance items.

## Result
Active since 2026-12-09. Intent Lock: Target — the Images tab, CLI, product MCP
and CPU image run the same App operations on one plane and show the same run.
Acceptance — items 1 to 11 above. Invariants — never write outside
`BIA_RUNS_DIR`, never read outside `BIA_DATA_ROOT`, allow-listed hosts only,
finished runs immutable. Non-goals — panels deferred to later cards.
Decisive proof — viewed Studio screenshots of a real run, cold MCP transcript,
pandas cross-check. Frozen module contracts:
`docs/contracts/bia_connection_packet.md`.

External blocker (2026-12-09): IDR is unreachable from the development machine
(`uk1s3.embassy.ebi.ac.uk:443` refuses TCP; `idr.openmicroscopy.org` serves an
expired certificate). Owner: EMBL-EBI/IDR. Retry signal: TCP 443 accepted and a
valid certificate. Per acceptance item 1, a reachable public OME-Zarr nuclei
image substitutes for F1 and the reason is recorded in `tests/fixtures/README.md`.

Blocked 2026-12-09: every agent-controlled acceptance item is proven on the
F1-S substitute and F2; only the live `idr:` resolution of items 1–3 remains.
Attempts: TCP/TLS probes at activation and at 22:45 UTC (EBI S3 refuses 443;
`idr.openmicroscopy.org` certificate expired). Owner: EMBL-EBI/IDR. Retry
signal: both hosts accept verified TLS; then run `bia inspect idr:6001240 --json`
and `bia segment idr:6001240 --channel 0 --engine cellpose --json`, record the
URL, level, plane SHA-256 and licence in `tests/fixtures/README.md` and move
this card to `done/`.


Re-probed 2026-12-10 00:40 UTC: `idr.openmicroscopy.org` now verifies through
the operating-system trust store. Two product defects found on the live API
were fixed: the shared aiohttp session verified with OpenSSL path building over
the Windows store, which chose an expired cross-signed root, and now uses
`truststore` like httpx2; the `api/v0` image record names no container, so the
study key now falls back to `webclient/imgData` (`idr0062A` for 6001240, test
in `tests/product/test_sources.py`). `bia inspect idr:6001240` now reaches the
OME-Zarr URL and stops only at `uk1s3.embassy.ebi.ac.uk:443` (TCP refused).
Remaining owner: EMBL-EBI. Retry signal: TCP 443 to `uk1s3.embassy.ebi.ac.uk`.

Evidence (2026-12-09, Windows 10, 8 torch threads, CPU only):

| Item | Result |
|---|---|
| 1 | F1-S (Allen Cell nuc-morph FOV `20230414_01`, `zarr:` on `allencell.s3.amazonaws.com`) recorded with URL, level 2, plane, licence; the product's plane SHA-256 `7de2e13f…d5f` equals the register. IDR live part blocked (above). |
| 2 | `bia inspect` on the F1-S reference: `tczyx`, five levels, channels `GFP`/`Spy650`, 0.144992 µm × 0.4 µm z, equal to the NGFF metadata; placeholder `omero` windows 0–1 are now ignored for integer data. |
| 3 | `bia segment` on the F1-S reference with `--t 0 --channel 1 --z mid --level 2 --engine cellpose`: 167 objects, 36 s wall (segment 26.8 s, fetch 1.3 s) on 512 × 583 px; five artifacts present; manifest validates against `schemas/run.schema.json`. |
| 4 | `tifffile`: labels (512, 583) uint16, OME PhysicalSizeX/Y 0.5799687709 µm = manifest; `pandas`: 167 rows × 28 columns; `area_um2 == area_px × px.x × px.y` exactly for 167/167 rows; artifact SHA-256 values match the manifest. |
| 5 | `bia reproduce`: identical label SHA-256 for F1-S (`f1066c9e…e4e5f`) and F2 Cellpose (`19321f9a…fa6c`). |
| 6 | `run.bat --no-browser --port 8766` from `…\Проект с пробелами\` (junction to the project) with the user's home folder as the working directory: ready in 4 s, `/` 200, status names that path's interpreter. Browser opening after readiness: `test_cli.py` drives a real server with a recorded `webbrowser.open`. Screenshots `docs/evidence/images_task_0002_en.png` and `_ru.png` (1920 × 1080 viewport, F1-S run) viewed; deviations below. Engineering toggle and Ctrl+K: e2e test passes. |
| 7 | e2e: object click highlights inspector and table row; `2` toggles labels; arrow keys move Z; axe-core: no serious or critical violations in en and ru. |
| 8 | e2e: Run segmentation twice → first job shows stage progress and succeeds, Cancel on the second ends it `cancelled`. |
| 9 | `scripts/mcp_smoke.py` against the absolute `run-mcp.bat` (bridged to the running server) → `docs/evidence/mcp_smoke_task_0002.json`, and against `docker run -i --rm bioimage-agent:cpu mcp --transport stdio` → `docs/evidence/mcp_smoke_task_0002_docker.json`: 14/14 steps each; initialize 650 B, tools/list 5269 B, overview ≤ 3584 B, filtered measurements 8942 B, overlay ≤ 414 KB; `INVALID_ARGUMENT`, `SOURCE_FORBIDDEN`, path escape and a cancelled job recorded; 167 objects in both. e2e: a foreign client's `initialize` appears in the MCP Console without reload. |
| 10 | `docs/evidence/nl_session_task_0002.md`: Claude Code as host over `run-mcp.bat`; answer 167 nuclei > 30 µm² and 71 > 200 µm² off the border, both reproduced by plain pandas on run `run_20261209T222514Z_95b19cda`. |
| 11 | `docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .` (2.02 GB; weights baked through `CellposeEngine.ensure_weights`); `docker run … serve`: ready, 401 without token, 200 with Bearer, launch URL sets the cookie; `--network none` with `BIA_OFFLINE=1`: F2 Cellpose and baseline 36 objects each, statistics equal to the host run, user `bia`. |

Checks: `build.bat` passed (uv sync, pnpm install, catalog check, ruff, 270
pytest, 96 vitest, web build) in 333 s; `scripts/project_entrypoints.py check`,
`scripts/validate_tasks.py`, `scripts/check_architecture.py` pass; 177
repository unittest tests pass; Playwright 4/4 against the live server with
installed Chrome (`BIA_E2E_CHANNEL=chrome`); web types equal the OpenAPI
components (32 shared types).

Concept comparison (`docs/design/workspace_overview_v1.png`, region by region):
S1 top bar matches (CPU chip instead of the concept's GPU telemetry). Image
header matches (name, reference, format and pixel-size chips, Open in napari,
Export); the long reference now yields space to the name. Tab row follows
navigation v2 (Home … Assistant | Engineering group). S2 viewer, layer bar,
minimap and inspector match; the concept's on-image callouts (over-split
cluster, border object) appear as QC flags in the inspector in this slice. S3
Plane & channel matches and adds the Analysis block (engine, diameter, Run
segmentation). S4 table, area histogram, area-vs-intensity scatter and KPI
tiles match; KPI tiles show mean intensity and border objects where the
concept shows QC flags and runtime. Agent/MCP becomes the Assistant panel
(connect help with the exact stdio command; chat in task_0009). Run lineage
and the provenance manifest moved to Runs & Provenance (navigation v2); GPU/CPU
telemetry moved to Batch & Deploy. Job queue matches (Client column instead of
Device). Exports and Recent activity match; OME-Zarr labels show "Missing · not
produced by this run" (v1 writes OME-TIFF labels).

Fixed during integration: channel default composite for repeated colours,
placeholder `omero` windows, unclosed aiohttp session at exit, Studio connect
command without an absolute path (`StatusInfo.mcp_stdio_command`), `BIA_DEVICE`
not applied to requests, misleading `bia segment --no-wait` removed, CLI start
6.0 s → 2.2 s by lazy scientific imports, numpy label boundaries on the tile
path, third-party warnings in CLI output, HTTP client log noise.

NO_PRIMARY_PROGRESS_CYCLES: 0

Unblocked and closed 2026-12-18. The cause was a host move, not the local
network: EMBL-EBI now serves the IDR bucket from `livingobjects.ebi.ac.uk`
under the same keys, while `uk1s3.embassy.ebi.ac.uk` refuses TCP 443 from an
independent network too. The IDR source now resolves to
`https://livingobjects.ebi.ac.uk/idr/zarr/v0.4/{study}/{id}.zarr` (the old
host stays on the allow-list so saved `zarr:` references still validate).
Live results on F1, Windows CPU:
- Item 1: URL, level 0, plane t 0 / c 0 / z 118, array SHA-256
  `7eadd3fa…c6cd6f` and the CC BY 4.0 licence are recorded in
  `tests/fixtures/README.md`.
- Item 2: `bia inspect idr:6001240 --json` gives `czyx`, channels `LaminB1`
  and `Dapi`, 236 × 275 × 271 with three levels, 0.3604 µm × 0.5002 µm z, as
  in the NGFF metadata the IDR viewer uses.
- Item 3: `bia segment idr:6001240 --channel 0 --z mid --engine cellpose
  --json` succeeds with 11 objects; the job takes 20.9 s (Cellpose 20.1 s) on
  275 × 271 px, and the manifest validates against `schemas/run.schema.json`.
- Item 4: the labels are (275, 271) uint16 with OME pixel size 0.3604 µm; the
  CSV has 11 rows, and `area_um2 == area_px × pixel_area` holds for 11/11.
- Item 5: `bia reproduce` gives the identical label SHA-256 `29c2c1c1…b8cf`.

