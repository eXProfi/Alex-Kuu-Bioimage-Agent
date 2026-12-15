# task_0013 — Home: projects, quick analysis from a folder, watch folder and auto report

## Status
done

## Goal
A scientist who is not an image-analysis expert drops an experiment folder on
the Home tab, confirms what the Studio detected, picks an analysis preset and
gets per-well results, a report and a Methods paragraph without choosing
channels, planes or diameters by hand; new microscope files in a watched folder
are analysed automatically.

## Requirements
R-21, R-24, R-27; capability rows "Create a project and quick-analyse a
folder", "Watch a microscope output folder", "Generate the report and Methods
text"; journey J7; workstation scenario W6; controls C15–C18; design
`docs/design/panel_home_wizard_v2.png` (regions Quick analysis stepper, drop
zone, Auto-detection, preset cards, Results summary, Auto report, Recent
projects, Watch folder, Help). Depends on task_0014 (vendor import and
experiment model) and task_0007 (batch jobs).

## Scope
Backend: `projects` (create, list, open; revisioned JSON), `autodetect`
(channel roles, best focus, diameter, out-of-focus fields), `presets` (six
presets with versioned recipes and output columns), `watch` (native watchfiles events,
settle time, allowed folders only), `report` (HTML and PDF, Methods text),
App operations `scan_folder`, `create_project`, `start_batch` with preset,
`watch`, `report`; CLI `bia quick` and `bia watch`. Web: Home tab S13 and the
empty state with two example projects. Non-goals: cloud upload, editing raw
files.

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | W6 on fixture F5: folder dropped, detection confirmed with one override, preset run on the plate, report and Methods text produced |
| Why now | The scientist's first contact decides whether the tool is usable at all; it turns the engine into "drop a folder, get an answer" |
| First proof | `bia quick F5_FOLDER --preset marker-positive --dry-run` prints the DetectionReport and job plan |
| Cycle budget | 480 focused minutes |
| Stop condition | Acceptance passes; deferred presets (colocalization) stay listed with their own acceptance in this card |

## Acceptance
1. Dropping the F5 folder lists supported and unsupported files with reasons
   and produces a DetectionReport whose channel roles, pixel size and plate
   layout match the source metadata; the best-focus choice matches a manual
   choice on 5 sampled fields within ±1 plane.
2. Amber items block Analyze until confirmed; an override is stored as a new
   project revision and is undoable.
3. Try on 3 images runs the preset on three fields across conditions and shows
   overlays; Analyze whole experiment runs the batch with progress; cancelling
   and restarting keeps finished fields.
4. Results summary shows per-condition numbers equal to the Experiment tab.
5. The report (HTML and PDF) contains figures, the statistics summary and a
   Methods paragraph naming reader, model and version, parameters, preset,
   unit of analysis and test; Copy methods copies the exact text.
6. With Watch folder on, copying a new file into the folder starts its
   analysis after the settle time with no user action; a growing partial file
   is not read early; a folder outside allowed folders is refused.

## Contracts
`bia.project/1`, `bia.detection/1`, `bia.preset/1` with versioned recipes,
report template version recorded in the report footer.

## Checks
Detection unit tests on F5 metadata; preset recipe tests; watch tests with a
slowly written file; Playwright W6 flow; screenshot compared with the concept.
UI work: original `panel_home_wizard_v2.png` viewed; regions listed above;
English and Russian screenshots.

## Risks
Channel-role inference from dye names is heuristic: always show confidence and
require confirmation below the threshold. Best-focus metric can fail on sparse
fields: fall back to max projection with a warning.

## Result
The folder-detection preview is delivered in Home, REST and the CLI.
Home scans a path within the configured data root, lists readable images
and skipped inputs, and shows channels, roles, plate positions, pixel
size, Z planes and localized warnings. The CLI
`bia quick f5/plate --preset marker-positive --dry-run --json` returns the
same detection with a versioned marker-positive plan using the existing
Batch and Experiment contracts. Dry-run creates no application state.

On F5 the preview detected 96 OME-TIFF fields in 96 wells, with DNA
(DRAQ) as nuclei and FKHR-EGFP as marker. The missing XY calibration is
shown explicitly. A CZI fixture returned E01 and native pixel calibration.
Chrome verified the folder boundary, F5 result and both EN/RU views with
zero serious or critical English-view axe findings. See
[English preview](../../evidence/home_task_0013_preview_en.png) and
[Russian preview](../../evidence/home_task_0013_preview_ru.png).

Home accepts a reviewed plate format and a nuclei/marker channel pair,
then saves the mapping as an Experiment revision. The server rescans the
folder and rejects a changed detection before saving. Later channel edits
and their undo use the existing optimistic Experiment edit operation.
Trial submission uses the shared Batch runner with a key tied to the
Experiment revision. It samples distinct assigned conditions where possible,
then distinct wells, and displays the segmentation overlay for each result.
For multi-Z inputs, both the trial and whole-plate Batch score each Z plane
on the confirmed nuclear channel using the same contrast-normalized
sharpness measure as Experiment QC. Each run records the selected plane.
If no plane has a positive measurable score, Batch uses maximum projection
and Home reports the fallback.

The REST path was exercised on three synthetic OME-TIFF fields using the real
Cellpose CPU engine. All fields succeeded with two objects each and the three
PNG artifacts were readable. Stale detection and revisions returned 409,
channel edits and undo advanced the revision, and retry reused the batch.
The installed Chrome also completed scan, confirmation, channel edit, undo
and trial on those three fields, with all three overlays rendered.

Home now imports the Experiment layout CSV, lets the operator select the
reference condition, and sends the saved analysis settings to the shared
whole-plate Batch. It shows progress, exposes cancellation and resume, and
displays the Experiment's per-well table and per-condition statistics for the
same revision and batch. Changing the nuclear channel detaches the old
segmentation so its results cannot be shown under the new channel.
Installed Chrome completed a six-field synthetic OME-TIFF plate with Cellpose
CPU. All six wells had two objects each and both condition medians shown in
Home matched the Experiment REST result.
Chrome additionally exercised cancellation followed by resume and reached
the same six completed fields.

The REST path exercised a synthetic plate with optimal Z at 0 and 2 and a
third stack without measurable sharpness. Real Cellpose CPU completed both
the trial and whole-plate batches with resolved Z values `0`, `2`, and
`max`. In Chrome, a six-field synthetic plate reported `0,1,2,0,1,max`
and displayed a warning for the projected field. Well and condition
results remained available. The manual best-focus comparison is recorded below.

Home and CLI now use the same `bia.preset/1` catalog for
`marker-positive`, `count-nuclei`, `nuclear-intensity`, and `cell-ring`.
Experiment records the selected recipe and version. The count preset accepts
one nuclear channel, while marker recipes require a separate marker channel.
`bia quick` now executes a whole-plate batch and returns Experiment, Batch
and well results. It accepts a plate size and layout CSV when needed.
Dry-run remains read-only. Installed Chrome verified count on six
single-channel OME-TIFF fields, and installed `bia` measured cell-ring ratios
on three fields with real Cellpose CPU. Dry-runs returned the correct
metric for all four recipes without writing state.

Home exposes standalone HTML and PDF reports and copies the exact Methods
paragraph from the shared, revision-keyed Experiment statistics result.
Reports reuse the existing publication figures and include a statistics
summary and report-template version. Methods record the input reader,
engine, model and version, segmentation parameters, preset, analysis unit,
and test when calculated. Older runs without a recorded reader identify the
input format. The same files are available through Experiment stats export.
Installed Chrome downloaded both reports after a real Cellpose CPU plate
run. The clipboard matched the REST and HTML Methods text. PyMuPDF opened
the five-page PDF and extracted the Methods text and embedded figures.
`bia quick --out DIRECTORY` also exports the figures, HTML, PDF, Methods,
tables and statistics JSON through the same export path as `bia experiment
stats --out`. An installed CLI run with three synthetic fields exercised
the cell-ring recipe and verified the report headers and exact Methods text.
The existing MCP Experiment resource endpoint also serves the HTML report
as text and PDF as binary, using the same revision-keyed artifacts.

Home and `bia watch EXPERIMENT FOLDER` can observe a microscope output folder
inside the configured data root. A file must keep the same size and file
timestamps for the settle interval (30 seconds by default). Readable files
with a well and the required channels are added with the new Batch link in
one Experiment revision. The Batch reuses compatible successful runs and
queues missing fields.
Unreadable or unmapped files appear in watch status. Stopping observation
keeps submitted batches and their results. Watches are off on server start.
Installed Chrome exercised a growing TIFF, completion after settling, reuse
of three prior run IDs, an unreadable TIFF listed in status, and path rejection
outside the data root. A file arriving while the watch was stopped ran once
after observation was enabled again.

Custom selects the primary Experiment metric and persists an optional nuclear
diameter, ring width, and optional positivity threshold. Home and `bia quick`
use the same settings for analysis and reporting. The installed CLI ran three
synthetic OME-TIFF fields with diameter 28 px, ring 7 px, and threshold 500,
and returned the expected 100% positivity for each well.

Colocalization selects a nuclear channel and two distinct markers. The
Experiment measures Pearson correlation over finite pixel pairs inside each
nucleus and reports the median per well. Constant signals have no correlation
value. The selected channels and method are recorded in the Experiment and
Methods. The installed CLI returned +1, -1, and an unavailable value on three
synthetic fields with positive, inverse, and constant marker signals.

Home lists saved experiments so an operator can reopen the existing Batch,
well and condition results, and report after a reload without rescanning.
Home also browses server-side folders under the Studio data root and scans
the selected directory. Installed Chrome navigated to `f5/plate` and displayed
96 fields. The folder endpoint returned 403 for a path outside the data root.
Dragging a directory from the Studio folder list into the scan form invokes
the same confined scanner. Chrome exercised this with all 96 F5 images.
Drag and drop from the operating system file manager is delivered below.
Before confirmation, Home lets the operator assign an unresolved well or
correct a detected well. The server validates every override against the
preview and the plate format. Chrome exercised a correction on F5 and
confirmed 96 unique well/field assignments, including one manual mapping.
Home can estimate nuclear diameter on the first detected field at the
selected nuclear channel using the shared Segmentation estimator. The
operator can apply the suggestion or enter a value before confirming.
The confirmed diameter is stored in the Experiment's segmentation settings.
For multi-plane acquisitions, Home also allows explicit middle, maximum
projection, or fixed Z selection before confirmation. Fixed Z must exist in
every detected field. The whole-plate Chrome proof used fixed Z=1 on six
synthetic stacks and checked the resolved plane in all six run manifests.
The pinned F5 acquisition contains 96 single-plane fields. Manual validation
of focus on a multi-plane acquisition requires a separate annotated fixture.
Full W6 acceptance is recorded below.
The read-only scanner
skips OIR/VSI because the normal Bio-Formats reader can initialize Java
and Maven; those formats stay available in the Experiment import.
Closed 2026-12-15.
- Best focus: fixture F6 (BBBC006, CC0) pins five 34-plane fields. Manual
  sharpest planes were recorded before the product ran. The original
  contrast-stretched score picked z=0 everywhere. The new score subtracts the
  1st-percentile background, takes the square root and divides the LoG
  variance by the squared mean. It chose planes within one of the manual
  picks on all five fields
  ([focus evidence](../../evidence/home_task_0013_focus.md)). Experiment QC
  uses the same score; result versions were raised so cached results
  recompute.
- OS folder drop and Choose folder: the browser sends only the folder name
  and its files' relative names and sizes. The server locates the unique
  matching folder under the data root. It follows no links, opens no files,
  and bounds the search (20,000 folders, depth 8, 5,000 files, 2 MiB).
- Full W6 on F5 in Chrome
  ([W6 evidence](../../evidence/home_task_0013_w6.md)):
  - detection confirmed, with a channel override and its undo saved as
    revisions;
  - marker-positive on all 96 fields: 96 succeeded on CPU in about 53 min,
    19,754 nuclei;
  - Home medians equal Experiment REST for all 20 conditions;
  - the HTML and PDF reports and the copied Methods text match REST.
- Home rebuilt to the design regions. The empty state offers two example
  projects: a synthetic 6-well plate made offline, and the BBBC013 plate
  downloaded in the background with progress and cancel (live download 9.2 s,
  96 fields detected).
- Preset time estimates come from the median duration of comparable recent
  runs, and no number is shown without such runs
  ([examples evidence](../../evidence/home_task_0013_examples.md)).
- The watch toggle stays in the Watch folder panel, not the drop zone,
  because watching needs a confirmed experiment.
- Gate after the merges: pytest 556 passed, 3 skipped for missing
  environment (POSIX bash, F5 vendor samples), with 44 Home tests re-run after
  the examples; vitest 238; lint, typecheck, build, catalogs, schemas and
  architecture all pass.
NO_PRIMARY_PROGRESS_CYCLES: 0
