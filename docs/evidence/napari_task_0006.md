# napari consumer evidence — task_0006

Recorded 2026-12-10 on Windows 10 Pro 19042 (desktop session, CPU) with the
project `.venv` after `uv sync --frozen --extra tracking --extra napari`
(napari 0.10.0, napari-ome-zarr 0.10.0, PyQt6 6.12.1). Every command ran with
`BIA_OFFLINE=true` and a disposable `BIA_HOME` outside the project; the run IDs
below belong to that disposable store. Every screenshot listed here was opened
and inspected.

## 1. `bia view`: three named layers at the manifest's scale

F2 (synthetic nuclei, 0.5 µm pixels), Cellpose run
`run_20261210T050450Z_b5c22c3d`, 36 objects:

```text
bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
bia view run_20261210T050450Z_b5c22c3d --screenshot f2_view.png
```

![F2 in napari](napari_task_0006_f2_view.png)

Layers `image` (gray, contrast = the run's normalization range), `labels`
(opacity 0.5) and `centroids` (points with the 36 measurement rows as
`features`), all with scale `[0.5, 0.5]` µm; the scale bar reads 25 µm. The
window title names run, image, plane (`C0, z 0, t 0, level 0`) and engine.

F3 (BBBC039 image `IXMtest_A09_s1_w1CE70AD49-….tif` from
`bia fixtures fetch f3`; the files carry no pixel size), Cellpose run
`run_20261210T050919Z_dd3670d7`, 150 objects:

![F3 in napari](napari_task_0006_f3_view.png)

Same three layers with scale `[1, 1]` px, so the scale bar is in pixels.
One bright nucleus near the top centre has no label (a Cellpose miss), which
section 2 corrects.

## 2. Edit in napari, save, import: a re-measured `manual-edit` child

The edit was made through the napari layer API on the viewer that `bia view`
builds (`napari_viewer.build_viewer`), so the same layer, dtype and save path
as an interactive session were used:

- added label 151 on the missed nucleus (`Labels.data_setitem`, 456 px)
- removed label 128 (`Labels.fill(…, 0)`, 50 px)
- grew label 76 from 858 to 893 px (`Labels.paint`, brush 9)
- saved with `Labels.save("edited_labels.tif")` (napari's own TIFF writer)

![F3 after the edit, in napari](napari_task_0006_f3_edit.png)

```text
bia import-labels run_20261210T050919Z_dd3670d7 edited_labels.tif
```

Child `run_20261210T051205Z_e4ac42e7`: `engine.name = manual-edit`,
`parent_run = run_20261210T050919Z_dd3670d7`, `edit_source = manual-edit`,
`edit = {file_name: edited_labels.tif, file_format: tiff, added: [151],
removed: [128], changed: [76], unchanged_count: 148, changed_pixels: 541}`,
150 objects. A second `--json` invocation of the same command created a second
identical child (`import-labels` is not idempotent by design: each call is a
new edit record).

Independent check with pandas and scikit-image (`check.json` of the run):

| Check | Result |
|---|---|
| Parent directory: every file's SHA-256 before = after | true |
| `edit.file_sha256` = SHA-256 of the saved file | true |
| Stored `labels.ome.tif` = the file napari saved | true |
| Label 128 absent from the child CSV | true |
| Label 151 row, `area_px` | 456 (expected 456) |
| Label 76 `area_px` parent → child | 858 → 893 (napari layer after edit: 893) |
| The other 148 rows identical to the parent's | true |
| `area_px` of every row = `skimage.measure.regionprops` area | true |

## 3. Local OME-Zarr input: `labels/` that napari-ome-zarr opens with the image

F2 written as a local NGFF 0.4 OME-Zarr (two levels, `cyx`, 0.5 µm, channel
`nuclei`) under the data root and segmented:

```text
bia segment file:demo/f2_local.ome.zarr --engine cellpose     # run_20261210T051255Z_9d486a21, 36 objects
bia segment file:demo/f2_local.ome.zarr --engine baseline --level 1   # run_20261210T051325Z_39619509
```

Each run carries the directory artifact `labels.ome.zarr` in its own run
directory (image plane array `0`, `labels/segmentation` with `image-label`
source `../../`); the source zarr is unchanged (still only its own arrays).
Opened with `viewer.open(path, plugin="napari-ome-zarr")`:

| Layer | Type | Shape | Scale | Units | Max |
|---|---|---|---|---|---|
| `f2_synthetic: nuclei` | Image | 256 × 256 | 0.5, 0.5 | micrometer | 2209 |
| `labels/labels/segmentation` | Labels | 256 × 256 | 0.5, 0.5 | micrometer | 36 |

![labels.ome.zarr in napari-ome-zarr](napari_task_0006_omezarr.png)

## 4. REST import and Studio "Open in napari" (C11)

Against `bia serve` on `127.0.0.1` (Chrome channel for Playwright):

- `POST /api/runs/run_20261210T051255Z_9d486a21/import-labels?filename=merged.npy`
  (labels 1 and 2 merged) → `201`, child `run_20261210T051732Z_88bbcf2a`,
  client `studio`, `removed [2]`, `changed [1]`, artifacts include
  `labels.ome.zarr`; lineage edge `manual-edit +0 −1 ~1`.
- Wrong shape → `422 INVALID_ARGUMENT` ("The labels are 10 × 10 px; run …
  analysed a 256 × 256 px plane."); labels identical to the parent →
  `422 INVALID_ARGUMENT`.
- `GET /api/runs/…/artifacts/labels.ome.zarr` → `200 application/zip`,
  `labels.ome.zarr.zip`, 12 entries including the `labels` group.
- `GET /api/status` → `napari: {available: true, version: "0.10.0"}`.
- `POST /api/runs/run_20261210T050919Z_dd3670d7/open-in-napari` → `202`,
  command `<venv python> -m bioimage_agent view run_…`; the napari window
  titled `run_20261210T050919Z_dd3670d7 | IXMtest_A09_… | C0, z 0, t 0, level
  0 | cellpose` appeared after 9.3 s and was then closed by PID.
- `web/e2e/napari.spec.ts` (`BIA_E2E_CHANNEL=chrome`): 1 passed (button,
  `202`, status note, axe scan), 1 skipped (the napari-missing case runs only
  where napari is absent).

![Studio header after Open in napari](napari_task_0006_studio_header.png)

## 5. Automated tests

`tests/product/test_manual_edit.py` (12 tests) covers the label file formats
and refusals, the label diff, the import round trip with an unchanged parent
and a pandas comparison of the CSV, every refusal (shape, identical, suffix,
unknown run, size limit, changed source plane), the OME-Zarr export layout,
REST upload, size limit, Origin check and ZIP download, the Open-in-napari
refusals and launch command, `view_data`, and a napari layer test that runs
only where the `napari` extra is installed (CI skips it; Qt is not installed
there).
