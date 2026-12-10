# task_0006 — Review and correct a run in napari

## Status
done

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
Done 2026-12-10 with napari 0.10.0 on the Windows desktop
(`docs/evidence/napari_task_0006.md`, five screenshots viewed).
`bia view RUN_ID` opens `image`, `labels` and `centroids` (points with
measurement properties) at the manifest scale (F2 0.5 µm with a 25 µm scale
bar; F3 1 px because the files carry no pixel size); `--screenshot PATH` saves
the window for proofs. An F3 edit made through napari's layer API and saved with
`Labels.save` became a `manual-edit` child through `bia import-labels`
(added [151], removed [128], changed [76]); pandas and scikit-image confirm the
recomputed CSV, `edit_source` SHA-256 and summary, and a byte-identical parent.
A local OME-Zarr input gets `labels.ome.zarr` inside its run directory (the
source is never written; remote inputs say why there is none), which
napari-ome-zarr opens with the image. REST upload (`BIA_MAX_LABELS_UPLOAD_BYTES`,
413 past the limit) and the Studio header "Open in napari" (loopback only,
disabled with a reason when napari is missing) launch the same viewer. No MCP
tool, as the specification's tool table has none. Verifiers found twelve issues,
all fixed: label headers are checked before pixels are decoded (a 0.5 MiB
compressed 8192² TIFF no longer costs 520 MiB), imports are idempotent by label
content, error fields follow the contract, bool masks accepted, edits of edits
keep the base engine, comma-separated `BIA_ALLOWED_HOSTS` no longer crashes
Settings. The `napari` extra (PyQt6, GPL, optional and user-installed; PySide6
named for redistributed builds) joins the local gate; CI stays Qt-free and runs
the import path. Gate: `build_product.py` 9/9 (pytest 334, vitest 108).
NO_PRIMARY_PROGRESS_CYCLES: 0
