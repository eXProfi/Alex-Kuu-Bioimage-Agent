# task_0013 — Home: projects, quick analysis from a folder, watch folder and auto report

## Status
active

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
presets with versioned recipes and output columns), `watch` (watchdog-based,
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

The next acceptance slice is confirming and overriding the detection on
a project revision, then running the three-field trial through the shared
batch runner. Best focus, preset expansion, whole-plate execution and
results, HTML/PDF report and watch mode remain open. The read-only scanner
skips OIR/VSI because the normal Bio-Formats reader can initialize Java
and Maven; those formats stay available in the Experiment import.
NO_PRIMARY_PROGRESS_CYCLES: 0
