# task_0011 — Segmentation workbench: parameters, compare runs, QC and manual correction

## Status
done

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
Done 2026-12-10 (`docs/evidence/segmentation_task_0011.md`, four screenshots
viewed and compared region by region with `panel_segmentation_v1.png`).
W1: on a baseline F2 run (42 objects) the over-split finding "3 labels" zooms
the pane; `M` merges #13–#15, Ctrl+Z and Ctrl+Y undo and redo; Save creates a
manual-edit child with `edits` merge 1, 40 objects (merging three labels
removes two), re-measured table, unchanged parent; the Difference legend shows
merged 1, equal to `compare_runs`. W2: Cellpose diameter 17 (576 objects, 36
tiles) and its diameter 25 child; Estimate diameter fills 11.8 px (Cellpose
size model); diameter 0 is refused inline with "Allowed range: 3–300 px" and by
REST, MCP and CLI with the same message; live tile progress (8 / 16, 16 / 16)
and stage timings equal the manifest. Shortcuts B E F M S P I, Escape, `[` `]`,
Ctrl+Z, Ctrl+Y; axe clean; Playwright W1, W2 and editing-robustness flows pass.
Parameters follow the engines' real settings (Cellpose 3 has no 512 px tile
option, so the concept's field became tile overlap). Verifiers found thirteen
defects, all fixed: first press no longer scrolls the page, saving locks the
editor until the child opens, strokes close on tool or run changes, the draft
reloads after save, Enter on buttons is not taken over, brush size 1 paints the
pixel under the pointer, picking repaints only changed labels, tile events are
not dropped by throttling, QC no longer adds delete actions inside over-split
clusters and checks cluster solidity. Gate: `build_product.py` 9/9 (pytest
372, vitest 141).
NO_PRIMARY_PROGRESS_CYCLES: 0
