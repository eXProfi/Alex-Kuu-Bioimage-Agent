# task_0014 — Experiment: microscope format import, plate layout, conditions and statistics

## Status
done

## Goal
Import the scientist's own microscope files, describe the experiment (plate,
conditions, replicates, exclusions) and compare conditions with correct
statistics, figures and exports, as in `docs/design/panel_experiment_stats_v2.png`.

## Requirements
R-22, R-23; capability rows "Import microscope formats", "Define plate layout
and conditions", "Compare conditions statistically"; journey J8; workstation
scenario W7; controls C19, C20; MCP tool `experiment_stats`. Depends on
task_0002; uses task_0007 batch jobs for whole-plate analysis.

## Scope
Backend: `sources.microscope` (bioio with native CZI, ND2, LIF readers and
Bio-Formats fallback for OIR and VSI), plate and well metadata mapping,
`projects` experiment documents with expected-revision writes, layout CSV
import and export, `stats` (per-well aggregation; Kruskal–Wallis + Dunn with
Holm correction by default; Welch ANOVA + Games–Howell option; Cliff's delta;
four-parameter dose–response fit with 95 % CI), QC (focus score, count
outliers, edge effect), figure export (SVG, PNG 300 dpi), per-well CSV and
tidy table. Web: Experiment tab S14. MCP: `experiment_stats`. Fixture F5 chosen
at activation (public multiwell plate with conditions plus one public sample
per vendor format; licences recorded).

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | W7 on F5: conditions painted, flagged wells excluded with reasons, statistics per well equal to an independent script, figures and tidy table exported |
| Why now | Scientists decide with group comparisons, not single images; vendor formats are the entry ticket for real data |
| First proof | One sample per vendor format read with correct channels and pixel size |
| Cycle budget | 600 focused minutes |
| Stop condition | Acceptance passes; extra test families beyond the two listed stay out of scope |

## Acceptance
1. One public sample each of CZI, ND2, LIF, OIR and VSI opens with correct
   channel names, pixel size and Z; a missing Java runtime for Bio-Formats
   returns `READER_UNAVAILABLE` with the install hint, other formats continue.
2. Painting a condition on the plate map and importing the layout CSV produce
   the same project document; undo works; a write with a stale revision
   returns `REVISION_CONFLICT` and the UI offers reload.
3. Excluding a well requires a reason, which appears in exports and the
   Methods text.
4. The statistics table (n wells, median difference, Cliff's delta, Holm-
   adjusted p) equals an independent scipy and scikit-posthocs script on the
   same per-well table; cell-level tests are not offered as inference.
5. The dose–response fit reports IC50 with 95 % CI equal to the independent
   fit within 1 %.
6. Figures export as SVG that open in Inkscape and PNG at 300 dpi; tidy table
   reads in pandas and R with the expected columns.
7. MCP `experiment_stats` returns the same StatsResult within 16 KiB.

## Contracts
`bia.experiment/1` (layout, conditions, replicates, exclusions),
`bia.stats/1` (StatsResult), layout CSV columns
`well,condition,compound,concentration,unit,replicate`.

## Checks
Reader tests per format; statistics parity tests; revision conflict test;
Playwright W7 flow; screenshot compared with the concept.
UI work: original `panel_experiment_stats_v2.png` viewed; regions Plate
layout, Conditions & groups, Import, Results by condition, Statistics,
Per-well heatmap, QC, Figures, Methods & stats text, Data export, Sample
gallery.

## Risks
Vendor metadata for plates varies; fall back to filename patterns with a
preview and confirmation. Bio-Formats requires Java; keep it optional and
document it. Statistical defaults must be conservative and explained in the
UI text.

## Result
Integrated on 2026-12-11. The Experiment workspace imports microscope
formats and plate layouts, runs a plate through the shared batch runner,
and presents per-well QC, inference and figure/data exports. The product
MCP exposes the same statistics and exports.

The combined Studio completed all 96 F5 images with the baseline engine.
Both Chrome scenarios passed, including paint/import and undo, both
test families, exclusion with reason, file download, locale switching
and stale-revision recovery. A live MCP client matched the REST omnibus
result and metric for both families and read all 96 wells from the
per-well CSV. The two tool responses were 12,228 and 12,277 bytes.
[Report and original parity evidence](../../evidence/experiment_task_0014.md).

NO_PRIMARY_PROGRESS_CYCLES: 0
