# task_0005 — Runs & Provenance and Evaluation tab with MLflow tracking

## Status
done

## Goal
Deliver the Runs & Provenance tab with Evaluation: run history, lineage graph,
manifest diff, reproducibility check, evaluation against ground truth and
MLflow logging, as in `docs/design/panel_runs_evaluation_v1.png`.

## Requirements
R-11; capability row "Compare and evaluate runs"; journey J4; depends on
task_0002.

## Scope
`bia eval`, MCP tool `compare_runs`, `tracking` module with the MLflow file
store, fixture F3 download script and checksum file, web tab S11 (Run history
with filters, Lineage graph, Manifest diff, Reproducibility check and
Environment, F1-vs-IoU chart, metrics table, per-image heatmap, error overlay,
MLflow table, object count drift, area comparison, exports), the Overview
lineage mini graph.

## Acceptance
At activation choose F3: an annotated fluorescence nuclei set whose licence
allows redistribution of a 10-image subset (candidate: a Broad Bioimage
Benchmark Collection nuclei set; verify licence first). Freeze thresholds
before the run: baseline engine F1-score at IoU 0.5 recorded as the floor;
Cellpose must exceed the floor on the same images. `compare_runs` reports
object-count delta and the Wasserstein distance between area distributions
for a parent and a child run. With `BIA_MLFLOW_URI` set, each run appears in
`mlflow ui` with params, metrics and the overlay artifact.

## Contracts
`bia.eval/1` JSON report; MLflow experiment name `bioimage-agent`.

## Checks
Metrics on F3 for baseline and Cellpose; MLflow UI screenshot viewed.
UI work: original `panel_runs_evaluation_v1.png` viewed; Playwright screenshot
of the tab at 1920 × 1080 compared region by region; W4 walked with real runs.

## Risks
Ground-truth label conventions differ (touching objects, border objects);
document the matching rules.

## Result
Done 2026-12-10. F3 chosen at activation: 10 BBBC039 test-split images with
instance masks (CC0, licence verified on the dataset page), fetched by
`bia fixtures fetch f3` and pinned by size and SHA-256 in
`src/bioimage_agent/groundtruth/f3_bbbc039.json`; nothing binary is committed.
Thresholds frozen before the first F3 run (`docs/evidence/evaluation_task_0005.md`):
default-parameter runs, one-to-one Hungarian matching on IoU, every object
counted; Cellpose F1@0.5 must exceed the baseline floor.

| Engine | F1@0.5 | AP@0.5 | AP@0.75 |
|---|---|---|---|
| baseline (floor) | 0.879 | 0.784 | 0.668 |
| cellpose | 0.941 | 0.889 | 0.852 |
| bioimageio | 0.916 | 0.845 | 0.790 |

Gate passed. An independent re-implementation of the matching and Cellpose's
own `average_precision` reproduce every TP/FP/FN count; `compare_runs` object
delta and Wasserstein distance equal scipy on the CSV areas. Delivered:
`evaluation`, `tracking` (Tracker port; MLflow 3.18 as the optional `tracking`
extra with a sqlite store, background logging and reconciliation of runs a
short-lived process could not log), `bia eval`, `bia compare`, MCP
`compare_runs` (`bia.compare/1`, at most 8 KiB, tools/list 6065 B), lineage,
history and reproduce-report endpoints, the Runs & Provenance and Evaluation
tabs and the Images-tab lineage panel (en/ru), viewed and compared region by
region with `panel_runs_evaluation_v1.png` (RO-Crate export, optional in the
concept, not built). MLflow UI shows params, metrics and overlay artifacts
(screenshots viewed; `mlflow ui` itself does not serve on this Windows host, so
the same store was served by MLflow's ASGI app). Verifiers found ten defects,
all fixed (same-run compare rejected, trimmed compare payload valid against its
schema, auto-selection limited to default parameters, sparse IoU matrix for
large object counts, tracking status not blocked by reconciliation, engine-aware
MLflow params column, localized matching note, download names). The build gate
and CI test job now install the `tracking` extra so MLflow tests run; the lock
moves `cryptography` from 51.0.1 to 50.0.2 because MLflow caps it. Gate:
`build_product.py` 9/9 (pytest 316), Playwright provenance spec 4/4 with axe.
NO_PRIMARY_PROGRESS_CYCLES: 0
