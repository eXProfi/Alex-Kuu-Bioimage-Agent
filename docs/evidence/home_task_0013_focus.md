# task_0013 — best focus against a manual choice (acceptance 1, tail)

Acceptance 1 requires that "the best-focus choice matches a manual choice on 5
sampled fields within ±1 plane". The pinned F5 plate is single-plane, so the
check uses the new public z-stack fixture F6.

## Fixture F6

| Field | Value |
|---|---|
| Dataset | BBBC006 v1, Broad Bioimage Benchmark Collection, <https://bbbc.broadinstitute.org/BBBC006>: U2OS cells, Hoechst 33342 (`w1`), 384-well plate, 20x (NA 0.45), 2x binning, 696 × 520 px 16-bit TIFF, one archive per focal plane (`BBBC006_v1_images_z_00.zip` … `z_33.zip`), 2 µm between planes |
| Licence (live page, read 2026-12-15) | "To the extent possible under law, Anne Carpenter has waived all copyright and related or neighboring rights to out-of-focus U2OS images and ground truth. This work is published from: United States." (CC0 1.0) |
| Citation | "We used the image set BBBC006v1 from the Broad Bioimage Benchmark Collection [Ljosa et al., Nature Methods, 2012]." |
| Documented focus | "For each site, the optimal focus was found using laser auto-focusing to find the well bottom … z = 16 at the optimal focal plane"; "The images were manually examined by an expert … Planes between z = 11 - 23 are considered ground truth as in-focus images." |
| Selection (fixed before viewing) | Site 1, Hoechst, of the wells on the plate diagonal B03, E08, H13, K18, N23 (83–149 nuclei each in `BBBC006_v1_counts.csv`) |
| Pins | `src/bioimage_agent/groundtruth/f6_bbbc006.json`: archive URL, member name, size and SHA-256 of all 170 planes (5 fields × 34 planes) |
| Fetch | `bia fixtures fetch f6` reads only those members with HTTP range requests (system trust store, TLS verified), verifies every SHA-256 and writes `f6/stacks/BBBC006-<well>-s1.ome.tif` (ZYX, 34 planes, 0.645 µm derived from 6.45 µm camera pixel / 20x × 2x binning, 2 µm Z) |

The fetch ran on 2026-12-15 into a scratch `BIA_HOME`; `bia fixtures fetch f6`
reported `5/5 ready` and `bia quick f6/stacks --preset count-nuclei
--plate-format 384 --dry-run` detected five 34-plane OME-TIFF fields, channel
`Hoechst 33342` → nuclei (high), pixel size 0.645 µm.

## Manual choice (recorded before the product's choice was computed)

Method: a 6 × 6 contact sheet of all 34 planes of each field (central
256 px crop, one fixed display range per stack, so blur is not hidden by
per-plane contrast stretching), then planes 15–22 at 2x nearest-neighbour zoom
(180 px crop, same fixed range). The sharpest plane is the one where chromatin
texture and nuclear edges of interphase nuclei are crispest. The record below
was written to the task's scratch file at 2026-12-14T23:14:50Z, before the
product's selection ran (first run at 23:18Z).

| Field | Manual | Reasoning | Dataset |
|---|---|---|---|
| B03 s1 | 18 | z = 17 nearly equal; 16 and 19 have softer edges and texture; ≥ 21 clearly blurred | optimum 16, in focus 11–23 |
| E08 s1 | 18 | z = 19 close; the mitotic figure and interphase texture are crispest; 16 and 21 softer | optimum 16, in focus 11–23 |
| H13 s1 | 18 | z = 19 close; chromatin texture crisp; 21–22 blurred | optimum 16, in focus 11–23 |
| K18 s1 | 18 | z = 17 close; 15–16 and 20–22 softer | optimum 16, in focus 11–23 |
| N23 s1 | 17 | z = 18 close; texture of the upper nucleus crispest; ≥ 20 soft | optimum 16, in focus 11–23 |

![Planes 0 and 15–21 of each field; M = manual, P = product, D = documented optimum](home_task_0013_focus_planes.png)

## First product run: failed

The product's best-focus path (`App._best_focus_plane`, used by the Home trial
and whole-plate Batch and by `bia quick` whenever a field has several planes)
ran on all five stacks through `bia quick f6/stacks --preset count-nuclei
--plate-format 384` (Cellpose CPU). It chose **z = 0 for every field** — the
most defocused plane — and Cellpose found 29–52 nuclei per field instead of
83–149.

Cause: `focus_score` stretched each plane to its own 1st–99.8th percentile
before taking the variance of the Laplacian. Defocus is a loss of contrast;
dividing by the plane's own range cancels exactly that loss and multiplies the
noise of a blurred plane until it outscores the focused one. The score fell
from 0.0045 at z = 0 to 0.0009 near z = 18 on B03.

## Fix on principle

`experiments.focus_score` (shared by best focus and Experiment focus QC) is now:

1. subtract the 1st percentile as background (offset invariance);
2. take the square root, which stabilises shot-noise variance so the brightest
   (for example saturated mitotic) objects do not dominate the energy;
3. variance of a Laplacian of Gaussian with σ = 1 px (fine detail, without
   single-pixel noise);
4. divide by the squared mean of the square-root signal, so a camera gain or
   exposure change leaves the score unchanged; the mean is not a contrast
   measure, so blur still lowers the score.

The plane is never rescaled by its own contrast. The Experiment readout cache
key (`-focus2.json`) and `RESULT_VERSION` (5) changed, so stored QC values are
recomputed. Unit tests in `tests/product/test_quick.py`:
`test_focus_score_peaks_at_the_sharp_plane_and_ignores_gain_and_offset`
(a synthetic widefield stack with shot noise, read noise and camera offset;
the old score picks z = 0 on it, the new one the focal plane 6; gain × 3 +
offset 250 leaves the score equal; a constant plane scores 0) and
`test_best_focus_plane_picks_the_sharpest_z_through_the_app`. The five F6
fields were not used to choose the method.

## Second product run: passed

Fresh scratch `BIA_HOME`, same command, real Cellpose CPU, batch
`batch_20261214T232320Z_f5de79fb` (experiment `exp_20261214T232320Z_4060e109`),
state `succeeded`. The run manifests record `z_resolved` (for example
`run_20261214T232322Z_177ed1e6`: `"plane": {"z": 19}`, `"z_resolved": 19`).

| Field | Manual | Product | Δ | Nuclei (product plane) | BBBC006 count at z = 16 |
|---|---|---|---|---|---|
| B03 s1 | 18 | 19 | +1 | 113 | 96 |
| E08 s1 | 18 | 19 | +1 | 164 | 149 |
| H13 s1 | 18 | 19 | +1 | 125 | 114 |
| K18 s1 | 18 | 19 | +1 | 153 | 132 |
| N23 s1 | 17 | 18 | +1 | 99 | 83 |

All five choices are within ±1 plane of the manual choice and inside the
dataset's expert in-focus range 11–23. The product is consistently one plane
above the manual choice. Scores normalised to each stack's maximum show the
manual planes are near ties (planes 14–22):

| Field | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21 | 22 | argmax |
|---|---|---|---|---|---|---|---|---|---|---|
| B03 | 0.33 | 0.50 | 0.71 | 0.87 | 0.99 | 1.00 | 0.80 | 0.60 | 0.44 | 19 |
| E08 | 0.18 | 0.27 | 0.42 | 0.61 | 0.84 | 1.00 | 0.95 | 0.80 | 0.57 | 19 |
| H13 | 0.23 | 0.36 | 0.55 | 0.77 | 0.95 | 1.00 | 0.84 | 0.62 | 0.41 | 19 |
| K18 | 0.17 | 0.26 | 0.42 | 0.61 | 0.85 | 1.00 | 0.95 | 0.76 | 0.55 | 19 |
| N23 | 0.37 | 0.54 | 0.77 | 0.95 | 1.00 | 0.85 | 0.63 | 0.43 | 0.31 | 18 |

Neither the manual nor the product choice equals the autofocus plane 16;
the dataset documents that plane as the laser-found well bottom, not as the
sharpest image.
