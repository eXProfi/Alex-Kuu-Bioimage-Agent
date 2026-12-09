# task_0011 — Segmentation workbench: parameters, compare runs, QC and manual correction

## Status
planned

## Goal
Deliver the Segmentation tab of `docs/design/panel_segmentation_v1.png` so a
scientist can tune parameters, compare a child run with its parent, act on QC
findings and correct labels by hand with undo, saving the result as a child
run.

## Requirements
R-19; capability rows "Segment a plane" (full parameter panel), "Review QC
findings", "Correct labels manually", "Revise and compare runs"; journey J3;
workstation scenarios W1 and W2; controls C6–C9; depends on task_0002 (and on
task_0004 for the bioimage.io engine card to become selectable).

## Scope
Web tab S9: Engine & model cards (Cellpose, bioimage.io, Baseline) with
weights, licence, device, estimated runtime; Parameters form with validation
and inline help; Run segmentation, Run as child, Estimate diameter; Compare
runs with Split, Flicker, Difference and Contours-only modes and matched-object
statistics; QC findings table with thumbnails and suggested actions; Manual
correction tools (brush, eraser, fill, merge, split, polygon, pick label,
brush size) with a 50-step undo history; Save as child run; Tile progress grid;
Stage timings; Log. Backend: `qc` rules, `App.compare_runs` matching (IoU 0.5),
`App.import_labels`, tile progress events, diameter estimate.

## Acceptance
W1: on a run with an over-split cluster the finding zooms the viewer; merging
three labels, undoing and redoing works; saving creates a child run with one
fewer object, re-measured table, parent unchanged, lineage edge
"manual-edit". W2: running diameter 25 as a child of diameter 17 shows both in
Compare runs; Difference mode legend counts equal the backend matching report.
Invalid diameter 0 is rejected inline with the allowed range. Tile progress
and stage timings update live from events and equal the manifest timings.

## Contracts
`bia.compare/1` report; child-run manifest `edit_source` and `edits` summary.

## Checks
Backend tests for matching and QC rules on F2; Playwright W1 and W2 flows;
screenshot compared with the concept at 1920 × 1080; keyboard shortcuts M, S,
B, E, Ctrl+Z, Ctrl+Y.
UI work: original `panel_segmentation_v1.png` viewed; regions Engine & model,
Parameters, Compare runs, QC findings, Manual correction, Undo history, Tile
progress, Stage timings, Log.

## Risks
Browser label editing performance on large planes: edit at the analysis level
with a tiled label draft; limit editing to planes ≤ 4096 × 4096.

## Result
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0
