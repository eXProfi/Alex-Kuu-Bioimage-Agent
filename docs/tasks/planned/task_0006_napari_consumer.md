# task_0006 — Review and correct a run in napari

## Status
planned

## Goal
Open any run in napari with correct physical scale and turn manual label
corrections into a re-measured child run.

## Requirements
R-12; capability row "Review and correct in napari"; journey J3; depends on
task_0002.

## Scope
Optional dependency group `napari`; `bia view RUN_ID`, `bia import-labels
RUN_ID FILE`; OME-Zarr `labels/` export for local OME-Zarr inputs; header
button "Open in napari" (control C11, design `workspace_overview_v1.png`,
region S2) enabled only when napari is installed on the server machine.

## Acceptance
`bia view` opens three named layers (image, labels, centroids) with scale
from the manifest; `viewer.screenshot()` saved and viewed. Editing one label
in napari, saving it and calling `import-labels` creates a child run with
`engine: manual-edit`, a recomputed CSV and an unchanged parent. A local
OME-Zarr input gets a `labels/` group that napari-ome-zarr opens together with
the image.

## Contracts
Child-run manifest `parent_run` and `edit_source` fields.

## Checks
napari launch on Windows; screenshot inspected; import round trip.

## Risks
Qt is not available in CI; this card's proof is local and the CI covers only
the import path.

## Result
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0
