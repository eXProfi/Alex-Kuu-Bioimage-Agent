# Segmentation workbench evidence — task_0011

Recorded 2026-12-10 against a live `bia serve` (port 8791, its own `BIA_HOME`),
the production web build (`pnpm --dir web build`) and installed Chrome
(`BIA_E2E_CHANNEL=chrome`). Every number below was read from a real run, the
REST API, the CLI or the MCP server; nothing is mocked.

## Data and runs

| Item | Value |
|---|---|
| W1 image | `file:demo/f2_synthetic.ome.tif` (F2 synthetic nuclei, 256 × 256, 0.5 µm/px) |
| W1 parent | `run_20261210T090319Z_3cc1bdc2` — baseline, diameter 5, 42 objects; QC: over-split #13–#15 ("3 labels"), over-split #36, #37 ("2 labels"); #14 (25 px) was also reported tiny until the follow-up fix below, which leaves fragments of an over-split cluster to its merge |
| W1 child | `run_20261210T090846Z_501eb43e` — `manual-edit`, 40 objects, `edits` = merge 1 · split 0 · paint 0 · erase 0 |
| W2 image | `file:demo/f2_1024.ome.tif` (F2 synthetic nuclei 1024 × 1024, 576 nuclei) |
| W2 parent | `run_20261210T090339Z_60e1d485` — Cellpose `nuclei`, diameter 17, 576 objects, 6 × 6 = 36 tiles |
| W2 child (final run) | `run_20261210T093705Z_3c2906df` — Cellpose, diameter 25, `parent_run` = the d17 run, 576 objects, 4 × 4 = 16 tiles |

Saving identical labels again returns the existing `manual-edit` child
(`App.import_labels` is idempotent by label SHA-256), so every W1 rerun after
the first resolves to `…501eb43e`; the first save created it.

## Playwright (Chrome, 1920 × 1080)

`pnpm exec playwright test e2e/segmentation.spec.ts` with
`BIA_URL=http://127.0.0.1:8791 BIA_E2E_CHANNEL=chrome` → **3 passed (1.4 min)**.

**W1** — over-split finding, merge, undo/redo, save:

- The QC row shows "3 labels" and a 96 px thumbnail. Clicking it zooms the
  editable pane to 1119 %, from 180 % when fitted (assertion: more than 1.5× the
  fitted zoom).
- `M` merges #13–#15. History shows 1 step and counts "merge 1 · split 0 ·
  paint 0 · erase 0". `Ctrl+Z` returns to 0 steps, `Ctrl+Y` restores 1, and the
  QC row shows "applied".
- Save as child run opens "Child run …501eb43e · manual edit". Lineage edge:
  `edit_source` = `manual-edit`, change "manual-edit 1 merge".
- Child: `object_count` = 42 − 2 = 40, `edit.removed_count` = 2,
  measurements `total` = 40. The parent manifest and its object count are
  unchanged.
- Difference legend: added 0 · removed 0 · merged **1** · split 0. Stats:
  "42 vs 40 objects · IoU-matched 39 · merged 1 · split 0". Both are equal to
  `GET /api/runs/compare` (matched 39, merged 1).

**W2** — diameter 25 as a child of diameter 17:

- Estimate diameter fills 11.8 px (Cellpose size model). On a shared CPU this
  took 30–136 s across runs.
- Diameter 0 is rejected inline. The field shows "Allowed range: 3–300 px",
  sets `aria-invalid`, and disables Run as child. REST returns 422 with
  "must be between 3 and 300 px, got 0".
- Diameter 25 → Run as child opens "Child run …3c2906df · Cellpose · diameter
  25" next to "Parent run …60e1d485 · diameter 17".
- Tile values seen by a MutationObserver on `tile-count` during the run:
  `36 / 36 tiles` (the parent before the job), `8 / 16 tiles` (live),
  `16 / 16 tiles` (final). The final total equals the manifest
  `effective_params.tiles.total` = 16.
- Live stage-timings table: rows appeared one stage at a time. The final live
  values equal the manifest timings exactly:

| Stage | Live table (s) | Manifest (s) |
|---|---|---|
| fetch | 0.013096 | 0.013096 |
| normalize | 0.018898 | 0.018898 |
| segment | 8.613896 | 8.613896 |
| postprocess | 0.020777 | 0.020777 |
| measure | 2.01667 | 2.01667 |
| write | 0.376232 | 0.376232 |

- Difference legend equals `bia.compare/1` matching: matched 576, added 0,
  removed 0, merged 0, split 0. Stats: "576 vs 576 objects · IoU-matched 576 ·
  merged 0 · split 0".
- Flicker, Pause, Contours only and Split were all exercised.

**Shortcuts, keyboard and accessibility:**

- `B`, `E`, `F`, `M`, `S`, `P` and `I` set `aria-pressed` on their tools, and
  `Escape` returns to Navigate. `]` and `[` change the brush size.
- A brush stroke records "paint 1", and the Undo button reverts it.
- The Tab walk reaches, in order: the engine card, Diameter, Run segmentation,
  Run as child, Estimate diameter, Split, the label pane, a QC "Zoom to" row,
  Brush and Save as child run.
- axe (WCAG 2 A/AA) found no serious or critical violations.

## Screenshots compared with the concept

Concept: `docs/design/panel_segmentation_v1.png`. Implementation:
`segmentation_task_0011_w1.png`, `segmentation_task_0011_w1_difference.png`,
`segmentation_task_0011_w2.png` and `segmentation_task_0011_w2_difference.png`
(1920 × 1080 viewport, full page).

| Region | Concept | Implementation | Difference and reason |
|---|---|---|---|
| Engine & model | Three radio cards: Cellpose, bioimage.io, Baseline with weights, licence, device, est. runtime | Same three cards, `radiogroup`, real versions, weights SHA, licence, device and est. runtime = median duration of past runs | The bioimage.io self-test badge is shown as "ready" from the engine status, not a separate "Model self-test passed" badge |
| Parameters | Two-column fields with info icons, Run segmentation, Run as child of …, Estimate diameter, "Changes create a new run" | Same layout and buttons with `Ctrl+Enter` / `Ctrl+Shift+Enter` hints, inline range errors, µm conversion of the diameter, "Use parameters of …run" | Normalisation is two fields (low, high) and tile is "overlap + tile 224 px", the parameters the engines actually take; the concept's 512 px tile is not a Cellpose 3 setting |
| Compare runs | Split / Flicker / Difference / Contours only, parent and child panes with scale bar and zoom, legend with counts and match statistics | Same modes, panes titled "Parent run … · diameter 17" / "Child run … · diameter 25", scale bars, zoom controls, legend with counts and "N vs M objects · IoU-matched · merged · split" | The concept's legend has no numbers per colour; the implementation puts the backend counts next to each colour (task acceptance) |
| QC findings | Object, preview thumbnail, issue, metric, suggested action button | Same columns; metric from the backend (`3 labels`, `25 px`, `edge touch`, `N× background`); action buttons Merge / Split / Delete / Ignore; "applied" chip after the edit | Issue column also shows the backend explanation line |
| Manual correction | Toolbar Brush, Eraser, Fill, Merge, Split, Polygon, Pick label, brush size | Same tools with key hints, Navigate tool first, brush size with `[` `]`, picked labels and Merge/Delete picked | Navigate was added so panning never edits labels |
| Undo history | Two-column numbered list with time stamps, Save as child run (manual-edit) | Same two-column list (applied / undone / current, clickable), Undo/Redo with shortcuts, edit counts, Save as child run and Discard | — |
| Tile progress | Grid of tiles, percentage, done / in progress / queued | Same grid, percentage, `done / total tiles`, legend and grid size; one-pass engines show a note instead | — |
| Stage timings | Stacked bar, per-stage seconds and share, total | Same stacked bar (full width after the per-mille fix), seconds, share and total, source "live · job …" or "run manifest" | — |
| Log | Time-stamped stage lines | `run.log.jsonl` of the open run plus live job lines (queued, started, stage, tiles, finished) | — |

The Russian layout was also checked during development: there was no overflow
and no clipped labels. The catalogs stay in sync (`check-catalogs: OK, en=839
ru=839 keys`).

## CLI

With `BIA_HOME` set to the proof home:

- `bia compare run_20261210T090319Z_3cc1bdc2 run_20261210T090846Z_501eb43e --json`
  → `relation` a-parent-of-b, `object_count_delta` −2, matching matched 39 ·
  merged 1 · split 0 · added 0 · removed 0 (exit 0).
- `bia estimate-diameter file:demo/f2_synthetic.ome.tif --json` → `diameter_px`
  11.888, `suggested_px` 11.9, method `cellpose-size-model`, 27.9 s (exit 0).
- `bia segment file:demo/f2_synthetic.ome.tif --engine cellpose --diameter 0 --json`
  → `INVALID_ARGUMENT`, field `params.diameter_px`, "must be between 3 and 300
  px, got 0" (exit 2).

## MCP

- `scripts/mcp_smoke.py --offline --url http://127.0.0.1:8791/mcp --demo-data-cmd ".venv/Scripts/bia.exe demo-data --json"`
  → `passed: true`, all 23 steps PASS.
- SDK probe (streamable HTTP, `mcp.Client`; it does `initialize`, `tools/list`
  and real `tools/call`):
  - `segment {ref: file:demo/f2_1024.ome.tif, engine: cellpose, diameter_px: 0}`
    → `is_error` true, `INVALID_ARGUMENT`, field `diameter_px`,
    "Invalid diameter_px: must be between 3 and 300 px, got 0.", with a recovery
    hint.
  - `compare_runs` on the W2 pair: 1412 B. Matching matched 576, split 0,
    merged 0, added 0, removed 0.
  - `compare_runs` on the W1 pair: 2678 B. Matching matched 39, merged 1.
  - Both `compare_runs` results are within the 8192 B `COMPARE_BUDGET`.

## Backend tests

`pytest tests/product` → 369 passed (372 after the follow-up fixes). These include the task_0011 matching
categories (split, merged, added, removed) and QC rules on F2 in
`tests/product/test_workbench.py`, where the over-split metric is "3 labels"
and the tiny metric is "4 px".

## Follow-up fixes after verification (2026-12-10)

Re-checked against a live `bia serve` (port 8871, scratch `BIA_HOME` holding the
verifiers' runs), the production build and installed Chrome.

| Defect | Fix | Re-run result |
|---|---|---|
| First canvas press scrolled the page; the click hit another label | `focus({ preventScroll: true })`; a click acts on the plane point mapped at pointer-down | New e2e "Editing robustness": first Pick-label press on a fresh page picks the label under the pointer, `scrollY` stays 0 |
| Edits during an in-flight save were lost | Draft read-only while saving (`saving` state, notice "Saving the child run…"); discard only if the draft is unchanged | 2048² save took 17 s; Brush and Undo `aria-disabled`, a second merge and Ctrl+Z refused; child `edits` merge 1, no banner, nothing lost |
| Stroke left open by Escape / tool switch / run switch | `setTool` and the pane's tool `cancel` hook end the stroke; pointer-up ends it on the draft it began on; `beginStroke` drops a leftover stroke | Escape mid-stroke: 0 steps, pixel (600,600) background; job finishing mid-stroke: Undo enabled, interrupted pixels gone |
| Discard left the editor on "Loading…" | Draft-load effect also depends on `draftRun`/`draft` | 8 s after Discard: Brush enabled, empty status line; e2e paints again after Discard |
| Enter on a focused button merged | Enter/Space/Delete/Backspace on a control stay with the control | Enter on "Zoom in": 22 % → 28 %, counts merge 0 |
| 1 px brush missed off-centre clicks | The pixel under the pointer is always painted | Offsets 0.9, 0.5, 0.1 all paint pixel (1024, 1024) |
| Pick/merge repainted the whole plane | Per-label bounding boxes in `LabelDraft`; merge, delete and highlight repaint scan only those boxes | 4096²: pick clicks and merge have no long task (were 345 ms and 804 ms); 2048²: none (were 136 ms and 289 ms) |
| Run-button key chips touched the label and joined the accessible name | `aria-hidden` on chips of buttons with `aria-keyshortcuts`; 6 px separation | Run segmentation reads "Run segmentation"; chips separated in the screenshot |
| REST and MCP worded the diameter rejection differently | `invalid_value_message` shared by REST, MCP and CLI | 0, 2, 300.5: identical code, message "Invalid diameter_px: must be between 3 and 300 px, got 0." and recovery; fields `params.diameter_px` / `diameter_px` |
| First tile event throttled away; progress trailed the tile count | First and last tile report of a grid always published; during a grid the tile report carries the progress | f2_1024 d20: `0/25` at 0.03 s (segment start), each event pairs `done` with its progress, final timings equal the manifest |
| Tiny finding inside an over-split cluster suggested delete | Tiny skips over-split cluster members | W1 parent: only the two over-split findings; F3 baseline: no tiny label inside a cluster |
| Chained convex pairs formed a non-convex cluster | Pairs join most convex first, only while the cluster solidity stays ≥ 0.9 | L-shaped chain: cluster #9, #10 (solidity 1.00) instead of #9–#11 (0.79) |

Playwright `e2e/segmentation.spec.ts`: W1, W2, shortcuts and editing robustness
pass. The first stroke on a 4096² plane still has one ~200 ms long task, a
one-off `drawImage` upload of the full-plane layer; later strokes have none.

## Limitations

- On F2 the d25 child matches the d17 parent one to one: the nuclei are well
  separated, so all Difference categories are 0 for W2. A non-zero Difference
  (merged 1) is proven on the W1 manual-edit pair.
- The Cellpose size-model estimate runs on the CPU. It took 30–136 s per call on
  this shared machine, which is why the W2 test has a 10 min budget.
- Merging three labels removes two objects. The card's "one fewer object" is
  read as the delta of the merge, which is −2.
