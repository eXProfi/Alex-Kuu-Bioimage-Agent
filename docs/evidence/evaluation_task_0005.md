# Evaluation evidence — task_0005

## Frozen thresholds (recorded 2026-12-10, before any run on F3)

These rules were written into this file before the first segmentation of an F3
image. They are not changed after the numbers are known.

| Item | Frozen value |
|---|---|
| Ground truth | F3 = BBBC039 v1 (U2OS, Hoechst, CC0), the first 10 images of `metadata/test.txt`, pinned by SHA-256 in `src/bioimage_agent/groundtruth/f3_bbbc039.json` |
| Analysis plane | Whole 520 × 696 image, channel 0, level 0; engine defaults (`diameter_px` unset, `min_size_px` 15) |
| Matching | One-to-one assignment that maximises the summed IoU among pairs with IoU ≥ t (Hungarian, `scipy.optimize.linear_sum_assignment`), t ∈ {0.50, 0.55, …, 0.95} |
| Counting | Every ground-truth object and every predicted object counts, including objects that touch the image border; TP, FP and FN are summed over the 10 images before precision, recall, F1 and AP are computed |
| Metrics | precision = TP / (TP + FP); recall = TP / (TP + FN); F1 = 2TP / (2TP + FP + FN); AP_t = TP / (TP + FP + FN) (the Cellpose / DSB 2018 definition) |
| Floor | The **baseline** engine's F1 at IoU 0.5 on the 10 images is the quality floor |
| Gate | **Cellpose** (`nuclei`, Cellpose 3.1) F1 at IoU 0.5 on the same 10 images must be **strictly greater** than the floor |
| Reported, not gated | bioimage.io `affable-shark` 1.2 F1, AP and mean matched IoU on the same images |

Results follow below this section once the runs exist.

## Results on F3 (2026-12-10)

Report `eval_20261210T025532Z_b047c827` (`bia.eval/1`), produced by
`bia eval --gt f3 --segment-missing` against a run store that already held the
10 baseline runs; the command segmented the 20 missing Cellpose and
bioimage.io runs first. 10 images, 1128 ground-truth nuclei, no image missing.
Every run is a level-0 run without a parent, with engine defaults, on CPU.

| Engine (model) | F1@0.5 | AP@0.5 | AP@0.75 | Precision@0.5 | Recall@0.5 | Mean matched IoU | Predicted objects |
|---|---|---|---|---|---|---|---|
| baseline (`otsu-watershed`) — **floor** | **0.8788** | 0.7838 | 0.6677 | 0.9114 | 0.8484 | 0.8939 | 1050 |
| cellpose (`nuclei`, Cellpose 3.1.1.3) — **gated** | **0.9411** | 0.8888 | 0.8515 | 0.9864 | 0.8998 | 0.9275 | 1029 |
| bioimageio (`affable-shark` 1.2) — reported | 0.9161 | 0.8452 | 0.7898 | 0.9656 | 0.8715 | 0.9272 | 1018 |

**Gate: PASSED.** Cellpose F1@0.5 = 0.941122 > floor (baseline F1@0.5) = 0.878788.
The thresholds above were not changed after the numbers were known.

F1 against the IoU threshold (from the same report):

| IoU | 0.50 | 0.55 | 0.60 | 0.65 | 0.70 | 0.75 | 0.80 | 0.85 | 0.90 | 0.95 |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.879 | 0.864 | 0.847 | 0.833 | 0.823 | 0.801 | 0.763 | 0.697 | 0.557 | 0.288 |
| cellpose | 0.941 | 0.937 | 0.935 | 0.931 | 0.926 | 0.920 | 0.906 | 0.856 | 0.745 | 0.427 |
| bioimageio | 0.916 | 0.903 | 0.898 | 0.894 | 0.886 | 0.883 | 0.868 | 0.838 | 0.733 | 0.469 |

Per-image F1@0.5 (ground-truth count; predicted count per engine):

| Image | GT | baseline | cellpose | bioimageio |
|---|---|---|---|---|
| A09 s1 | 156 | 0.924 (158) | 0.974 (150) | 0.955 (152) |
| A12 s7 | 69 | 0.304 (23) | 0.619 (44) | 0.388 (29) |
| A16 s2 | 93 | 0.918 (90) | 0.967 (89) | 0.956 (87) |
| A22 s8 | 95 | 0.910 (94) | 0.951 (88) | 0.957 (93) |
| B02 s9 | 66 | 0.962 (65) | 0.969 (62) | 0.947 (67) |
| B04 s2 | 122 | 0.919 (113) | 0.948 (110) | 0.945 (113) |
| B05 s5 | 115 | 0.920 (109) | 0.969 (108) | 0.946 (107) |
| C07 s5 | 156 | 0.852 (154) | 0.960 (144) | 0.904 (136) |
| C14 s8 | 137 | 0.867 (133) | 0.955 (127) | 0.943 (128) |
| C23 s2 | 119 | 0.913 (111) | 0.938 (107) | 0.933 (106) |

A12 s7 is the outlier for every engine: a dense image where all three engines
merge touching nuclei (23–44 predictions for 69 annotated objects). It is kept
in the set; the frozen rules count every image.

### Independent parity check

The TP, FP and FN counts of the report were recomputed for every engine at IoU
0.5, 0.75 and 0.9 with Cellpose's own `cellpose.metrics.average_precision`
(Cellpose 3.1.1.3, independent implementation of the same matching) from the
stored `labels.ome.tif` of each run and the decoded masks. All 9 engine ×
threshold combinations are identical (for example baseline at 0.5: TP 957,
FP 93, FN 171; cellpose at 0.5: TP 1015, FP 14, FN 113). The probe
script and its output stayed in the task scratch directory; the unit tests in
`tests/product/test_evaluation.py` pin the metric definitions on hand-built label images.

## Runs & Provenance

- **Compare** (`App.compare_runs`, REST `GET /api/runs/compare`, CLI `bia compare`,
  MCP `compare_runs`): Cellpose child `run_20261210T025755Z_f13866a3`
  (`diameter_px` 25, `parent_run` = `run_20261210T025237Z_fd8dffcc`, automatic
  diameter 28.36 px) on F3 image A09 s1: relation `a-parent-of-b`, same input,
  150 → 150 objects (delta 0), Wasserstein distance of the area distributions
  3.073 px (areas in pixels, as the `area_px` column; F3 has no pixel size), 150 objects matched at IoU ≥ 0.5, mean IoU 0.985, 6 changed
  manifest keys, 69 unchanged. The lineage edge label reads
  `diameter_px 28.3557→25`.
- **Reproduce** from the Studio (button on the Runs tab) of the child run
  created `run_20261210T033352Z_cda0e39e`; the reproduce report states
  "labels sha256 identical" (`7c0f577b0489cec4…` on both sides). The e2e
  rerun on 2026-12-10 05:48 repeated it with the same verdict.
- **MCP**: `scripts/mcp_smoke.py` over stdio
  ([transcript](mcp_smoke_task_0005.json)) passed all 18 steps with seven tools
  in `tools/list` (6065 B of 8192 B; `initialize` 698 B). The `compare_runs` step
  compared an F2 baseline parent with a child (`diameter_px` 25): `bia.compare/1`,
  `a-parent-of-b`, 36 → 36 objects, Wasserstein 0.0 µm², 36 matched, response
  1307 B (budget 8192 B). `tests/product/test_mcp.py` proves the trimming path of a
  large comparison (bin edges dropped, `diff_truncated`) and that every result
  stays within the budget.

## MLflow tracking

- Configuration: `uv sync --extra tracking` (MLflow 3.18.1),
  `BIA_MLFLOW_URI=sqlite:///<scratch>/mlflow/mlflow.db`, `BIA_MLFLOW_UI_URL=http://127.0.0.1:5088`.
- The F3 report above is MLflow run `88ebf448e40b443c81bfad808d92ca91` in
  experiment `bioimage-agent` (tags `bia.kind=evaluation`, `bia.eval_id`,
  `bia.ground_truth=f3`; 63 metrics: `<engine>.f1_iouNN` and `<engine>.ap_iouNN` for
  the ten thresholds plus `<engine>.mean_matched_iou`; parameters `ground_truth`,
  `images`, `matching`, `gate.rule`, `gate.passed`; artifacts `report.json` and
  `report.csv`). Each evaluated segmentation run additionally receives its
  per-image `f1_iou50`, `ap_iou50`, `mean_matched_iou`, TP/FP/FN, the `bia.eval_id`
  tag and its error overlay under `evaluation/`.
- Every segmentation run is one MLflow run (tag `bia.run_id`, request and engine
  parameters, object count and stage timings, `manifest.json` and `overlay.png`).
  The tracking list showed 37 runs at the end of the session.
- Reconciliation: the two runs created by the stdio smoke (an embedded App that
  exits right after its last call) were missing in MLflow. With the server-start
  reconciliation the next `bia serve` logged
  `MLflow reconciliation logged 2 stored runs` (2026-12-10 03:21:40 UTC); a second
  start logged none. `test_mlflow_reconciles_runs_a_killed_process_did_not_log`
  covers the same path.
- UI proof: the MLflow UI (3.18.1) of the same store, opened with Playwright in
  the installed Chrome. [Runs of the experiment](evaluation_task_0005_mlflow_runs.png)
  (36 matching runs at capture time, including `eval_20261210T025532Z_…`) and
  [the evaluation run](evaluation_task_0005_mlflow_eval_run.png) (tags, metrics
  `baseline.f1_iou50` 0.878788 …, parameters). The Studio's "Open in MLflow"
  link opens `#/experiments/1/runs?workflowType=machine_learning`, the classic
  runs view (MLflow 3 otherwise opens the GenAI view).
- Host note: the `mlflow ui` command did not serve on this Windows machine
  (multi-worker start spawned workers that never listened; `--workers 1` stalled).
  The screenshot server was MLflow's own ASGI app (`mlflow.server.fastapi_app`)
  started under Uvicorn with the same store and artifact settings.

## Studio (Playwright, installed Chrome, 1920 × 1080)

`web/e2e/provenance.spec.ts`, run against `bia serve` (F3 store, MLflow on) and
a second server without F3: **4 passed** (runs and provenance with Reproduce;
evaluation; empty state; Images lineage mini graph). Each test checks keyboard
reachability of the panel controls (Tab order) and runs axe with no serious or
critical violation.

| Screenshot | Content |
|---|---|
| [evaluation_task_0005_runs.png](evaluation_task_0005_runs.png) | Runs & Provenance, full page (1920 × 1432) |
| [evaluation_task_0005_evaluation.png](evaluation_task_0005_evaluation.png) | Evaluation, F3 report |
| [evaluation_task_0005_empty.png](evaluation_task_0005_empty.png) | Evaluation without F3: how to attach it |
| [evaluation_task_0005_images_lineage.png](evaluation_task_0005_images_lineage.png) | Images tab, run lineage mini graph |
| [evaluation_task_0005_mlflow_runs.png](evaluation_task_0005_mlflow_runs.png) | MLflow UI, runs of `bioimage-agent` |
| [evaluation_task_0005_mlflow_eval_run.png](evaluation_task_0005_mlflow_eval_run.png) | MLflow UI, the evaluation run |

### Region-by-region comparison with the concept

Concept: [panel_runs_evaluation_v1.png](../design/panel_runs_evaluation_v1.png).
The concept shows both tabs as one tall board; the product splits it into the
Runs & Provenance tab and the Evaluation tab, which the concept's tab bar also
names.

| Concept region | Product | Difference and reason |
|---|---|---|
| Run history with All/Succeeded/Failed/Cancelled chips and search | Same columns (run, image, engine/model, key params, objects, status, duration, device, parent), chips with counts, search, selected row highlighted | Cancelled jobs appear as rows (they store no run); image names are BBBC039 file names, truncated with a tooltip |
| Lineage graph with parent/current/derived/manual-edit legend and labelled edges | Same roles and colours, edge label from the manifest diff (`diameter_px 28.3557→25`), nodes are buttons, "Open in Images" | The real family has two nodes; the layout places generations in columns |
| Manifest diff with schema badge, two panes, removed/added lines, "Unchanged keys (N)" | Same, plus "Compare with" to choose any run (default: parent) | Keys are flattened dotted paths of `bia.run/1` |
| Reproducibility check: command → new run → "labels sha256 identical" | Same chain with copy button and the real verdict | — |
| Environment table | Python, library versions, device and platform from the manifest | No container digest row: the run manifest records none |
| Evaluation header with F3 chip | Title, set chip, report selector, Evaluate button (disabled with the reason when F3 is absent) | Report selector added: reports are append-only |
| F1 vs IoU chart, three engines | Same | Y axis 0–1 so the 0.95 drop stays visible |
| Metrics table with best F1 highlighted | Same columns plus Pred/GT; the matching rule printed under it | Fixed three decimals |
| Per-image F1 heatmap with Mean column | Same; cells are buttons that choose the overlay | Image labels shortened to well and site (A09 s1) |
| Error overlay with TP/FP/FN legend | Overlay PNG of the selected engine and image with counts in the legend | No scale bar: BBBC039 states no pixel size |
| Frozen-before-run note | Rule, floor value and verdict chip | — |
| MLflow experiment table and "Open in MLflow" | Recent MLflow runs with F1/AP and key params, the report's own MLflow run ID, link | Rows without F1 are segmentation runs |
| Object count drift | Line chart of object counts of runs on the same image | Includes every engine's runs on that image |
| Area distribution comparison with Wasserstein chip | Overlaid histograms of reference and current run, chip, matching line | Unit px (pixel count, as `area_px`) when a run has no pixel size |
| Exports: RO-Crate (optional), CSV, JSON report | JSON (`bia.eval/1`) and CSV downloads | RO-Crate omitted (marked optional in the concept; no RO-Crate contract exists yet) |

## Commands

```text
uv sync --extra tracking
bia fixtures fetch f3                      # 20 files read by HTTP range requests, all SHA-256 verified
bia eval --gt f3 --segment-missing         # report, CSV, overlays; MLflow run when BIA_MLFLOW_URI is set
bia compare run_20261210T025237Z_fd8dffcc run_20261210T025755Z_f13866a3
python scripts/mcp_smoke.py                # stdio, transcript in mcp_smoke_task_0005.json
pnpm --dir web exec playwright test e2e/provenance.spec.ts   # BIA_E2E_CHANNEL=chrome
```
