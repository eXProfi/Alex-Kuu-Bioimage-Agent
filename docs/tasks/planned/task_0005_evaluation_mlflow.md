# task_0005 — Runs & Provenance and Evaluation tab with MLflow tracking

## Status
planned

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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0
