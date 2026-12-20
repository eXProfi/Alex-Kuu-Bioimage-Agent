# Connection packet — Bioimage Agent Studio, first vertical slice (task_0002)

Frozen interface contract between independently implemented modules. The
[specification](../TECHNICAL_SPECIFICATION.md) owns product behaviour; this
packet fixes names, signatures, file layout and ownership so modules written
in parallel connect without guessing. Changing a frozen item requires the
integration owner (the lead) to update this file first.

Canonical code contracts already written (read them, do not redefine them):

- `src/bioimage_agent/domain/types.py` — every public value type and JSON shape.
- `src/bioimage_agent/domain/errors.py` — `ErrorCode`, `BiaError`, `ErrorPayload`, HTTP and exit codes.
- `src/bioimage_agent/domain/ports.py` — `ImageSource`, `SegmentationEngine`, `PinnedModelProvider`, `CancelToken`, `ProgressFn`.
- `src/bioimage_agent/settings.py` — `Settings` (`BIA_*` environment variables).
- `pyproject.toml`, `uv.lock` — Python 3.12 dependencies (cellpose 3.1.1.3, torch 2.15 CPU,
  bioimageio.core 0.12.0, mcp 2.3.0, zarr 3.4.2, fastapi 0.166, numpy 2.0.2, pandas 3.1,
  scikit-image 0.26, tifffile 2026.4).

## 1. Decisions recorded for this slice

| Decision | Reason |
|---|---|
| Viewer is OpenSeadragon over server-rendered PNG tiles (image and label layers); replaces Viv/deck.gl | One reader path for IDR, `zarr:` URLs and local TIFF/OME-Zarr; the server is the single owner of pixel size, axes and allow-list; no browser CORS dependency on remote hosts; labels render with the same palette as `overlay.png`. OpenSeadragon (BSD-3) supplies pan/zoom, minimap (navigator), multi-layer opacity and keyboard handling. |
| Pipeline normalises with percentiles; Cellpose is called with `normalize=False` | One owner and one recorded value of normalisation for every engine. |
| Measurement `*_px` columns are in analysis-plane pixels (the grid of `labels.ome.tif`); API coordinates (`label-at`, contours, QC boxes, tiles) are level-0 full-resolution pixels | CSV matches what napari/Fiji show for the labels file; the viewer always works in level-0 space. |
| Local bind needs no token; a non-loopback bind always enforces a bearer token, auto-generated and printed as a one-time launch URL when `BIA_TOKEN` is unset | The container must bind 0.0.0.0 for port publishing; Jupyter-style token keeps it closed. |
| A standalone CLI invocation embeds its own `App`; the server picks up runs written by others by watching the run store | Specification "State ownership". |
| Job records persist as small JSON files so a restart marks unfinished jobs `cancelled` with reason "server restart" | Specification "Saving and reopening". |
| React 19 and current major versions of web libraries | Current stable releases at implementation time. |
| Second engine `bioimageio` (task_0004) runs one pinned BioImage Model Zoo model, `affable-shark` 1.2 TorchScript, through `bioimageio.core`; the pins (size and SHA-256 of `rdf.yaml`, weights and test tensors) live only in `engines/bioimageio.py`, and a model is used only after its packaged test reproduces within the RDF tolerance | One pin source for code, image and CI; TorchScript runs no package Python code; the self-test proves the runtime reproduces the published model. Details and alternatives in [VERSIONS](../VERSIONS.md). |
| F1 (IDR 6001240) is unreachable from the development machine on 2026-12-09 (EBI S3 refuses TCP 443; IDR web certificate expired). The IDR source is implemented to NGFF 0.4 and stays the default example; proof uses a reachable public OME-Zarr nuclei image added to the allow-list, plus F2 offline | Task card acceptance 1 allows a substitute image with the reason recorded. |
| Evaluation fixture F3 (task_0005) is a pinned 10-image subset of BBBC039 (CC0): the first 10 names of `metadata/test.txt`, fetched by `bia fixtures fetch f3` from the fixed host `data.broadinstitute.org` into `<data_root>/f3`, every image and mask checked against the size and SHA-256 committed in `groundtruth/f3_bbbc039.json`; the files are not committed | Real expert annotation with a public-domain licence; the held-out split; one pin source for code, CLI and tests; HTTP range requests read only the 20 pinned archive members instead of the whole archives. |
| Matching and metrics are frozen in `evaluation.py` and [the evidence](../evidence/evaluation_task_0005.md): one-to-one Hungarian matching on IoU for t = 0.50 … 0.95, every object counted, TP/FP/FN summed over images, F1 = 2TP/(2TP+FP+FN), AP = TP/(TP+FP+FN); the quality gate is F1@0.5 of `cellpose` > F1@0.5 of `baseline` | The definitions used by Cellpose and DSB 2018, so the numbers can be compared with published values; the baseline is the floor a learned engine must beat. |
| Plate experiments (task_0014) are revisioned documents `bia.experiment/1` in `<runs_dir>/.projects/<id>/` (every accepted edit writes `revisions/NNNNNN.json`); an edit names the revision it was made on and a stale one is `REVISION_CONFLICT` (409) with nothing written; undo is a `restore` op that copies an earlier revision's content into a new revision | Studio, CLI and MCP edit the same document without silent overwrites; history is never rewritten, so exports of any revision stay reproducible. |
| Statistics use the **well** as the unit of analysis and never test cells (pseudoreplication); default Kruskal–Wallis + Dunn with Holm against the reference, option Welch ANOVA + Games–Howell, Cliff's delta, conditions with < 3 wells descriptive only; 4PL by Levenberg–Marquardt with the Wald 95 % CI of log10 IC50 (t, n − 4 df) back-transformed, vehicle wells (concentration 0) not fitted | Conservative defaults that hold without normality; every number is reproduced by an independent script (`scripts/stats_parity.py`: scipy, scikit-posthocs, statsmodels, a separate `least_squares` fit) within the acceptance tolerances. |
| Vendor formats (task_0014): CZI, ND2 and LIF by the native bioio readers, OIR and VSI by Bio-Formats `ome:formats-gpl` 8.5.0 through bioio-bioformats in a JVM the product starts itself (`fetch="never"`: no JRE download; Java from `JAVA_HOME` or `java` on PATH; JARs from Maven Central and `artifacts.openmicroscopy.org` cached in `<cache_dir>/bioformats`); all in the optional extra `microscope`; without Java an OIR/VSI file is `READER_UNAVAILABLE` and every other format keeps working | Native readers need no Java; Bio-Formats 6.7.0 (bioio-bioformats' default) reports no Z step for cellSens VSI, 8.5.0 does; a product must not download a JRE behind the user's back. Bio-Formats is GPL and stays an opt-in extra. |
| MLflow is an optional extra (`uv sync --extra tracking`, MLflow 3.18.1), active only when `BIA_MLFLOW_URI` is set; experiment `bioimage-agent`; a local URI uses the sqlite store with artifacts in `mlartifacts/` beside the database; the tracker runs in one background thread, never fails a run, and a server reconciles stored runs that a killed process did not log (idempotent on the tag `bia.run_id`), ten runs per worker job so status reads and evaluation logging queue between batches; an evaluation MLflow did not take within 120 s is withdrawn and recorded `logged: false` | The run store stays the source of truth; MLflow 3 deprecates the file store; tracking must not slow or break segmentation; a CLI or stdio process may exit before its queued log call runs. |

## 2. Package layout and ownership

Exactly one owner per path. Do not edit paths you do not own; if you need a
change there, describe it in your final report.

| Path | Owner |
|---|---|
| `pyproject.toml`, `uv.lock`, `src/bioimage_agent/__init__.py`, `domain/**`, `settings.py`, this packet | lead |
| `src/bioimage_agent/sources/**`, `src/bioimage_agent/render.py`, `tests/product/test_sources.py`, `tests/product/test_render.py` | worker **sources-render** |
| `src/bioimage_agent/engines/**`, `measure.py`, `qc.py`, `labels_io.py`, `fixtures.py`, `tests/product/test_engines.py`, `test_measure.py`, `test_qc.py`, `test_labels_io.py` | worker **engines-measure** |
| `store.py`, `jobs.py`, `events.py`, `pipeline.py`, `paging.py`, `filters.py`, `environment.py`, `app.py`, `tests/product/test_store.py`, `test_jobs.py`, `test_filters.py`, `test_app.py`, `tests/product/conftest.py` | worker **app-exec** |
| `src/bioimage_agent/api/**`, `cli.py`, `__main__.py`, `logging_setup.py`, `scripts/export_schemas.py`, `schemas/**`, `tests/product/test_api.py`, `test_cli.py` | worker **api-cli** |
| `src/bioimage_agent/mcp_server/**`, `scripts/mcp_smoke.py`, `tests/product/test_mcp.py` | worker **mcp** |
| `web/**` | worker **web** |
| `groundtruth/**`, `evaluation.py`, `tracking.py`, `tests/product/test_evaluation.py`, `web/src/components/runs/**`, `web/src/components/evaluation/**`, `web/e2e/provenance.spec.ts` (task_0005) | lead |
| `edits.py`, `launcher.py`, `napari_viewer.py`, `tests/product/test_manual_edit.py`, `web/e2e/napari.spec.ts` (task_0006) | lead |
| `batches.py`, `groundtruth/b20_bbbc039.json`, `tests/product/test_batches.py`, `web/src/components/batch/**`, `web/e2e/batch.spec.ts` (task_0007) | lead |
| `agent/**`, `api/assistant.py`, `mcp_server/inprocess.py`, `tests/product/test_agent.py`, `web/src/components/assistant/**`, `web/src/components/mcp/ConsolePanels.tsx`, `web/src/state/measurementsLink.ts`, `web/e2e/assistant.spec.ts` (task_0009) | lead |
| `projects.py`, `stats.py`, `experiments.py`, `report.py`, `sources/microscope.py`, `groundtruth/f5.py`, `groundtruth/f5_plate.json`, `scripts/stats_parity.py`, `tests/product/test_experiments.py`, `tests/product/test_microscope.py`, `web/src/components/experiment/**`, `web/src/lib/experiment.ts`, `web/e2e/experiment.spec.ts` (task_0014) | lead |
| `docker/**`, `.dockerignore`, `docs/project-entrypoints.json`, `build.bat`, `run.bat`, `run-mcp.bat`, `build.sh`, `run.sh`, `run-mcp.sh`, `scripts/build_product.py`, `scripts/check_architecture.py`, `docs/VERSIONS.md`, `README.md`, `THIRD_PARTY.md`, `tests/fixtures/**` | worker **packaging** |

Inward dependency rule (enforced by `scripts/check_architecture.py`):
`domain` imports nothing from the package; `sources`, `engines`, `measure`,
`qc`, `labels_io`, `render`, `fixtures`, `evaluation`, `groundtruth`, `tracking`, `stats` import only `domain` and `settings`;
`store`, `jobs`, `batches`, `events`, `pipeline`, `paging`, `filters`, `environment`, `edits`, `launcher`, `projects`,
`experiments`, `report`, `agent` import
those plus `domain`/`settings` (`agent` uses only `domain` ports and `settings`; it reaches tools through the
`ToolCaller` port, never through `mcp_server`); `app` composes everything below it; `api`,
`mcp_server`, `cli` import only `app`, `domain`, `settings` (and
`logging_setup`); `napari_viewer` (interface, imported lazily by `cli view`) imports
only `app`, `domain` and `napari`. Interfaces never import `sources`, `engines` or `store`.

## 3. Module APIs (frozen signatures)

### sources (worker sources-render)

```python
# sources/__init__.py
def parse_ref(ref: str) -> ParsedRef            # validates grammar; INVALID_ARGUMENT field="ref"
def resolve_source(ref: str, settings: Settings) -> ImageSource
def find_images(settings: Settings, *, query: str | None, folder: str | None,
                offset: int, limit: int) -> tuple[list[ImageListItem], int]   # (page, total)
```

Reference grammar: `idr:<positive int>`; `zarr:https://<host>/<path>` (the
OME-Zarr image group; HTTPS only; host must be in `settings.allowed_hosts`,
else `SOURCE_FORBIDDEN`); `file:<path>` relative to `settings.resolved_data_root`
or absolute inside it (resolve symlinks; anything outside → `SOURCE_FORBIDDEN`).
`settings.offline` → remote refs fail with `SOURCE_UNREACHABLE` "offline mode".
Canonical ref strings: `idr:6001240`, `zarr:https://host/a/b.zarr`, `file:demo/f2_synthetic.ome.tif` (POSIX separators, relative to data root).

Readers: NGFF 0.4 multiscales (`.zattrs` `multiscales`, `omero` channels and
windows, `coordinateTransformations` scale → µm; units `micrometer`,
`nanometer`, `millimeter` converted to µm) through zarr 3 (`zarr_format=2`) and
fsspec HTTP; TIFF/OME-TIFF via tifffile (OME `PhysicalSizeX/Y/Z` with units,
series 0, pyramid levels from `series.levels`); PNG via Pillow (single level,
no pixel size; RGB treated as 3 channels). IDR resolution: IDR JSON API
`https://idr.openmicroscopy.org/api/v0/m/images/<id>/` → project/screen name →
`https://livingobjects.ebi.ac.uk/idr/zarr/v0.4/<idrNNNNX>/<id>.zarr` (moved from
`uk1s3.embassy.ebi.ac.uk` on 2026-12-18); cache the
mapping and metadata JSON under `<cache_dir>/sources/`. Remote reads time out
(10 s connect, 60 s total per chunk) → `SOURCE_UNREACHABLE`. Size limits:
plane larger than `max_plane_side` on any axis or `h*w*4 > max_plane_bytes`
→ `INPUT_TOO_LARGE` field `plane.level` with a recovery naming the smallest
level that fits. Remote bytes per `read_plane` call bounded by
`max_download_bytes`. `ImageSource` objects are thread-safe; chunk reads use
an in-memory LRU bounded to 256 MiB per process.

### render (worker sources-render)

```python
TILE_SIZE = 256
def render_image_tile(source: ImageSource, *, t: int, z: int, scale: int, tx: int, ty: int,
                      channels: list[ChannelRender]) -> bytes        # PNG RGB
def render_label_tile(labels: np.ndarray, *, downsample: float, scale: int, tx: int, ty: int,
                      mode: LabelTileMode, highlight: int | None) -> bytes   # PNG RGBA
def render_overlay(plane: np.ndarray, labels: np.ndarray, *, low_pct: float = 1.0,
                   high_pct: float = 99.8, max_side: int = 1024) -> bytes    # PNG RGB
def label_color(label: int) -> tuple[int, int, int]                 # stable palette shared with the web legend
```

Tile geometry (OpenSeadragon-compatible): `scale` is a power of two ≥ 1
(level-0 pixels per tile pixel). Tile `(tx, ty)` covers level-0 pixels
`[tx*256*scale, min((tx+1)*256*scale, W))` × the same in y; output size is the
covered extent divided by `scale`, rounded up. The renderer reads the pyramid
level with the largest downsample ≤ `scale` and resamples by area mean (image)
or nearest (labels). Image composite: per channel `(v-low)/(high-low)` clipped
to [0, 1], multiplied by the channel colour, additively blended, clipped,
8-bit. Label `fill`: palette colour, alpha 110; `contour`: 1-pixel boundaries
(neighbour differs, tile edges padded by one pixel from the label array),
alpha 255; `highlight` label drawn opaque in `#FFFFFF` contour plus `#22D3EE`
fill alpha 140. Out-of-range tiles → `INVALID_ARGUMENT`.

### engines, measure, qc, labels_io, fixtures (worker engines-measure)

```python
# engines/__init__.py
def create_engines(settings: Settings, *, gpu_driver=None) -> dict[EngineName, SegmentationEngine]   # lazy model loading
# engines/baseline.py  class BaselineEngine   — Otsu + distance-transform watershed, deterministic, no downloads
# engines/cellpose.py  class CellposeEngine   — cellpose 3.1 nuclei; normalize=False; seeds fixed;
#     torch threads fixed per process; weights from cellpose's model dir (respect CELLPOSE_LOCAL_MODELS_PATH);
#     missing weights while offline or unreachable → MODEL_UNAVAILABLE; CUDA failure → CPU retry recorded
#     in effective_params["device_fallback"]. A run that ran on CUDA records effective_params["gpu"] =
#     {name, compute_capability, driver_version (gpu_driver(): nvidia-smi, read once), cuda_runtime, cudnn}.
#     CellposeEngine(settings, *, model_dir=None, weights_url=WEIGHTS_URL, gpu_driver=None);
#     ensure_weights(cancel, progress)
#     downloads the pinned files (size + SHA-256 checked, TLS verified) from https://www.cellpose.org/models,
#     the one fixed download host outside the image allow-list; it also prefetches weights for images.
# engines/bioimageio.py  class BioimageioEngine  — pinned bioimage.io model (PINNED_MODELS, default
#     AFFABLE_SHARK) through bioimageio.core; BioimageioEngine(settings, *, models_dir=None).
#     Files in <models_dir>/bioimageio/<rdf_id>/<version>/ (models_dir = settings.resolved_models_dir);
#     a missing file is downloaded from the pinned zoo artifact URL (fixed host hypha.aicell.io, TLS
#     verified against the OS trust store) unless offline → else MODEL_UNAVAILABLE; a file whose size or
#     SHA-256 differs from its pin, an RDF that fails validation or declares other files, or a self-test
#     outside the tolerance → MODEL_INVALID; verified files that cannot be loaded or self-tested on a
#     device (PyTorch, driver, memory) → MODEL_UNAVAILABLE. Any CUDA failure (load, self-test, inference)
#     unloads the CUDA pipeline and retries on CPU, recorded in effective_params["device_fallback"] as for
#     Cellpose. The self-test (packaged test input vs. output, RDF tolerance) runs at the first load per
#     process and device and on every pull. params.model: the RDF ID or "nuclei" (alias of the default);
#     diameter_px, flow_threshold, cellprob_threshold and tile_overlap are accepted but not applied (native
#     scale) and listed in effective_params["ignored_params"]. Output: seeded watershed of
#     foreground/boundary maps; SegmentationOutput.model = ModelIdentity; effective_params records RDF
#     version and sha256, source, preprocessing, block size and halo, postprocessing, self_test.
# engines/_common.py  download_pinned(...) — shared by both engines; first removes partial files
#     (.<name>.*.part) of the same pin untouched for STALE_PARTIAL_S (15 min), left by a killed process.
#     Implements PinnedModelProvider: pinned_models() and pull_model(rdf_id, cancel, progress).

# measure.py
def measure(labels: np.ndarray, intensity: np.ndarray, pixel_size: PixelSize | None) -> pd.DataFrame
    # columns exactly MEASUREMENT_COLUMNS in order; px columns in analysis pixels;
    # µm columns NaN without pixel size; area_um2 == area_px * px.x * px.y exactly;
    # circularity = 4π·area/perimeter² (perimeter = skimage perimeter); touches_border ∈ {0, 1};
    # empty labels → zero-row frame with the same columns and dtypes
def write_csv(df: pd.DataFrame, path: Path) -> None     # UTF-8, comma, header, dot decimal, NaN → empty
def read_csv(path: Path) -> pd.DataFrame
def empty_table() -> pd.DataFrame                # zero rows, MEASUREMENT_COLUMNS, COLUMN_DTYPES
COLUMN_DTYPES: dict[str, str]                    # int64 for label/bbox/touches_border/area_px, else float64
UNIT_COLUMNS: tuple[str, ...]                    # the *_um and *_um2 columns

# qc.py
def qc_findings(labels: np.ndarray, table: pd.DataFrame, *, downsample: float,
                intensity: np.ndarray | None = None) -> list[QcFinding]
    # intensity (the raw analysis plane) enables low_contrast; without it that rule is skipped.
    # flags: tiny (area < 0.25 × median; not for labels of an over-split cluster, which is merged, not
    # deleted), border (touches_border), low_contrast (mean intensity below the 5th percentile of
    # object means and < 1.2 × local background), over_split_candidate (adjacent labels whose union
    # is convex: each part < 0.7 × median area and the whole cluster's union solidity ≥ 0.9; pairs
    # join most convex first and a join that drops the cluster below 0.9 is skipped),
    # under_merge_candidate (area > 2.5 × median and solidity < 0.85). bbox in level-0 pixels.
    # Each finding carries action (task_0011): merge (over_split_candidate), split (under_merge_candidate),
    # delete (tiny), ignore (low_contrast, border), and metric: the triggering measurement as short text
    # ("3 labels", "2.6× median area, solidity 0.78", "9 px", "1.05× background", "edge touch").
def object_flags(findings: list[QcFinding]) -> dict[int, list[QcFlag]]

# labels_io.py
def write_labels(path: Path, labels: np.ndarray, pixel_size: PixelSize | None) -> None
    # OME-TIFF, uint16 when max ≤ 65535 else uint32, axes YX, PhysicalSizeX/Y in µm, zlib compression
def read_labels(path: Path) -> tuple[np.ndarray, PixelSize | None]
def labels_sha256(labels: np.ndarray) -> str    # hash of C-order little-endian bytes + dtype + shape header
def storage_dtype(labels: np.ndarray) -> np.dtype          # uint16 when max ≤ 65535 else uint32
def to_storage_dtype(labels: np.ndarray) -> np.ndarray     # labels cast to storage_dtype
def label_file_format(file_name: str) -> LabelFileFormat   # by suffix: .ome.tif(f), .tif(f), .png, .npy;
    # anything else → INVALID_ARGUMENT field file
def read_label_file(data: bytes, file_name: str,
                    expected_shape: tuple[int, int] | None = None) -> tuple[np.ndarray, LabelFileFormat]
    # one 2-D plane (singleton leading axes dropped); integer or bool dtype (bool TIFF, .npy and
    # 1-bit PNG become uint8), values 0..2**32-1; .npy is read with allow_pickle=False; PNG modes
    # L, I, I;16, 1. Shape and dtype come from the TIFF series, .npy header or PNG header before
    # any pixel is decoded: > MAX_LABEL_PIXELS → INPUT_TOO_LARGE, shape ≠ expected_shape →
    # INVALID_ARGUMENT, other content → SOURCE_INVALID; every error names field file and carries
    # LABEL_FILE_RECOVERY
    # (domain.errors.label_file_too_large(size, limit): the INPUT_TOO_LARGE field file error that
    # App, CLI and REST raise for an upload above max_labels_upload_bytes)
def write_ome_zarr(path, plane, labels, pixel_size, *, image_name, channel_name, window) -> None
    # NGFF 0.4, zarr v2 ("/" chunk keys): image array "0" (yx, µm scale when known, omero window =
    # the run's normalization range) and labels/segmentation (image-label source "../../")

# fixtures.py
def synthetic_nuclei(seed: int = 7, size: int = 256) -> tuple[np.ndarray, np.ndarray]   # F2: uint16 image, uint16 labels
def write_synthetic(path: Path, seed: int = 7) -> Path    # OME-TIFF with PhysicalSizeX/Y = 0.5 µm
```

### app-exec (worker app-exec)

Run store layout: `<runs_dir>/<run_id>/{manifest.json, labels.ome.tif,
measurements.csv, overlay.png, run.log.jsonl}`. A run is written under
`<runs_dir>/.partial/<run_id>/` and committed by one directory rename; startup
sweeps `.partial`. Failed runs are committed with `status: failed`, the error
and `run.log.jsonl` only. A failure in `fetch` fails the job without writing
a run (a manifest pins input hashes it could not compute). Cancelled jobs
commit nothing. Liveness: each store instance holds an OS lock on
`<runs_dir>/.owners/<instance>.lock` for its lifetime and writes
`<runs_dir>/.partial/<run_id>.owner` beside every partial run; job records
carry an `owner` field. The startup sweep removes only partial runs, and job
recovery cancels only unfinished records, whose owner lock can be acquired
(the writer is gone), so a CLI run and a server share one run store safely. Job records persist in
`<runs_dir>/.jobs/<job_id>.json`. Run IDs: `run_<YYYYMMDDTHHMMSSZ>_<8 hex>`
(UTC); job IDs: `job_<12 hex>`. A finished run is never modified.

Pipeline stages run in the single compute worker thread in this order with
`CancelToken.raise_if_cancelled()` between stages: `fetch` (resolve source,
read plane, SHA-256 of the raw plane bytes) → `normalize` (float32,
`(x - p_low)/(p_high - p_low)` with the configured percentiles, not clipped) →
`segment` → `postprocess` (remove objects < `min_size_px`, relabel
sequentially) → `measure` (`measure.measure` with the raw plane as intensity
and the analysis pixel size) → `write` (labels, CSV, overlay, manifest with
artifact SHA-256 and stage timings, run log; commit).

`JobManager`: one worker thread, at most one running job and
`settings.queue_capacity` queued; full queue → `BUSY` with `retry_after_s`.
Idempotency key scope: (key, canonical JSON of the request); same key with
different arguments → `INVALID_ARGUMENT` field `idempotency_key`. Cancel of a
queued job is immediate; of a running job takes effect at the next stage
boundary. `wait` blocks up to `min(timeout_s, 30)`.

`EventBus`: thread-safe publish from any thread; strictly increasing `seq`;
ring buffer of the last 1000 events for `replay(since)`; asyncio subscribers
receive events through `loop.call_soon_threadsafe`.

Measurement filters (`filters.py`, grammar `bia.filter/1` documented in
`schemas/measurements.md`): clauses `<column> <op> <number>` joined by
`and` (case-insensitive); ops `> >= < <= == !=`; column ∈ `MEASUREMENT_COLUMNS`;
ASCII digits and white space only; at most 1024 characters and 16 clauses;
anything else → `INVALID_ARGUMENT` field `filter`. A µm column in a run without
pixel size → `UNITS_UNAVAILABLE` field `filter`. Errors are `FilterTextError`
(a `BiaError`) carrying the `[start, end)` span of the offending clause. Sort by
one column. The same module computes the Measurements tab views (histogram bins
over all objects with matched counts, seeded scatter sample, CSV chunks).

Cursors (`paging.py`): opaque URL-safe base64 JSON `{"o": offset, "q": tag}`
where the tag is `sha256("<offset>:<digest>")[:16]` and the digest binds the
query arguments and a snapshot token (run ID for measurements; newest run ID at
the first page for run lists; listing size for image folders and IDR
containers; item count for batch items); a different query, a changed snapshot
or an edited offset or tag → `CURSOR_EXPIRED` (field `cursor`, "repeat without
cursor"); text that is not a cursor at all → `INVALID_ARGUMENT`.

```python
# app.py — the only state owner; every interface calls these methods.
def build_app(settings: Settings | None = None, *, start_worker: bool = True,
              watch_store: bool = False) -> App
class App:
    settings: Settings
    events: EventBus
    def close(self) -> None
    def status(self) -> StatusInfo
    def overview(self) -> Overview                      # serialised ≤ 4 KiB; trims recent_runs to fit
    def find_images(self, query: str | None = None, folder: str | None = None,
                    limit: int = 25, cursor: str | None = None) -> ImagePage
    def inspect_image(self, ref: str) -> ImageMetadata
    def histogram(self, ref: str, plane: PlaneSelection, bins: int = 256) -> Histogram
    def image_tile(self, ref: str, *, t: int, z: int, scale: int, tx: int, ty: int,
                   channels: list[ChannelRender]) -> bytes
    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo
    def job(self, job_id: str, action: Literal["status", "wait", "cancel"] = "status",
            timeout_s: float = 30.0) -> JobInfo
    def list_jobs(self) -> list[JobInfo]
    def list_runs(self, limit: int = 50, cursor: str | None = None, ref: str | None = None) -> RunPage
    def get_run(self, run_id: str) -> RunManifest
    def artifact_path(self, run_id: str, name: str) -> Path     # only names listed in the manifest
    def measurements(self, run_id: str, filter: str | None = None, sort: str | None = None,
                     descending: bool = False, columns: list[str] | None = None,
                     limit: int = 50, cursor: str | None = None,
                     offset: int | None = None) -> MeasurementsPage   # offset (REST only) excludes cursor
    # Measurements tab (task_0012)
    def check_filter(self, run_id: str, filter: str | None) -> FilterCheck   # never raises for bad text
    def measurement_summary(self, run_id: str, filter: str | None = None, histogram: str | None = None,
                            x: str | None = None, y: str = "mean_intensity", bins: int = 40,
                            sample: int = 2000) -> MeasurementSummary
    def export_measurements(self, run_id: str, filter: str | None = None, sort: str | None = None,
                            descending: bool = False, columns: list[str] | None = None) -> MeasurementsExport
    def saved_filters(self, run_id: str) -> SavedFilters     # <runs_dir>/.filters/<run_id>.json, bia.saved-filters/1
    def save_filter(self, run_id: str, name: str, filter: str) -> SavedFilters
    def delete_filter(self, run_id: str, name: str) -> SavedFilters   # idempotent
    def object_detail(self, run_id: str, label: int) -> ObjectDetail
    def label_at(self, run_id: str, x: float, y: float) -> int  # 0 = background
    def qc_findings(self, run_id: str) -> list[QcFinding]
    def label_tile(self, run_id: str, *, scale: int, tx: int, ty: int, mode: LabelTileMode,
                   highlight: int | None = None) -> bytes
    def overlay_png(self, run_id: str) -> bytes
    def reproduce(self, run_id: str, client: str | None = None) -> JobInfo
    def reproduce_report(self, original_run: str, new_run: str) -> ReproduceReport
    def ensure_demo_data(self) -> list[str]             # writes F2 into <data_root>/demo; returns refs
    # Published models pinned by engines that implement PinnedModelProvider (task_0004)
    def list_models(self) -> list[PinnedModelInfo]
    def pull_model(self, rdf_id: str, *, cancel: CancelToken | None = None,
                   progress: ProgressFn | None = None) -> ModelPullReport   # unknown ID → INVALID_ARGUMENT field model
    # MCP traffic, recorded by mcp_server and published as events
    def record_mcp_call(self, record: McpCallRecord, exchange: McpExchange | None = None) -> None
        # exchange: request/response JSON text (each ≤ 64 KiB, truncation flagged); the last 200 are kept
    def mcp_call_detail(self, call_id: str) -> McpCallDetail   # unknown/evicted call → INVALID_ARGUMENT field call_id
    def mcp_client_seen(self, session_id: str, client: str | None, transport: McpTransport) -> None
        # McpTransport = "http" | "stdio" | "in-process"
    def mcp_client_gone(self, session_id: str) -> None
    def mcp_calls(self, limit: int = 100) -> list[McpCallRecord]
    def mcp_clients(self) -> list[McpClientInfo]
    # Built-in assistant (task_0009); see "Built-in assistant" below
    async def attach_assistant_tools(self, caller: ToolCaller) -> None
    def detach_assistant_tools(self) -> None
    def assistant_status(self) -> AssistantStatus
    def create_conversation(self) -> Conversation          # no provider → MODEL_UNAVAILABLE with the hint
    def conversation(self, conversation_id: str) -> Conversation
    def ask(self, conversation_id: str, request: AssistantMessageRequest) -> tuple[Conversation, str]  # BUSY while a turn runs
    async def run_assistant_turn(self, conversation_id: str, turn_id: str) -> None   # never raises
    def transcript(self, conversation_id: str) -> Transcript   # bia.transcript/1
    def transcript_markdown(self, conversation_id: str) -> str
    # Runs & Provenance and Evaluation (task_0005)
    def run_history(self, limit: int = 200) -> list[RunHistoryItem]    # runs and cancelled jobs, newest first
    def lineage(self, run_id: str) -> Lineage                       # ancestors and all descendants
    def compare_runs(self, run_a: str, run_b: str) -> CompareReport  # read-only; bia.compare/1; run_a == run_b → INVALID_ARGUMENT (field run_b)
    def ground_truth_sets(self) -> list[GroundTruthInfo]
    def fetch_ground_truth(self, set_id: str, progress: Callable[[str], None] | None = None) -> GroundTruthInfo
    def missing_segmentations(self, request: EvaluateRequest) -> list[SegmentRequest]   # set images without a run per engine
    def evaluate(self, request: EvaluateRequest, client: str | None = None) -> EvalReport   # bia.eval/1; see selection rule below
    def list_evaluations(self) -> list[EvalSummary]
    def get_evaluation(self, eval_id: str) -> EvalReport
    def evaluation_artifact_path(self, eval_id: str, name: str) -> Path
    def tracking_status(self, limit: int = 20) -> TrackingStatus     # limit ≤ 200
    # napari consumer and manual edits (task_0006)
    def import_labels(self, run_id: str, data: bytes, file_name: str,
                      client: str | None = None) -> RunManifest     # child run, engine manual-edit
    def view_data(self, run_id: str) -> RunView   # plane (or None + reason), writable labels copy, table, contrast
    def open_in_napari(self, run_id: str) -> NapariLaunch
    def artifact_archive(self, run_id: str, name: str) -> bytes   # ZIP of a directory artifact
```

`client` strings: `studio`, `cli`, `api`, `mcp:<clientInfo.name>`.

### batches and IDR browsing (task_0007)

```python
class App:
    def start_batch(self, request: BatchRequest, client: str | None = None) -> BatchInfo   # create, return or resume
    def batch(self, batch_id: str, action: Literal["status", "wait", "cancel"] = "status",
              timeout_s: float = 30.0, limit: int = 200, cursor: str | None = None) -> BatchInfo  # items = one page
    def list_batches(self, limit: int = 50) -> list[BatchSummary]                          # newest first
    def batch_summary_csv(self, batch_id: str) -> str
```

`BatchRequest`: `refs` (1–200 image references) **or** `query` and/or
`folder` (a `find_images` selection, e.g. `query="idr-dataset:7754"` or
`folder="b20/images"`), `plane`, `params`, `idempotency_key` (generated as
`batch-<16 hex>` when absent). The selection is expanded once at creation (only
`kind == "image"` entries; more than 200 → `INVALID_ARGUMENT`; none →
`INVALID_ARGUMENT`; duplicate refs → `INVALID_ARGUMENT` field `refs`); the
engine must be available (`MODEL_UNAVAILABLE`). A request without a `device`
runs on `settings.device`, resolved before the idempotency lookup.

`BatchManager` (`batches.py`, service layer, owned by the App): one coordinator
thread runs queued batches in order (at most `settings.queue_capacity` queued →
`BUSY`), one item at a time. Each item is submitted through
`App.start_segmentation` (validation reads the metadata; `BUSY` is retried after
`retry_after_s`, at most 5 s) and waited on, so a batch never has more than one
remote read in flight and its items are ordinary jobs and runs (job `client` =
the batch's client). Item states: `queued`, `running`, `succeeded`, `failed`
(with `ErrorPayload`; a validation failure has no job and no run; a failed run
keeps its `run_id`), `cancelled`. Batch states: `queued`, `running`, then
`succeeded` (all items), `failed` (none succeeded), `partial`, or `cancelled`
(some items not processed; `stop_reason` says why: `cancel_requested`,
`server_restart` or `internal_error`, which clients localize; `message` is the
English text for agents). Cancel (`action="cancel"`,
`POST /api/batches/{id}/cancel`, `bia batch --cancel ID`, Ctrl+C in `bia batch`)
lets the running item finish and marks the remaining items `cancelled`; a
queued batch is cancelled at once; a batch owned by another live process is
cancelled through `<runs_dir>/.batches/<batch_id>.cancel`, read by its
coordinator between items.

Idempotency scope: `(key, canonical JSON of the request without the key)` per
run store, the same rule as segmentation jobs. Same key and request: while the
batch is queued or running the call returns it; once it has stopped the call
**resumes** it: items that are not `succeeded` (or whose run is no longer
stored) are requeued, `resumes` and each item's `attempts` count up, succeeded
items keep their `run_id`, timestamps and attempt count. Same key with another
request → `INVALID_ARGUMENT` field `idempotency_key`. Batch keys survive
restarts (unlike job keys): records persist atomically in
`<runs_dir>/.batches/<batch_id>.json` (`{"version":1,"owner":…,"batch":BatchInfo}`);
at start-up an unfinished batch whose owner lock is free becomes `cancelled`
(`stop_reason` `server_restart`, message `server restart`); a running item whose
run was committed takes that run's status, `object_count`, `finished_at` and
duration (a failed run's `error`), a running item without a stored run ends
`cancelled` without `run_id` (its `job_id` stays), and the batch can be resumed
by key. Several processes on one run store (a CLI beside `bia serve`): the
record on disk is the truth for every batch a process is not running itself
(reads reload a changed record), and every claim (start with a key, resume,
cancel, recovery of a dead owner's batch) runs under the exclusive OS lock
`<runs_dir>/.batches/.claim.lock` after re-reading the record, so a key names
one batch per store, a batch runs in one process at a time, and a resume of a
batch another live process queued or runs returns it. A claim waits up to 30 s
for the lock (`BUSY`, `retry_after_s` 1, after that). Records that share a key
from before this rule resolve to the oldest. The 200 newest finished batches
are kept (a record another process resumed is never evicted). Batch IDs: `batch_<YYYYMMDDTHHMMSSZ>_<8 hex>`.
Unknown batch → `JOB_NOT_FOUND` field `batch_id`.

`BatchInfo` (`bia.batch/1`, `schemas/batch.schema.json`): `batch_id`, `state`,
`idempotency_key`, `client`, `created_at`, `started_at`, `finished_at`,
`resumes`, `cancel_requested`, `message`, `stop_reason`, `current` (running item index),
`counts` (`total`, `queued`, `running`, `succeeded`, `failed`, `cancelled`),
`request`, `items` (`BatchItem`: `index`, `ref`, `name`, `state`, `attempts`,
`job_id`, `run_id`, `object_count`, `area` = `AreaBox {unit µm²|px, min, q1,
median, q3, max}` of object areas, `started_at`, `finished_at`, `duration_s`
= job runtime, `error`) and `next_cursor` for item pages. `BatchSummary` is the
same without `items`. Summary CSV (UTF-8, comma, header, one row per item):
`index,ref,name,status,attempts,run_id,object_count,area_unit,area_median,area_q1,area_q3,duration_s,started_at,finished_at,error_code,error_message`
(`area_unit` `um2` or `px`). Events on the existing bus: `batch.created`,
`batch.updated` (start, each item change, cancel request, resume),
`batch.finished`; `data` = `BatchSummary` without `request`.

IDR browsing (`sources.idr.browse_idr`, through `find_images`): `query`
`idr-study:<text>` → IDR projects whose name contains the text (the project list
is cached for a day under `<cache_dir>/sources/idr-projects.json`),
`idr-project:<id>` → its datasets, `idr-dataset:<id>` → its images. Paging is
passed to the IDR JSON API (`/api/v0/m/...?offset=&limit=`), one request per
page; `total` is the API's `totalCount` and is the cursor snapshot.
`ImageListItem` gains `kind` (`image`, `project`, `dataset`), `children`
(datasets of a project, images of a dataset) and `shape` (`(t, c, z, y, x)` of
an IDR image from the listing). A non-numeric ID → `INVALID_ARGUMENT` field
`query`; offline → `SOURCE_UNREACHABLE`. IDR pixel data still comes from the
EMBL-EBI S3 endpoint; when it refuses connections every IDR item of a batch
fails with `SOURCE_UNREACHABLE` and the batch completes.

3-D stacks: a batch analyses one 2-D plane per image (`plane.z` index, middle
plane by default, or `max` projection) within the existing working-set limits;
volumetric 3-D segmentation is out of scope of task_0007.

Manifest engine record (`EngineRecord`): `name`, `version`, `model_id`,
`model_sha256`, `device`, `effective_params` and, for engines that run a pinned
published model, `model` = `ModelIdentity {rdf_id, version, weights_format,
sha256}` (`sha256` of the weights file); `model` is absent for `cellpose` and
`baseline`. Engine names (`EngineName`): `cellpose`, `bioimageio`, `baseline`;
`StatusInfo.engines` lists every engine with `available` and `reason`, which
the Studio engine selector shows.

### experiments and statistics (task_0014)

```python
class App:
    def list_experiments(self) -> list[ExperimentSummary]                                   # newest first
    def create_experiment(self, request: CreateExperimentRequest, client=None) -> Experiment    # revision 1
    def get_experiment(self, experiment_id: str, revision: int | None = None) -> Experiment
    def edit_experiment(self, experiment_id: str, edit: ExperimentEdit, client=None) -> Experiment
    def experiment_layout_csv(self, experiment_id: str) -> str
    def preview_plate_import(self, experiment_id: str, folder: str, pattern: str | None = None) -> PlateImportPreview
    def analyze_experiment(self, experiment_id: str, request: AnalyzeExperimentRequest, client=None) -> BatchInfo
    def experiment_wells(self, experiment_id: str) -> WellTable
    def experiment_stats(self, experiment_id: str, metric: StatsMetric | None = None,
                         test_family: TestFamily = "kruskal_dunn") -> StatsResult
    def experiment_file(self, experiment_id: str, key: str, name: str) -> Path              # figure or export
    def plate_fixture(self) -> PlateFixtureInfo
    def fetch_plate_fixture(self, progress=None) -> PlateFixtureInfo                       # F5, SHA-256 pinned
```

`projects.ExperimentStore(runs_dir)` owns the documents (`StoreLock`, atomic
writes). `ExperimentEdit` = `expected_revision` + 1–50 ops applied atomically:
`upsert_condition`, `remove_condition`, `assign` (wells → condition or `null`,
`replicate`), `exclude` (wells + `reason`, mandatory, 3–200 characters after trimming),
`include`, `set_reference`, `set_images` (`WellImage` well/ref/field/source),
`set_analysis`, `import_layout` (CSV text), `restore` (revision), `rename`. An
edit that changes nothing writes no revision. `restore` copies the layout of the
earlier revision (name, reference, conditions, wells, images, exclusions) and
keeps the current `analysis` block whole (channels, parameters and the batch run
with them are one unit written by `analyze_experiment`). Concentrations and
`positive_threshold` must be finite (`Infinity`/`NaN` → 422 `INVALID_ARGUMENT`). Layout CSV columns
`well,condition,compound,concentration,unit,replicate` (`,` or `;`, BOM
accepted, UTF-8); `parse_layout_csv` names the offending line; conditions keep
the order of first appearance; each compound gets one hue with its concentrations as shades (light = lowest), other conditions a separate palette (`projects.recolor`); the reference defaults
to the first condition without compound or at concentration 0.

Import: `preview_plate_import` lists a data-root folder (≤ 200 images), reads
the well of vendor files from their metadata (bioio `standard_metadata` row and
column) and otherwise from the file name (Operetta `r02c03f01`, IN Cell
`B - 03(fld 2)`, `Well B03`, a generic `B03`/`B3`, or a custom regex with named
groups `row`, `col`, `field`); unreadable files are listed with `CODE: message`.
Nothing is stored until a `set_images` edit confirms it.

`analyze_experiment` checks `expected_revision`, validates the channels on the
first image and starts one task_0007 batch (idempotency key
`<experiment_id>-<16 hex of refs, plane, params>`, so a repeat resumes), then
records `analysis.batch_id` as a new revision. A concurrent edit made meanwhile
does not lose the batch: it is recorded on the newest revision when the mapped
images are unchanged (the batch depends only on refs, plane and parameters);
when the images changed, the new batch is cancelled and the call is
`REVISION_CONFLICT`. Readouts per run (cached CSV per
run, marker channel and ring width): nuclear marker mean, cytoplasm ring mean
(`expand_labels`, `ring_px` = 5), `marker_ratio` = nucleus / ring, focus =
variance of the Laplacian of Gaussian (σ = 1 px) of the square root of the
background-subtracted (p1) nuclear plane divided by its squared mean (exposure
invariant; the same score chooses the best-focus plane of a Z stack); per well:
nuclei count (sum over fields), median area (µm² or px), median ratio, median
marker mean, `positive_pct` (threshold: `analysis.positive_threshold` or the
95th percentile of the reference wells' nuclei).

`experiment_stats` (`bia.stats/1`, cached per revision, batch state, metric and
test under `.projects/<id>/cache/stats/<key>/`): groups (n wells, excluded,
objects, median, IQR, mean, SD, tested), omnibus, comparisons against the
reference (median difference, Cliff's delta and magnitude, p, adjusted p,
`ns`/`*`/`**`/`***` at 0.05/0.01/0.001), one 4PL fit per compound with ≥ 4
concentrations above 0 and > 4 wells (refused fits carry `message`), QC
(`focus`: below median − 3 × 1.4826 × MAD; `count_outliers`: Tukey far-out
fences 3 × IQR; both over all analysed wells, `wells` lists the flagged wells
still included, flagged wells already excluded are named in `detail` and do not
make the check `warn`; `edge_effect`: median of edge wells / median of interior wells,
each normalised by its condition median, pass within 1/1.1 … 1.1), the
exclusions with reasons, notes, the Methods text (exclusions and their reasons
included) and `files` (`key`, `uri` and `url` prefixes, figure and export
names). Files: `conditions`, `dose_response`, `heatmap`, `objects` as SVG
(text kept as text) and PNG at 300 dpi (matplotlib, Agg); `per_well.csv`,
`tidy.csv` (one row per well and readout, with exclusion reasons),
`objects.csv`, `methods.txt`, and `result.json` (the complete result). An
undefined test (every well has the same value, so Kruskal–Wallis H and p are
NaN; or a group without variance for Welch) gives `omnibus: null`, no
comparisons and a note — never a number. REST, CLI and Studio always get the
complete result, whatever the number of conditions. Only the MCP tool keeps its
result within 16 KiB: conditions without analysed wells are left out, then the
Methods text is shortened (full text in `methods.txt`), then the last
conditions (never the reference) are left out of `groups` and `comparisons`;
`truncated: true` and a note name `files.uri` + `result.json`, the complete
result as a resource.

Fixture F5 (`bia fixtures fetch f5`, pins in `groundtruth/f5_plate.json`):
BBBC013 v1 (U2OS FKHR-EGFP translocation, 96 wells, two drugs in dose series,
CC BY 3.0) converted to 2-channel OME-TIFF `f5/plate/BBBC013-NN-R-CC.ome.tif`
plus `f5/layout.csv` derived from the published plate map, and one CC BY 4.0
sample per vendor format from `downloads.openmicroscopy.org`
(`f5/vendor/{czi,nd2,lif,oir,vsi}`, `SOURCES.txt` with licence and credit).
`fetch_f5(settings, progress=None, *, samples=True, cancel=None, received=None)`:
`samples=False` fetches only the plate and its layout (the Home example),
`cancel` (`CancelToken`) is checked between 1 MiB download blocks and converted
wells (`CANCELLED`; verified files are kept), `received` gets the bytes received.

Home quick analysis (task_0013), shared by Home, REST and the CLI:

```python
class App:
    def quick_presets(self) -> list[QuickPreset]                     # bia.preset/1
    def quick_estimate(self, fields: int, area_px: int) -> RunEstimate
    def quick_examples(self) -> list[QuickExample]
    def prepare_quick_example(self, example_id: str) -> QuickExample  # unknown ID → INVALID_ARGUMENT field example_id
    def cancel_quick_example(self, example_id: str) -> QuickExample
```

`RunEstimate {fields, seconds?, per_field_seconds?, runs, engine, device?}` comes
from `quick_presets.estimate_quick_run(settings, fields, area_px, params)`,
which `plan_quick_analysis` (`bia quick --dry-run`, `QuickAnalysisPlan.estimate`)
also calls. It reads only `manifest.json` of the newest 400 run folders, newest
first, and creates no state. A run is comparable when it succeeded with the same
engine, model and requested device (and ran on that device unless `auto` was
requested) and its analysed level-0 plane area is within a factor of 2 of
`area_px`, the median `size_y × size_x` of the detected fields
(`DetectedField.size_y/size_x`, level-0 pixels). `seconds` = median
`finished_at − created_at` of at most 20 such runs × `fields`. Without a
comparable run `seconds`, `per_field_seconds` and `device` are null and no
number is shown. All current presets run the same segmentation and share the
estimate.

`QuickExample {id, folder, layout_csv?, network, download_bytes, licence,
source?, citation?, ready, unavailable?: "offline", preparation?}` with
`ExamplePreparation {state: JobState, stage?: write|download|convert, progress,
bytes_done, bytes_total, cancel_requested, started_at, finished_at?, error?}`.
`synthetic-plate` writes the six two-channel (`nuclei`, `marker`) 256 × 256 F2
fields `demo/plate/synthetic_<A01…B03>.ome.tif` (0.5 µm pixels; marker in 0, 30
and 70 % of the nuclei per column) and `demo/plate_layout.csv` (Control, Low,
High; rows are replicates) in the call; present files are kept. `bbbc013`
fetches the F5 plate and layout only (32 405 205 bytes, CC BY 3.0) on one
background thread per App (`examples.QuickExamples`; a second prepare while it
runs returns the running state; `App.close` cancels it); offline mode →
`SOURCE_UNREACHABLE`. Preparation state is kept in memory only; files on disk
make an example `ready`. Nothing is written outside the data root.

### evaluation, ground truth and tracking (task_0005)

`evaluation.py` is pure computation on label images: per-threshold matching and
metrics, set totals, the TP/FP/FN error overlay, area statistics with the
1-D Wasserstein distance and object matching between two runs. `groundtruth/`
owns the pinned sets (`GROUND_TRUTH_SETS = {"f3": "f3_bbbc039.json", "b20": "b20_bbbc039.json"}`; `b20`
pins BBBC039 test images 11–30 for the task_0007 batch proof, disjoint from F3), their
download, extraction and SHA-256 verification, and mask decoding (BBBC039
masks are PNGs whose red channel holds small values that differ between touching
nuclei; instances are the 8-connected components of equal value).

Evaluation store: `<runs_dir>/evals/<eval_id>/{report.json, report.csv,
overlay_<engine>_<image>.png}`, written under `evals/.partial/<eval_id>/` and
committed by one rename; `eval_id` = `eval_<YYYYMMDDTHHMMSSZ>_<8 hex>`. A report
is never modified. `EvalReport` (`bia.eval/1`) records the ground-truth set and
its pins, the evaluated runs, per-engine and per-image `ThresholdMetrics`
(t = 0.50 … 0.95), missing images, the frozen gate (`FrozenGate`) and the
MLflow record (`TrackingRecord`); each `EngineEvaluation` records the `params`
its runs share. Run selection: without `runs`, per image and engine the newest
succeeded level-0 run without a parent whose `SegmentationParams` equal the
engine defaults (`SegmentationParams(engine=E)`, `device` ignored) is scored, so
tuned runs and their reproductions never mix into the default evaluation;
`missing_segmentations` lists the images without such a run. Explicit `runs`
must share one parameter set per engine (`device` ignored), else
`INVALID_ARGUMENT` (field `runs`) names the differing keys.
`CompareReport` (`bia.compare/1`) records the
relation of two different runs (`run_a == run_b` is `INVALID_ARGUMENT`), `same_input`,
object counts and delta, `AreaComparison`
(µm² when both runs have a pixel size, else px; `bin_edges`, `counts_a`,
`counts_b` are optional and absent only in a budget-trimmed MCP result),
`MatchStats` at IoU ≥ 0.5 (with the Difference categories of task_0011, below) and the manifest diff (`ManifestChange` list,
unchanged-key count; `schema`, `run_id`, `client`, `created_at`,
`finished_at`, `timings` and `artifacts` are not compared).

Port `Tracker` (`domain/ports.py`): `log_run(manifest, run_dir)`,
`log_evaluation(report, eval_dir)`, `status(limit)`, `sync(load)`, `close()`.
`tracking.create_tracker(settings)` returns the disabled tracker when
`BIA_MLFLOW_URI` is unset and reports the reason when MLflow is not installed
or the store is unusable. Settings: `BIA_MLFLOW_URI` (`Settings.mlflow_uri`),
`BIA_MLFLOW_UI_URL` (`Settings.mlflow_ui_url`, link target of the Studio; the
link opens the classic runs view `#/experiments/<id>/runs?workflowType=machine_learning`).
Each run is one MLflow run (tags `bia.kind=run`, `bia.run_id`, parameters from
the request and engine, metrics object count and stage timings, artifacts
`manifest.json` and `overlay.png`); each evaluation is one MLflow run (tag
`bia.kind=evaluation`, metrics `<engine>.f1_iouNN`, `<engine>.ap_iouNN`,
`<engine>.mean_matched_iou`, artifacts `report.json` and `report.csv`), and every
evaluated run's MLflow run receives its per-image metrics, the `bia.eval_id` tag
and its overlay under `evaluation/`.

### Segmentation workbench (task_0011)

Difference categories (`evaluation.categorize`, used by `compare_runs` and
`compare_objects`, cached per run pair): pairs with IoU ≥ 0.5 are matched one
to one as above. Among the unmatched objects, an object is a *part* of another
when ≥ 50 % of its area lies inside it. An A object with ≥ 2 B parts is
*split*; a B object with ≥ 2 A parts that are not split is *merged*; the other
unmatched A objects are *removed* and B objects *added*. `MatchStats` adds
`split`, `merged`, `added`, `removed` (default 0), with `only_a = removed +
split + Σ|merged A|` and `only_b = added + merged + Σ|split B|`.
`App.compare_objects(run_a, run_b) -> CompareObjects {run_a, run_b,
iou_threshold, matched: [(a, b)], split: [{a, b: [...]}], merged: [{b, a:
[...]}], added: [b], removed: [a]}`; both runs must be succeeded and of the
same plane (else `INVALID_ARGUMENT` field `run_b`); its list lengths equal
`compare_runs(...).matching`.

Diameter range: `DIAMETER_MIN_PX = 3`, `DIAMETER_MAX_PX = 300`, the
`DiameterPx` type of `SegmentationParams.diameter_px` and of the MCP
`segment`/`segment_batch` arguments; out of range (or NaN) →
`INVALID_ARGUMENT` "Invalid diameter_px: must be between 3 and 300 px, got 0."
with the same message and recovery over REST, MCP and the CLI
(`domain.errors.invalid_value_message`); only the field differs (REST and CLI
`params.diameter_px`, MCP `diameter_px`). `App.segment_params() ->
SegmentParamsInfo {defaults, ranges: {param: ParamRange{min, max,
exclusive_min, exclusive_max}}, tile_size_px, max_edit_side_px (4096)}` is
derived from the model's JSON Schema.

`App.estimate_diameter(DiameterRequest{ref, plane, norm_low, norm_high}) ->
DiameterEstimate {ref, plane, z_resolved, shape, diameter_px, diameter_um,
suggested_px (rounded to 0.1, clamped to the range), method, region, objects,
seconds}`: with an available Cellpose engine (port `DiameterEstimator`) the
nuclei size model on the central ≤ 512 px crop of the normalised plane, equal to
the diameter a run with `diameter_px` null uses (waits ≤ 30 s for a running
segmentation, then `BUSY`); otherwise `otsu-components`, the median equivalent
diameter of Otsu foreground components ≥ 15 px. No objects → `INVALID_ARGUMENT`
field `plane`.

Live job detail: `JobInfo.timings` lists each finished stage's `StageTiming`
the moment it finishes (one `job.updated` per stage); they are the same records
the manifest's `timings` holds. `JobInfo.tiles: TileProgress {done, total,
rows, cols} | None` reports the network tiles of tiled engines (port
`TileFn`, the optional fifth argument of `SegmentationEngine.segment`): Cellpose
computes its grid as `cellpose.core.run_net` 3.1 tiles the rescaled plane and
counts tiles with a forward hook (`effective_params["tiles"] = {rows, cols,
total}`); baseline (whole plane) and bioimageio (bioimageio.core tiles
internally) report none. The first tile report of a grid (`done` 0) and the
last are always published; while a grid is in progress the tile reports carry
the progress, so every `job.updated` pairs `tiles.done` with the progress of
that count.

Manual-edit `edits`: `RunManifest.edits: EditSummary {merge, split, paint,
erase} | None` (requires `edit`), the editor's operation counts sent with the
import (`App.import_labels(..., edit_counts=...)`, REST query `edits` as JSON;
invalid → `INVALID_ARGUMENT` field `edits`). The Studio counts brush, fill and
polygon as paint and eraser and delete as erase; undone operations are not
counted. With `edits` the lineage edge label is `manual-edit 1 merge` (non-zero
counts joined by commas); without it `manual-edit +A −R ~C` as before.

QC thumbnails and editor data: `App.qc_thumbnail(run_id, index)` (96 × 96 PNG
of finding `index`, square crop of its box plus 4 px, its labels outlined in
palette colours, other labels grey), `App.plane_png(run_id)` (8-bit grey PNG
of the analysis plane, the run's normalisation percentiles as window) and
`App.labels_npy(run_id)` (labels as `.npy`, stored dtype little-endian). The
raw analysis plane is cached per plane SHA-256 (4 planes, 256 MiB).

`EngineDescriptor` adds `weights` (text naming the weights file and SHA-256
prefix, null for the algorithmic baseline) and `licence` (SPDX: Cellpose
`BSD-3-Clause`, bioimage.io model licence, baseline `MIT`).

### Built-in assistant (task_0009)

`agent/` (service layer) holds the Studio's built-in assistant. Ports in
`domain/ports.py`:

```python
class AgentProvider(Protocol):          # name "ollama" | "anthropic", model, endpoint, local
    async def complete(self, system: str, messages: Sequence[AgentMessage],
                       tools: Sequence[ToolDefinition]) -> AgentReply
class ToolCaller(Protocol):             # client (MCP clientInfo name)
    async def list_tools(self) -> list[ToolDefinition]
    async def call(self, name: str, arguments: dict[str, Any]) -> ToolCallOutcome
```

* Providers (`agent/providers.py`): `OllamaProvider` (`POST <BIA_AGENT_OLLAMA_URL>/api/chat`, non-streaming,
  `tools`, temperature 0, seed 0, `num_ctx` 32768, `num_predict` 1024) and `AnthropicProvider`
  (`POST https://api.anthropic.com/v1/messages`, `anthropic-version: 2023-06-01`, tool_use/tool_result blocks,
  temperature 0). Settings: `BIA_AGENT_PROVIDER` (`ollama`/`anthropic`), `BIA_AGENT_MODEL`,
  `BIA_AGENT_OLLAMA_URL` (default `http://127.0.0.1:11434`), `ANTHROPIC_API_KEY` (also `BIA_ANTHROPIC_API_KEY`;
  `SecretStr`, sent only in the `x-api-key` header, never stored, logged or returned). Unreachable or failing
  providers → `MODEL_UNAVAILABLE` with a recovery. Without a complete configuration `AssistantStatus.configured`
  is false with a `hint`; the Studio disables the input and the MCP Console panels keep working.
* Tools: the definitions are the product server's own `tools/list`; calls go through an in-process MCP client
  session (`mcp_server.connect_in_process`, clientInfo `studio-assistant`, transport `in-process`) opened by
  the HTTP interface's lifespan, so every call passes the same handlers, recorder, budgets and errors as an
  external client. Each `ToolCallCard` carries the server's `call_id`, request/response bytes and latency,
  taken from this call's own `tools/call` record (same session and tool, not seen before the call); when the
  recorder skipped the record the card has no `call_id` and zero bytes rather than another call's numbers.
* Loop: one turn at a time (`BUSY` otherwise), ≤ 20 tool calls per turn, an overall turn deadline of 600 s
  (`TURN_DEADLINE_S`; past it the turn fails with `MODEL_UNAVAILABLE` and the assistant is free again),
  conversations in memory (≤ 20, until restart). The first turn of a conversation starts with an `overview`
  call the loop makes itself (card 1; a tool use and its result in the model's history). The system prompt
  requires the inspect → segment → job wait → measurements (filter) workflow, child runs through
  `parent_run`, and a closing line
  `Sources: run_id=<run_id>; filter=<filter|none>; manifest=bia://runs/<run_id>/manifest.json`.
  An empty reply, or one cut off at the length limit (`stop_reason` `length`/`max_tokens`), is asked for
  again once; a second one fails the turn with `MODEL_UNAVAILABLE` ("The model returned no answer"). Empty
  replies never enter the provider history. `AssistantMessageRequest.text` is stripped; a blank question is
  `422 INVALID_ARGUMENT`.
* Checks (`agent/citations.py`): citations `run`/`filter`/`manifest` with `in_text`; a filter citation is
  emitted for filters a `measurements` call of this turn applied to the run, and for the Sources line's
  filter when an earlier turn measured it on that run. A number is `grounded` when a tool argument or result
  of the conversation holds it at the answer's precision (newest calls searched first); a number only a
  question holds is not grounded and is marked `in_question`. An answer is cited when it names a run the
  tools returned, or has a Sources line and used no run; numbers of an uncited answer have `cited: false`. A
  filter named in the Sources line that no `measurements` call applied to the named run is a `filter`
  citation with `measured: false`. Such an answer, or one that states numbers without a Sources line, is sent
  back to the model once (`AssistantTurn.checks`).
* Transcript: `bia.transcript/1` JSON receipt (`schemas/transcript.schema.json`) and a Markdown rendering of
  the same `Transcript` (tool table with call IDs and bytes, answers with ungrounded numbers marked `[n?]` and
  the other numbers of an uncited answer `[n*]`, citations, totals — `ungrounded_numbers` and
  `uncited_numbers` — provider, tokens; cost 0 for a local provider, null for a paid one).
* Cold start receipt (`mcp_server.measure_cold_start`): a fresh in-process session (clientInfo
  `bia-cold-start`) records `initialize`, `tools/list` and `overview` with the server-measured bytes against
  2 KiB, 8 KiB and 4 KiB.

### Training, model registry and object classifier (task_0015)

Modules: `registry` (service; owner of `<runs_dir>/.models`), `training`
(service; the training slot and worker processes), `training_worker` (leaf; a
script run as `[python, "-I", training_worker.py, <job_dir>]`), `active` (leaf;
ranking) and `classifier` (leaf; scikit-learn and skops). The App is their
composition root and the only caller.

TrainingSet: the newest succeeded `manual-edit` run per image and plane (image
key `<ref>#t<t>c<c>z<z|mid>l<level>`), optionally limited to a data-root folder
(`project`, the `file:<folder>/` prefix matched case-insensitively; the task_0013
project replaces it). The split is by image with the fixed seed 0: images are
ordered by SHA-256 of `"0:<key>"` and the first `max(1, round(0.2 n))` validate,
so an image's place depends only on its key. `ready` needs ≥ 3 images
(`TRAINING_MIN_IMAGES`); `hash` is SHA-256 of the keys, label hashes and splits.

`App.training_set(project) -> TrainingSet`, `plan_training(TrainingRequest) ->
TrainingPlan` (the dry run), `start_training(TrainingRequest, client) ->
TrainingJob` (`INVALID_ARGUMENT` field `project` when not ready, `BUSY` while
another training job of this run store runs, in any process: an OS lock on
`.models/training/.active.lock`), `training(id)`, `list_training(limit)`,
`training_control(id, pause|resume|stop)` (only the owning process's running
job; else `INVALID_ARGUMENT`), `wait_training(id, timeout_s ≤ 30)`. The worker
interpreter is `BIA_TRAINING_PYTHON` (`Settings.training_python`, default the
server's own interpreter); it must have the pinned Cellpose 3.1.1.3 and PyTorch
(a CUDA build for GPU). Protocol: the App writes `spec.json` (images as
normalised `.npy` planes and labels, base weights, hyperparameters, device,
`production_diameter`) and `control.json` (`run`/`pause`/`stop`); the worker
prints `BIA-EVENT {json}` lines (`started`, `epoch` with train/validation loss,
learning rate, seconds without paused time, GPU utilisation and memory (NVML,
else `nvidia-smi`), `state`, `finished`), saves `weights.pt` and predicts the
validation images with the candidate and the base version. Stop keeps the
checkpoint: the run is registered as a `stopped` candidate. A job left running
by a dead server is marked failed (`server restart`) at the next start.

Registry (`bia.registry/1` in `.models/registry.json`, `bia.model/1` per version
in `.models/versions/<v>/version.json` with `weights.pt`): versions `base`
(pinned pretrained weights) and `v1`, `v2`, ...; statuses `candidate`,
`stopped`, `production`, `archived`, `rejected`. Every write takes
`expected_revision`; another revision → `REVISION_CONFLICT` (HTTP 409, exit 3).
`App.models() -> ModelsPage`, `model_version(v) -> ModelVersion`,
`registry_state() -> RegistryState`, `set_model_status(ModelStatusRequest
{action: promote|reject|rollback, version, expected_revision})`,
`set_auto_train(AutoTrainRequest)`. Promotion gate, frozen before the first
full run: F1 at IoU 0.5 on the validation images (TP, FP and FN summed over
images) improves by ≥ 0.03 and no validation image drops by > 0.02; a failing
version cannot be promoted (`INVALID_ARGUMENT` naming the reasons and the worst
image with its correction run). Rollback replays the promotions as a stack
(promote pushes, rollback pops) and restores the previous production version.
The Cellpose engine runs `params.model` `nuclei` = the production version at
job start, or `nuclei@<version>`; `EngineRecord.model_version` and
`RunSummary.model_version` record it, so a promotion or rollback affects new
runs only.

`App.export_model(v) -> ModelExportInfo`: a bioimage.io 0.5 package (TorchScript
of the Cellpose network, normalised input, flows and cell probability output,
test tensors from a validation image) under `.models/versions/<v>/bioimageio/`,
validated by `bioimageio.spec` and self-tested by the bioimageio engine
(`BioimageioEngine.test_package`) on its own test tensors; not `base`.

`App.active_learning(limit ≤ 50, project) -> ActiveLearningPage`: the newest
uncorrected Cellpose run per image ranked by `active.RULE` (0.30 low cell
probability + 0.15 flow error + 0.35 disagreement with the baseline engine +
0.10 unusual object size + 0.10 QC split/merge flags), each suggestion with its
reasons (signals ≥ 0.3).

Object classifier (`bia.classifier/1` in `<runs_dir>/.classifiers/<id>/` beside
`model.skops`): `App.train_classifier(ClassifierTrainRequest{name, classes
(2-8), examples [{run_id, label, class_name}], features?, held_out_examples?})`
needs ≥ 5 examples per class (`INVALID_ARGUMENT` field `examples`), fits a
histogram gradient boosting classifier (100 iterations, learning rate 0.1) on
70 % of the examples per class (seed 0) and reports the held-out confusion
matrix, accuracy and `passed` = accuracy ≥ 0.80 (frozen). With
`held_out_examples` (a separate set, 1-5000 objects, whose runs hold no training
example, else `INVALID_ARGUMENT` field `held_out_examples`) it fits on every
example and scores that set; `ClassifierVersion.held_out_examples` records it
(null for the stratified share). A feature is a `bia.measurements/1` column
or a classifier descriptor computed when the classifier is trained or applied,
so runs measured earlier need no new columns: `area_to_median` and
`intensity_to_median` (the object's `area_px` and `mean_intensity` over the
medians of the run's objects) and `extent` (area over bounding-box area) come
from the table; `inscribed_ratio`, `concavity_depth`, `intensity_cv`,
`rim_ratio`, `contrast_ratio`, `opening_loss`, `opened_parts`,
`protrusion_ratio`, `protrusion_count` (opening with a disc of 0.35 equivalent
radii), `opening_loss_wide`, `protrusion_ratio_wide` (0.5 radii),
`defect_count`, `peak_count`, `bright_spot_ratio`, `dim_share` and
`neighbour_contact` are measured on the label image and the raw analysed plane, which is re-read with its SHA-256 checked. When that plane
cannot be read, training or applying such a classifier fails with the source
error code, names the features and the run, and suggests measurement columns
only. The default features are the 12 size, shape and intensity columns,
`touches_border` and all 19 descriptors; an unknown name → `INVALID_ARGUMENT`
field `features`.
Files are written and read only in the skops format with the recorded SHA-256;
a pickle or other file, a hash mismatch or an untrusted type → `MODEL_INVALID`.
`apply_classifier(ClassifierApplyRequest{classifier_id, run_ids})` stores
`.classes/<run_id>/<classifier>.json`; `MeasurementsPage.classes` carries the
newest class column of the page's rows; `class_fractions(run_ids)` gives the
per-run counts and fractions for the Experiment tab.

Events: `training.updated` (job created, each epoch, state change, control
request; data = `TrainingJob` without `log`), `training.finished` (terminal
state; same data) and `registry.changed` (every registry write; data =
`RegistryState` without `history`).

### napari consumer, manual edits and OME-Zarr labels (task_0006)

napari is an optional extra (`uv sync --extra napari`: `napari[pyqt6]`,
`napari-ome-zarr`). Nothing in the service layers imports napari; only
`napari_viewer` does, and only when `bia view` runs. CI does not install it.

Manual edit (`edits.write_manual_edit`, called by `App.import_labels`): the
parent must be a succeeded run; the file is at most
`Settings.max_labels_upload_bytes` (`BIA_MAX_LABELS_UPLOAD_BYTES`, default
160 MiB) → else `INPUT_TOO_LARGE` field `file`; it must hold one plane of the
parent's analysis shape (`input.shape`, checked from the file header before the
pixels are decoded, so decoding never allocates more than `input.shape` × 8
bytes) → else `INVALID_ARGUMENT` field `file`;
labels identical to the parent's → `INVALID_ARGUMENT` field `file`; more than
`MAX_OBJECTS` objects → `INPUT_TOO_LARGE`. The analysis plane is re-read and
its SHA-256 must equal `input.array_sha256` → else `SOURCE_INVALID` field `ref`
(the CSV would describe another image). Label values are kept (no
relabelling), so the label IDs a user painted stay the IDs in the CSV. The
child run copies `input` and `params`, records `parent_run`,
`edit_source: "manual-edit"`, `engine = {name: "manual-edit", model_id:
"manual-edit", version: <package>, device: cpu, effective_params:
{base_engine, base_model_id, normalization}}` (for an edit of an edit,
`base_engine` and `base_model_id` are carried over from the parent edit, so they
always name the segmentation engine), stage timings `fetch`,
`measure`, `write`, and `edit` (`LabelEdit`): `file_name` (base name only),
`file_format`, `file_bytes`, `file_sha256`, `parent_labels_sha256`,
`labels_sha256`, `added_count`, `removed_count`, `changed_count`,
`unchanged_count`, `changed_pixels` and the first 50 IDs of `added`,
`removed`, `changed` (a label is changed when present in both and any of its
pixels differ). `edit` requires `edit_source == "manual-edit"` and a
`parent_run`. Labels, CSV, overlay and QC are recomputed with the same
functions as a pipeline run; the parent directory is never touched. Import is
replay-safe: when the parent already has a succeeded `manual-edit` child whose
`edit.labels_sha256` equals the imported labels (whatever the file container),
that child is returned and no run is created; imports in one process are
serialised so a retry racing the first request also gets the first child. The
lineage edge label is `manual-edit +A −R ~C`. `reproduce` of a manual-edit
run → `INVALID_ARGUMENT` (reproduce the parent). Engine names in manifests
and summaries (`RunEngineName`) add `manual-edit`; `EngineName` (selectable
engines) is unchanged.

OME-Zarr labels export: a succeeded run (pipeline or manual edit) whose input
is a local OME-Zarr (`input.ref` starts with `file:` and `input.format` is
`ome-zarr`) also writes the directory artifact `labels.ome.zarr`
(`application/x-ome-zarr`) inside its own run directory; the source image is
never written. A directory artifact's `bytes` and `sha256` are over the sorted
lines `<relpath>\t<size>\t<file sha256>\n` (`store.directory_digest`).
`GET /api/runs/{run_id}/artifacts/labels.ome.zarr` returns it as
`application/zip` named `labels.ome.zarr.zip`; for a run without it the
`INVALID_ARGUMENT` recovery says it is written only for local OME-Zarr inputs,
and the Studio Export rows show the reason `artifacts.omeZarrLocalOnly` for
runs of any other input.

napari view (`bia view RUN_ID [--screenshot PATH]`): three layers named
`image` (the analysis plane, gray, contrast = the run's normalization range,
metadata channel/ref/plane SHA-256), `labels` (opacity 0.5) and `centroids`
(points at `centroid_y_px, centroid_x_px`, `features` = the measurement
table), all with scale = pixel size in µm (else 1 px) and a scale bar. When
the source plane is unavailable or changed, the image layer is omitted and the
reason printed. `--screenshot` needs a desktop session (it shows the window
briefly, captures it and closes).

Open in napari (`launcher.ViewerLauncher`, control C11): `StatusInfo.napari =
NapariStatus {available, version, reason}`; unavailable when napari or a Qt
binding is not installed, when the server binds a non-loopback host, or on
Linux without `DISPLAY`/`WAYLAND_DISPLAY`. `open_in_napari` → non-loopback
bind `UNAUTHORIZED`; unavailable `INVALID_ARGUMENT` field `napari`; it starts
`<python> -m bioimage_agent view RUN_ID` detached on the server machine with
the server's store settings and returns `NapariLaunch {run_id, pid, command}`;
a viewer that exits within 1.5 s → `INTERNAL` with the command to run by hand.
No MCP tool is added (the specification's tool table has none; the cold
catalog budget is unchanged).

## 4. REST and WebSocket API (worker api-cli)

All JSON bodies use the domain models (`by_alias=True`). Errors: HTTP status
from `HTTP_STATUS`, body `ErrorPayload`. Request validation failures map to
`INVALID_ARGUMENT` with the first failing field path in `field` and the message
`Invalid <parameter>: <reason>.` (`Unknown argument '<name>'.`, `Missing
required argument '<name>'.`), worded as the MCP adapter words it.

| Method and path | Result |
|---|---|
| `GET /health/live` | `{"status":"ok"}` |
| `GET /health/ready` | `{"status":"ready","version":...,"store":...}` once the App is built; `store` = `Settings.store_fingerprint` (16 hex of SHA-256 over the resolved runs dir and data root) |
| `GET /api/status` | `StatusInfo` |
| `GET /api/overview` | `Overview` |
| `GET /api/images?query=&folder=&limit=&cursor=` | `ImagePage` |
| `GET /api/images/metadata?ref=` | `ImageMetadata` |
| `GET /api/images/histogram?ref=&t=&c=&z=&level=&bins=` | `Histogram` |
| `GET /api/images/tile?ref=&t=&z=&scale=&x=&y=&ch=` | `image/png`; `ch` = `index:RRGGBB:low:high` items joined by `;` |
| `POST /api/segment` (body `SegmentRequest`) | `202 JobInfo` |
| `GET /api/segment/params` | `SegmentParamsInfo` (defaults and ranges of `SegmentationParams`) |
| `POST /api/segment/estimate-diameter` (body `DiameterRequest`) | `DiameterEstimate` |
| `GET /api/jobs` | `list[JobInfo]` |
| `GET /api/jobs/{job_id}` | `JobInfo` |
| `POST /api/jobs/{job_id}/cancel` | `JobInfo` |
| `GET /api/jobs/{job_id}/wait?timeout_s=` | `JobInfo` |
| `POST /api/batches` (body `BatchRequest`) | `202 BatchInfo`; the same `idempotency_key` and request returns or resumes the batch |
| `GET /api/batches?limit=` | `list[BatchSummary]` (`limit` ≤ 500) |
| `GET /api/batches/{batch_id}?limit=&cursor=` | `BatchInfo` (`limit` ≤ 200 items, default all) |
| `POST /api/batches/{batch_id}/cancel` | `BatchInfo` (stops at the next item boundary) |
| `GET /api/batches/{batch_id}/wait?timeout_s=` | `BatchInfo` |
| `GET /api/batches/{batch_id}/summary.csv` | `text/csv` download `<batch_id>_summary.csv` |
| `GET /api/runs?limit=&cursor=&ref=` | `RunPage` |
| `GET /api/runs/{run_id}` | `RunManifest` |
| `GET /api/runs/{run_id}/measurements?filter=&sort=&descending=&columns=&limit=&cursor=&offset=` | `MeasurementsPage`; `columns` comma-separated; `limit` ≤ 5000 for the UI table (MCP keeps ≤ 50); `offset` instead of `cursor` for the virtualised table |
| `GET /api/runs/{run_id}/measurements/check?filter=` | `FilterCheck` (`bia.filter/1`): canonical text, clauses, matched count, or `error` + `span`; always 200 for bad text |
| `GET /api/runs/{run_id}/measurements/summary?filter=&histogram=&x=&y=&bins=&sample=` | `MeasurementSummary`: stats, histogram (all vs. matched, edges over all objects, `bins` ≤ 200), scatter sample (≤ 10 000 points, seeded) |
| `GET /api/runs/{run_id}/measurements.csv?filter=&sort=&descending=&columns=` | streamed `text/csv` of the matching rows (`<run_id>_measurements_filtered.csv`), headers `X-BIA-Rows`, `X-BIA-Filter` |
| `GET /api/runs/{run_id}/filters` | `SavedFilters` (`bia.saved-filters/1`) |
| `PUT /api/runs/{run_id}/filters/{name}` (body `{"filter"}`) | `SavedFilters`; validated and stored canonical; ≤ 50 per run; name 1–60 printable characters without `/` or `\`, not `.`/`..` |
| `DELETE /api/runs/{run_id}/filters/{name}` | `SavedFilters` (idempotent) |
| `GET /api/runs/{run_id}/objects/{label}` | `ObjectDetail` |
| `GET /api/runs/{run_id}/label-at?x=&y=` | `{"label": int}` |
| `GET /api/runs/{run_id}/qc` | `list[QcFinding]` |
| `GET /api/runs/{run_id}/qc/{index}/thumbnail` | `image/png` 96 × 96 |
| `GET /api/runs/{run_id}/plane.png` | `image/png`, analysis plane in grey |
| `GET /api/runs/{run_id}/labels.npy` | `application/octet-stream`, labels as `.npy` |
| `GET /api/runs/{run_id}/label-tile?scale=&x=&y=&mode=&highlight=` | `image/png` |
| `GET /api/runs/{run_id}/artifacts/{name}` | file download with `Content-Disposition`; directory artifacts (`labels.ome.zarr`) as `application/zip` `<name>.zip` |
| `POST /api/runs/{run_id}/import-labels?filename=&edits=` (raw body, `application/octet-stream`; optional `edits` = `EditSummary` JSON) | `201 RunManifest` (manual-edit child; a replay of the same label content returns the existing child with the same `201` response, like `/api/segment` with an `idempotency_key`); body over `max_labels_upload_bytes` → `413 INPUT_TOO_LARGE` (checked from `Content-Length` and while streaming); empty body → `INVALID_ARGUMENT` |
| `POST /api/runs/{run_id}/open-in-napari` | `202 NapariLaunch`; loopback-bound servers only |
| `POST /api/runs/{run_id}/reproduce` | `202 JobInfo` |
| `GET /api/runs/{run_id}/reproduce-report?new_run=` | `ReproduceReport` |
| `GET /api/runs/history?limit=` | `list[RunHistoryItem]` (`limit` ≤ 500) |
| `GET /api/runs/compare?a=&b=` | `CompareReport` |
| `GET /api/runs/compare/objects?a=&b=` | `CompareObjects` (Difference categories per label) |
| `GET /api/runs/{run_id}/lineage` | `Lineage` |
| `GET /api/ground-truth` | `list[GroundTruthInfo]` |
| `GET /api/evaluations` | `list[EvalSummary]` |
| `POST /api/evaluations` (body `EvaluateRequest`) | `201 EvalReport`; runs synchronously |
| `GET /api/evaluations/{eval_id}` | `EvalReport` |
| `GET /api/evaluations/{eval_id}/artifacts/{name}` | file download (`report.json`, `report.csv`, overlays); `Content-Disposition` file name `<eval_id>_<name>` |
| `GET /api/training/set?project=` | `TrainingSet` |
| `POST /api/training/plan` (body `TrainingRequest`) | `TrainingPlan` (dry run) |
| `POST /api/training` (body `TrainingRequest`) | `202 TrainingJob`; `BUSY` while another training job runs |
| `GET /api/training?limit=` | `list[TrainingJob]` (newest first, `limit` ≤ 200) |
| `GET /api/training/{training_id}` | `TrainingJob` |
| `POST /api/training/{training_id}/{pause|resume|stop}` | `TrainingJob` |
| `GET /api/training/{training_id}/wait?timeout_s=` | `TrainingJob` |
| `GET /api/active-learning?limit=&project=` | `ActiveLearningPage` |
| `GET /api/models` | `ModelsPage` |
| `GET /api/models/registry` | `RegistryState` (`bia.registry/1`) |
| `POST /api/models/status` (body `ModelStatusRequest`) | `RegistryState`; stale `expected_revision` → `409 REVISION_CONFLICT` |
| `POST /api/models/auto-train` (body `AutoTrainRequest`) | `RegistryState` |
| `GET /api/models/{version}` | `ModelVersion` (`bia.model/1`) |
| `POST /api/models/{version}/export` | `ModelExportInfo` (runs synchronously) |
| `GET /api/models/{version}/package` | `application/zip` bioimage.io package |
| `GET /api/classifiers` · `POST /api/classifiers` (body `ClassifierTrainRequest`) | `list[ClassifierVersion]` · `201 ClassifierVersion` |
| `GET /api/classifiers/{classifier_id}` | `ClassifierVersion` (`bia.classifier/1`) |
| `POST /api/classifiers/apply` (body `ClassifierApplyRequest`) | `ClassifierApplyResult` |
| `GET /api/class-fractions?run_ids=&run_ids=` | `list[ClassFractions]` (`run_ids` repeated, ≤ 500) |
| `GET /api/tracking?limit=` | `TrackingStatus` |
| `GET /api/experiments` | `list[ExperimentSummary]` |
| `POST /api/experiments` (body `CreateExperimentRequest`) | `201 Experiment` |
| `GET /api/experiments/{id}?revision=` | `Experiment` (current or an earlier revision) |
| `POST /api/experiments/{id}/edit` (body `ExperimentEdit`) | `Experiment`; stale `expected_revision` → `409 REVISION_CONFLICT` |
| `GET /api/experiments/{id}/layout.csv` | `text/csv` download `<id>_layout.csv` |
| `POST /api/experiments/{id}/import-preview` (body `PlateImportRequest`) | `PlateImportPreview` |
| `POST /api/experiments/{id}/analyze` (body `AnalyzeExperimentRequest`, with `expected_revision`) | `202 BatchInfo` |
| `GET /api/experiments/{id}/wells` | `WellTable` |
| `GET /api/experiments/{id}/stats?metric=&test_family=` | `StatsResult` (`bia.stats/1`) |
| `GET /api/experiments/{id}/files/{key}/{name}?download=` | figure (`image/svg+xml`, `image/png`) or export (`text/csv`, `text/plain`); attachment `<id>_<name>` with `download=true` |
| `GET /api/fixtures/f5` | `PlateFixtureInfo` |
| `GET /api/quick/estimate?fields=&area_px=` | `RunEstimate` (`fields` 1–200, `area_px` ≥ 1; task_0013 preset cards) |
| `GET /api/quick/examples` | `list[QuickExample]` (`synthetic-plate`, `bbbc013`); poll while a `preparation.state` is `running` |
| `POST /api/quick/examples/{example_id}/prepare` | `202 QuickExample`: synthetic data written in the call; BBBC013 download started in the background (offline → `502 SOURCE_UNREACHABLE`; unknown ID → `422 INVALID_ARGUMENT`) |
| `POST /api/quick/examples/{example_id}/cancel` | `QuickExample`; a running download stops at its next block or well (`state` `cancelled`, error `CANCELLED`) |
| `POST /api/quick/locate` (body `LocateFolderRequest {name, files: [{path, size}]}`, 1–5000 files, body ≤ 2 MiB) | `LocatedFolder {status, folder, candidates, searched}`: the folder under the data root named `name` whose complete file listing (relative `/` path and size) equals `files`; `found` (unique), `not_found`, `ambiguous` or `search_limit` (20 000 directories, depth 8); links and junctions are not followed and no file is opened; `..`, drive or `\` paths, duplicates and a larger body → `422 INVALID_ARGUMENT` (task_0013, folder dropped from the operating system) |
| `GET /api/mcp/calls?limit=` | `list[McpCallRecord]` |
| `GET /api/mcp/clients` | `list[McpClientInfo]` |
| `GET /api/mcp/calls/{call_id}` | `McpCallDetail` (record plus request/response JSON while kept) |
| `GET /api/mcp/limits` | `McpLimits` (allow-list, data root, runs dir, download and plane limits, queue, bind, token, offline, MCP byte budgets) |
| `GET /api/mcp/cold-start` | last `ColdStartReceipt` of this server process, or `null` |
| `POST /api/mcp/cold-start` | `ColdStartReceipt` measured now from a fresh in-process session |
| `GET /api/assistant` | `AssistantStatus` |
| `POST /api/assistant/conversations` | `201 Conversation`; no provider → `503 MODEL_UNAVAILABLE` with the hint |
| `GET /api/assistant/conversations/{id}` | `Conversation` (poll while `state` is `running`) |
| `POST /api/assistant/conversations/{id}/messages` (body `AssistantMessageRequest {text 1–4000 after stripping, context?: {ref?, run_id?}}`) | `202 Conversation`; the turn runs on the server's event loop; `429 BUSY` while another turn runs; blank text → `422 INVALID_ARGUMENT` |
| `GET /api/assistant/conversations/{id}/transcript.json` | `Transcript` download `<id>_transcript.json` |
| `GET /api/assistant/conversations/{id}/transcript.md` | `text/markdown` download `<id>_transcript.md` |
| `GET /api/deploy` | `DeployInfo` (task_0008): `environment` (`local`/`docker`/`kubernetes`/`slurm`), `image_variant`, installed `torch` build, four `ComputeTarget {kind, active, facts, artifacts, command}` |
| `GET /api/telemetry?window_s=` | `Telemetry`; `window_s` ∈ {300, 900, 3600} (default 900, else `INVALID_ARGUMENT` field `window_s`): sampling interval, history length, CPU count, memory total, `gpu` (`GpuInfo`, `nvidia-smi`) or `gpu_reason`, parallel `series` columns and the `QueueStats` gauge |
| `GET /api/store/usage` | `StoreUsage` (bytes of runs, run logs and other files under `BIA_RUNS_DIR`; disk total/free; cached 10 s) |
| `POST /api/runs/prune` (body `PruneRequest {older_than_days, dry_run=true, force=false, run_ids=null}`) | `PruneReport`; a dry run unless `dry_run` is false |
| `GET /api/logs?limit=&level=` | `LogPage` (newest `limit` ≤ 2000 records at `level` or above, oldest first, from the in-memory ring of `LOG_BUFFER_RECORDS` = 2000) |
| `GET /api/ci?refresh=` | `CiStatus` (`not_configured`/`offline`/`ok`/`error`; the newest run of the CI workflow with jobs and artifacts) |
| `WS /api/events?since=<seq>` | stream of `Event` JSON text frames; replays from `since` |
| `/mcp` | MCP streamable HTTP endpoint (mounted from `mcp_server`) |
| `/` and any other GET | static web client (`index.html` fallback for client routes) |

Security: `Host` header must be `127.0.0.1`, `localhost` or `[::1]` (with
port) for a loopback bind (DNS-rebinding protection); WebSocket `Origin` must
match the served origin. When a token is set every `/api`, `/mcp` and
WebSocket request needs `Authorization: Bearer <token>` or the `bia_session`
cookie; `GET /?token=<token>` sets the HttpOnly `SameSite=Strict` cookie and
redirects to `/`. No CORS headers (same-origin client). Requests from the
Studio send `X-BIA-Client: studio`, used as the job `client`.

## 5. Product MCP (worker mcp)

Official `mcp` 2.3 SDK; the low-level server API is acceptable when it is the
only way to meet the byte budgets. Same `App` instance as the REST API.
Streamable HTTP mounted at `/mcp` inside the FastAPI process (stateful
sessions, JSON responses allowed); `bia mcp --transport stdio` bridges stdio to
`http://<host>:<port>/mcp` when `/health/ready` answers (forwarding the bearer
token), otherwise serves an embedded `App` over stdio. Without `--server-url`
the bridge also requires the server's `store` fingerprint to equal the client's
own settings (same runs dir and data root); a server of another store on that
port is not bridged to: the process embeds its own `App` and logs a WARNING
naming both stores (use `BIA_PORT` or `--server-url` to reach the right server).
An explicit `--server-url` is always bridged to; a different store is then only
logged as a WARNING.

Cold catalog, ten tools (`tools/list` ≤ 8 KiB, compact JSON UTF-8 bytes):

| Tool | Arguments | Result |
|---|---|---|
| `overview` | — | `Overview` (≤ 4 KiB) |
| `find_images` | `query?` (name substring, or `idr-study:`/`idr-project:`/`idr-dataset:`), `folder?`, `limit?` (≤ 25), `cursor?` | `ImagePage` |
| `inspect_image` | `ref` | `ImageMetadata` (≤ 8 KiB) |
| `segment` | `ref`, `channel?`, `z?` (int or `"max"`), `t?`, `level?`, `engine?` (`cellpose`/`bioimageio`/`baseline`), `diameter_px?`, `flow_threshold?`, `cellprob_threshold?`, `min_size_px?`, `parent_run?`, `idempotency_key?` | `{job_id, run_id, state, queue_position}` |
| `job` | `job_id`, `action?` (`status`/`wait`/`cancel`), `timeout_s?` (≤ 30) | compact `JobInfo` |
| `measurements` | `run_id`, `filter?`, `sort?`, `descending?`, `columns?`, `limit?` (≤ 50), `cursor?`, `include_overlay?` | `MeasurementsPage` (+ PNG image content when `include_overlay`) |
| `segment_batch` | start: `refs?` (≤ 200) or `query?`/`folder?`, `channel?`, `z?`, `level?`, `engine?`, `diameter_px?`, `idempotency_key?`; existing batch: `batch_id`, `action?` (`status`/`wait`/`cancel`), `timeout_s?` (≤ 30), `cursor?`; both: `limit?` (items per page ≤ 50) | `{batch_id, state, idempotency_key, counts, resumes, cancel_requested, message?, current?, items:[{index, ref, state, run_id?, object_count?, error?:{code,message}}], next_cursor?}` ≤ 16 KiB (the page shrinks to fit); start arguments with `batch_id`, or `action`/`timeout_s`/`cursor` without it → `INVALID_ARGUMENT` |
| `experiment_stats` | `experiment_id`, `metric?` (`marker_ratio`/`marker_mean`/`positive_pct`/`count`/`area`), `test_family?` (`kruskal_dunn`/`welch_games_howell`) | the same `StatsResult` as REST and CLI, read-only, ≤ 16 KiB (shortened with `truncated: true` past ~25 conditions; complete result: resource `files.uri` + `result.json`); figures and exports are resources `files.uri` + name |
| `models` | `action?` (`list`/`describe`), `version?` (describe only) | read-only; `list`: `ModelsPage` (oldest versions dropped first to stay ≤ 16 KiB, `versions_truncated`); `describe`: `ModelVersion` (training-set images, then losses beyond the last 20 epochs dropped to fit, `training_set_images_omitted`, `losses_truncated`); `describe` without `version` or `list` with it → `INVALID_ARGUMENT` |
| `compare_runs` | `run_a`, `run_b` | `CompareReport`, read-only, inline JSON ≤ 8 KiB (`COMPARE_BUDGET`): larger results drop the area histogram (`bin_edges`, `counts_a`, `counts_b`; summaries and `wasserstein` stay) and then trim the diff (`diff_truncated`); `run_a == run_b` is `INVALID_ARGUMENT` |

`job` also accepts training job IDs (`train_…`): `status` and `wait` return the
`TrainingJob` with its last 20 epochs and 10 log lines; `cancel` →
`INVALID_ARGUMENT` (the owner stops training in the Studio or with Ctrl+C).

Resource templates: `bia://runs/{run_id}/measurements.csv` (`text/csv`),
`bia://runs/{run_id}/overlay.png` (`image/png`, ≤ 512 KiB),
`bia://runs/{run_id}/manifest.json`, `bia://experiments/{experiment_id}/files/{key}/{name}`
(SVG/CSV/TXT as text, PNG as blob; file reads are not held to the 16 KiB result budget). `scripts/mcp_smoke.py
--experiment EXP` checks `experiment_stats` for both test families and both resource kinds. Tool errors use the SDK error result
(`isError: true`) whose text is the compact `ErrorPayload` JSON. Every request
is recorded through `App.record_mcp_call` with request/response byte sizes
(UTF-8 bytes of the compact JSON-RPC request and response), latency, `session_id`,
`error_message` and `recovery`, plus the exchange text for the Tool call
inspector; sessions through `mcp_client_seen`/`mcp_client_gone`.
`McpServerHandle.serve_streams(read, write, *, transport="stdio", session_id=None)`
also serves the in-process sessions of the built-in assistant and the cold start
receipt (transport `in-process`). Byte budgets:
`initialize` ≤ 2 KiB, ordinary results ≤ 16 KiB.

## 6. CLI (worker api-cli)

`bia` (Typer). Exit codes from `EXIT_CODE`; `--json` prints the domain model.

`bia serve [--host] [--port] [--open-browser/--no-browser]` ·
`bia mcp [--transport stdio|http] [--server-url URL]` ·
`bia overview` · `bia find [QUERY] [--folder F]` · `bia inspect REF` ·
`bia segment REF [--channel N] [--z N|mid|max] [--t N] [--level N] [--engine cellpose|bioimageio|baseline]
[--diameter PX] [--flow-threshold F] [--cellprob-threshold F] [--min-size PX] [--parent-run ID]` (always waits: the embedded App's worker ends with the command) ·
`bia runs [--limit N]` · `bia show RUN_ID [--filter EXPR] [--sort COL] [--desc] [--limit N]` ·
`bia reproduce RUN_ID` (waits, prints `ReproduceReport`, exit 0 only when identical) ·
`bia jobs` · `bia demo-data [--plate]` (`--plate` also writes the synthetic Home example plate and prints its folder and layout CSV) · `bia export-schemas [--out DIR]` ·
`bia fixtures list` · `bia fixtures fetch SET_ID` (downloads and verifies a ground-truth set, e.g. `f3`) ·
`bia eval [RUN_ID ...] [--gt f3] [--engine E ...] [--segment-missing] [--list]` (prints the metrics table and gate;
`--segment-missing` first segments set images without a run and exits with the job's code if one fails) · `bia compare RUN_A RUN_B` (prints `CompareReport`) ·
`bia import-labels RUN_ID FILE` (OME-TIFF/TIFF/PNG/NPY; prints the child run and edit summary) ·
`bia estimate-diameter REF [--channel N] [--z N|mid|max] [--t N] [--level N]` (prints `DiameterEstimate`) ·
`bia view RUN_ID [--screenshot PATH]` (napari extra; opens or captures the three layers) ·
`bia batch [REF ...] [--dataset idr-dataset:ID|ID] [--query Q] [--folder F] [--from-file LIST] [--channel N] [--z N|mid|max]
[--level N] [--engine E] [--diameter PX] [--flow-threshold F] [--cellprob-threshold F] [--min-size PX] [--idempotency-key K]
[--summary-csv PATH] [--summary-json PATH]` (embedded App; prints one line per item on stderr; Ctrl+C cancels at the next
item boundary; exit 0 all succeeded, 5 cancelled, otherwise the exit code of the first item error) ·
`bia batch --cancel BATCH_ID` (also for a batch running in another process) · `bia batch --status BATCH_ID` · `bia batch --list` ·
`bia find QUERY` accepts the IDR browse queries and prints `kind`, `children` and `tczyx` ·
`bia fixtures fetch f5` (plate fixture F5 and the vendor samples) ·
`bia experiment create NAME [--plate 96]` · `bia experiment list` · `bia experiment show ID [--revision N]` ·
`bia experiment layout ID --import CSV | --export CSV` · `bia experiment images ID --folder F [--pattern RE] [--confirm]` ·
`bia experiment exclude ID WELL... --reason TEXT` · `bia experiment include ID WELL...` · `bia experiment reference ID CONDITION` ·
`bia experiment undo ID` · `bia experiment analyze ID [--nuclear C] [--marker C] [--z] [--engine] [--diameter]` (follows the batch) ·
`bia experiment wells ID` · `bia experiment stats ID [--metric M] [--test kruskal_dunn|welch_games_howell] [--out DIR]`
(`--out` writes the figures, exports and `result.json`); edits take `--expected-revision` (default the current revision) ·
`bia models list` (pinned models, file pins, cache state) ·
`bia models pull [RDF_ID]` (default every pinned model: download missing files,
verify every SHA-256, run the self-test; `MODEL_INVALID`/`MODEL_UNAVAILABLE`
exit 4).

Training and registry (task_0015; `train.bat`/`train.sh` run `bia train` from any working directory):
`bia train [--project FOLDER] [--epochs N] [--learning-rate F] [--weight-decay F] [--batch-size N]
[--device auto|cpu|cuda] [--dry-run]` (dry run prints the split, base model and plan; otherwise follows
the job, Ctrl+C stops it with a checkpoint, prints the registered version; exit 0 when a candidate is
registered, else the job error's exit code) ·
`bia models registry` · `bia models show VERSION` · `bia models promote VERSION [--expected-revision N]` ·
`bia models reject VERSION [--expected-revision N]` · `bia models rollback [--expected-revision N]`
(default: the current revision; a stale one exits 3 `REVISION_CONFLICT`) · `bia models export VERSION` ·
`bia classify train EXAMPLES.csv [--name NAME] [--features COL,...] [--held-out HELD_OUT.csv]` (CSV `run_id,label,class`) ·
`bia classify list` · `bia classify apply CLASSIFIER_ID RUN_ID...`. `bia show` adds a `class` column
when a classifier was applied to the run.

Settings for models: `BIA_MODELS_DIR` (`Settings.models_dir`, default
`<cache_dir>/models`, where `cache_dir` defaults to `<BIA_HOME>/cache`). In a
development checkout the git-ignored `.cache/models` is the model cache of the
test suite (`tests/product/test_engines.py`) when neither `BIA_MODELS_DIR` nor
`BIA_CACHE_DIR` is set; set `BIA_MODELS_DIR=.cache/models` to share it with the
CLI, server and MCP. An installed package keeps the `<BIA_HOME>` default.

`bia runs prune --older-than DAYS [--apply] [--force] [--json]` (task_0008): lists the runs of
`BIA_RUNS_DIR` created more than `DAYS` (fractional) days ago and deletes them only with
`--apply`; prints `PruneReport` (`--json`) or a table (after `--apply` only the deleted runs; errors on
stderr) and one line per kept parent or run kept for an active job. Exit 0 also
when nothing matches, `INTERNAL` when a run could not be deleted. `bia runs` without a
subcommand still lists runs.

`serve` builds the App with `watch_store=True`, prints the launch URL, waits
for readiness, then opens the browser unless `--no-browser`.

## 7. Web client (worker web)

`web/`: Vite + React 19 + TypeScript strict; OpenSeadragon; Apache ECharts;
TanStack Table + Virtual; TanStack Query; zustand for presentation state;
i18next with `src/locales/en.json` (base) and `src/locales/ru.json`, loaded
before first render; Inter and JetBrains Mono bundled via `@fontsource`;
lucide icons. Talks only to the REST/WS API above. Presentation state
(active tab, viewer position, layers, selection, sort/filter, splitters,
locale, "Show engineering tabs") persists in `localStorage`. Build output
`web/dist`, served by FastAPI. `web/scripts/check-catalogs.mjs` verifies both
catalogs parse and have identical key sets. Playwright config captures
1920 × 1080 screenshots; vitest for pure logic.

Tabs delivered by task_0005: **Runs & Provenance** (history with filters and
search, lineage graph, manifest diff against the parent or any run,
Reproduce with the identical/different verdict, environment, parameter drift
and area distribution against the compared run) and **Evaluation**
(F1/AP-vs-IoU chart, metrics table, per-image heatmap, TP/FP/FN overlay,
frozen gate, MLflow runs and link, JSON/CSV exports; an empty state shows
the `bia fixtures fetch f3` and `bia eval` commands). The Images tab shows a
compact lineage graph of the open run. `web/e2e/provenance.spec.ts` checks
both tabs, keyboard reachability and axe.

Measurements tab (task_0012, R-20): the full table of the open run
virtualised with TanStack Virtual over `offset` blocks of 200 rows (any size up
to 50 000 rows, only visible blocks are fetched), header sorting and a column
chooser (persisted); a filter builder whose rows (`column op value`, joined by
AND) serialise to canonical `bia.filter/1` text, a text mode validated live by
`/measurements/check` with the error span marked inline, saved filters per run,
histogram (all vs. matching objects) and scatter (server sample) from
`/measurements/summary` with ECharts brushing that writes `>=`/`<=` clauses,
KPI tiles, Export CSV (`/measurements.csv` with the same filter and visible
columns). Sort, filter and selection are the shared presentation state of the
Images tab: selecting a row selects the object for the Images viewer and
inspector; "Show in viewer" switches to Images and zooms to the object (a
`requestFocus` issued before the viewer's first layer opens is kept by
`ViewerController` and wins over the restored initial view).
`web/e2e/measurements.spec.ts` covers the flow, keyboard and axe.

Segmentation tab (task_0011, S9, controls C6–C9): engine cards from
`StatusInfo.engines` (weights, licence, devices; estimated runtime = median
`duration_s` of the engine's succeeded runs in the history), the parameter
form validated against `GET /api/segment/params`, Run segmentation (Ctrl+Enter),
Run as child of the open run (Ctrl+Shift+Enter, `parent_run`), Estimate
diameter; Compare runs (Split, Flicker, Difference, Contours only) drawn on
canvases from `plane.png` and both runs' `labels.npy`, Difference colours and
legend counts from `/api/runs/compare/objects`; QC findings with thumbnails and
suggested actions (a row zooms the viewer to the finding's box); Manual
correction on a label draft of the analysis plane (planes ≤ 4096 px per side):
brush, eraser, fill, merge, split (cut line), polygon, pick label, brush size,
keys B, E, F, M, S, P, I, `[`/`]`, Ctrl+Z, Ctrl+Y, a 50-step undo history;
Save as child run posts the draft as `.npy` with the `edits` summary; Tile
progress and Stage timings follow `JobInfo.tiles`/`timings` from the event
stream and equal the manifest; Log shows `run.log.jsonl` of the open run.

Assistant and MCP Console (task_0009): the **Assistant** tab is the
Conversation region of `docs/design/panel_agent_mcp_v1.png` — questions with
the open image/run as context, tool-call cards (state, arguments, result
summary, request/response bytes, latency, Inspect → the MCP Console inspector),
answers with ungrounded numbers marked and citation chips (run → opens it;
CSV filter → applies the filter to the Images-tab measurements table through
`useApplyMeasurementsFilter`, a generic hook over the studio table state;
manifest → download), a child-run chip, self-check notes, the session panel
(provider, model, cost, tokens, MCP client, tools) and suggestions. Without a
provider the input is disabled (`aria-disabled`) with the hint. The **MCP
Console** tab shows the call log (rows select the inspector call), Tool call
inspector (request/response JSON with line numbers and bytes against the
16 KiB budget, CLI equivalent), Cold start receipt (measured once on open;
Measure again), Connected clients (with access), Errors & recovery, Security
& limits, Byte budget chart (last 40 calls, budget line) and Transcript export
(Markdown and JSON of the current conversation).

Experiment tab (task_0014, S14): plate map painting (click or drag a
rectangle with the legend's condition, replicate choice, clear), layout CSV
import and export, Ctrl+Z / Undo restoring the revisions replaced in this
session, exclusion mode (wells from the plate or the heatmap, mandatory
reason, include again), conditions table (wells as ranges, replicates, nuclei
counted, status, reference, add/remove), import preview with the metadata
source and confirmation, analysis (channels, engine, batch progress), results
by condition (server SVG figures), statistics table with metric and test
selectors, per-well heatmap, QC sparklines, figure downloads (SVG, PNG 300
dpi), Methods text with copy, data exports and a sample gallery (overlays of
the reference and each compound's highest dose). The document shown is the
revision the user edits: an `experiment.updated` event of a newer revision
and a `REVISION_CONFLICT` both show a reload offer instead of swapping the
document. `web/e2e/experiment.spec.ts` walks W7.

## 8. Packaging (worker packaging)

`docker/Dockerfile.cpu`: stage 1 node builds `web/dist`; stage 2 python 3.12
slim with uv installs from `uv.lock` (`--frozen --no-dev`), bakes Cellpose
`nuclei` weights into `/opt/cellpose-models` (`CELLPOSE_LOCAL_MODELS_PATH`),
records their SHA-256, bakes the pinned bioimage.io model with `bia models pull` (pins,
download and self-test from `engines/bioimageio.py`) into `/opt/bia-models`
(`BIA_MODELS_DIR`), runs as a non-root user with `BIA_HOME=/home/bia`,
`BIA_RUNS_DIR=/runs`, `BIA_DATA_ROOT=/data`; `ENTRYPOINT ["bia"]`, default
command `serve --host 0.0.0.0 --no-browser`. Launchers are generated from
`docs/project-entrypoints.json` by `scripts/project_entrypoints.py generate`.

## 9. Deploy & CI (task_0008)

Leaf modules (no imports of other product modules beyond `domain` and
`settings`): `telemetry` (`TelemetrySampler`, `NvidiaSmi`, `HostProbe`,
`parse_nvidia_smi`), `deploy` (`environment_kind`, `detect_targets`) and
`github_ci` (`GitHubCi`, `parse_run`). The App is the composition root: it
passes the job queue, the store size, `os.environ` (`build_app(environ=...)`)
and the settings in; no leaf module reads the environment itself.

App methods (REST in section 4): `telemetry(window_s=900) -> Telemetry`,
`queue_stats() -> QueueStats`, `store_usage() -> StoreUsage`,
`prune_runs(PruneRequest) -> PruneReport`, `deploy_info() -> DeployInfo`,
`ci_status(refresh=False) -> CiStatus`. No MCP tool is added (the cold catalog
is unchanged).

Telemetry: `build_app(sample_telemetry=...)` (default: on for `serve`, i.e.
`watch_store=True`) starts the daemon thread `bia-telemetry`, which samples every
`BIA_TELEMETRY_INTERVAL_S` seconds (default 5, 1–60): whole-machine CPU percent,
memory used (`total - available`), disk read/write and network receive rates
(`psutil`), the first NVIDIA GPU through `nvidia-smi --query-gpu=name,
driver_version,memory.total,memory.used,utilization.gpu` (5 s timeout, retried at
most once a minute after a failure; no GPU → `null` columns and `gpu_reason`),
the queue counts and the store size. History: the newest 3600 s in a bounded
ring (`history_s / interval_s + 1` samples). Without the thread (CLI, tests) a
request takes one sample. In a container `psutil` reads the node's (or Docker
VM's) counters, not the cgroup's.

`QueueStats`: live `running`, `queued`, `capacity`, `concurrency` (1), and the
means over the last 50 finished jobs: `avg_wait_s` (start − creation),
`avg_run_s` (finish − start), `est_clear_s` (remaining time of the running job
+ queued × `avg_run_s`; 0 when idle, null without history).

Prune: candidates are committed runs created before `now − older_than_days`.
A run that a kept run names as `parent_run` is kept (transitively, so lineages
stay whole) unless `force`. Parents of queued or running jobs are always kept,
whichever process owns the job: the set is read from the job records in
`.jobs/` (unfinished records of dead owners excluded), under the store's
cross-process lock `<runs_dir>/.prune.lock`, which a job submission that names
a `parent_run` also holds while it re-checks the parent on disk and writes its
record; so a CLI prune never removes the parent of a server job, and a job is
never queued for a parent that a prune removed. `run_ids` (≤ 500) binds a real
prune to a confirmed preview: only those runs can be deleted, every other run
counts as kept (so a listed parent of an unlisted run stays), and a run that
qualifies only after the preview is never deleted; the Studio sends the
preview's `would_delete`. Only directories directly under `BIA_RUNS_DIR` whose
name is a run ID and that are not links (symlinks or junctions, which are left
out of the preview too) are deleted: each is renamed into
`.partial/.prune-<run_id>-<hex>` (one atomic step, so a crash never leaves half
a run visible; the startup sweep removes leftovers) and then removed. `.jobs`,
`.owners`, `.partial`, evaluation reports and any other file are never touched.
Every deleted run is logged at WARNING (`run <run_id> deleted by prune`), so
one-shot CLI commands keep the record too, followed by one summary record
(`prune: N run(s) deleted, M kept as parents, A kept for active jobs, E
error(s)`). Removals publish `run.deleted` with `data` = `RunsDeleted
{run_ids}`: from the pruning process, and from every server whose store
watcher sees runs vanish (a prune in another process); the Studio then drops
the cached views of those runs. `PruneReport {dry_run, force, older_than_days,
cutoff, runs_dir, candidates, deleted, would_delete (≤ 500 listed),
would_delete_count, kept_parents (`PruneCandidate {run_id, created_at, status,
bytes, children}`), kept_active (old runs kept for queued or running jobs),
bytes_freed, errors}`.

Logs: `configure_logging` also installs an in-memory ring handler; each
`LogRecord {seq, ts, level, logger, message, fields}` carries the `extra=`
fields of the JSON log line. Successful HTTP access records (status < 400) are
left out of the ring (they stay on stderr) so the Studio's polling does not
push application records out; `token=` values are redacted as on stderr.

CI: read only when `BIA_GITHUB_REPO` (`owner/name`) and `BIA_GITHUB_TOKEN` are
both set and `BIA_OFFLINE` is false; `BIA_GITHUB_WORKFLOW` names the workflow
file (default `ci.yml`). Three requests to `https://api.github.com` (API version
2022-11-28, OS trust store): `GET /repos/{repo}/actions/workflows/{workflow}/runs
?per_page=1&exclude_pull_requests=true`, then `/actions/runs/{id}/jobs?per_page=100`
and `/actions/runs/{id}/artifacts?per_page=100`. Results are cached 60 s (errors
15 s); `refresh=true` bypasses the cache. HTTP 401/403/404/other and network
failures become `state: error` with a message that never contains the token.
The token needs read access to Actions only.

Settings: `BIA_GITHUB_REPO`, `BIA_GITHUB_TOKEN` (secret), `BIA_GITHUB_WORKFLOW`,
`BIA_IMAGE_VARIANT` (`cpu`/`cuda`, set by the images), `BIA_TELEMETRY_INTERVAL_S`.

Web: the **Deploy & CI** tab (S12 lower half plus the Overview's GPU / CPU
telemetry) — compute targets (the active one marked, VRAM and utilization bars
for the local GPU, copyable commands), GPU / CPU live sparklines, CI pipeline
stages (matrix legs merged into one stage with the worst tone and the longest
leg) and artifacts, resource telemetry with a 5/15/60 min window, the queue
gauge, the run store with Prune… (dry-run preview first; Delete is enabled only
for the previewed settings and deletes exactly the previewed runs), and the JSON
logs with a level filter.
`web/e2e/deploy.spec.ts` captures it, walks the keyboard and prune flows and
runs axe.

Deployment artifacts:

| Artifact | Contract |
|---|---|
| `docker/Dockerfile.cpu` | tag `bioimage-agent:cpu`; volumes `/runs`, `/data`, `/models` (`BIA_CACHE_DIR`); `BIA_IMAGE_VARIANT=cpu` |
| `docker/Dockerfile.cuda` | tag `bioimage-agent:cuda`; the same stages, user (uid 10001) and volumes; `uv.lock` installed without torch, then the hash-locked layer `docker/cuda/requirements-cu132.txt` (torch 2.15.0+cu132 and its NVIDIA wheels; generated and checked by `scripts/lock_cuda_layer.py [--check [--resolve]]`, disjoint from `uv.lock`) with `uv pip install --require-hashes --no-deps --extra-index-url https://download.pytorch.org/whl/cu132 --index-strategy unsafe-best-match` (torch+cu132 is only on that index, the NVIDIA wheels only on PyPI; `--check` asserts this command in the Dockerfile and `--resolve` dry-runs it for linux x86_64 / CPython 3.12 in the CI lint job); `BIA_DEVICE=auto`, `BIA_IMAGE_VARIANT=cuda`; NVIDIA driver ≥ 580 |
| `deploy/k8s/` | `job.yaml` (Job `bia-segment`: init container `demo-data`, container `segment $(BIA_REF) --engine $(BIA_ENGINE) --json`, non-root 10001, read-only root, no capabilities, seccomp RuntimeDefault, PVC `bia-runs` at `/runs`, emptyDir `/data`, `/models`, `/home/bia`, `/tmp`), `pvc.yaml`, `kustomization.yaml` |
| `deploy/overlays/kind/` | namespace `bia` (Pod Security `restricted`), image tag `ci`, `imagePullPolicy: Never`, `BIA_OFFLINE=true`, smaller requests |
| `deploy/apptainer.def` | `Bootstrap: docker-archive` of `docker save bioimage-agent:cpu` (`--build-arg ARCHIVE=...`); runscript `bia`; `%test` checks the CLI, imports and baked weights |
| `deploy/slurm/segment.sbatch` | one GPU, 4 CPUs, 16 GB, 30 min; `BIA_REF` required; `BIA_SIF`, `BIA_WORK_DIR`, `BIA_ENGINE`, `BIA_DEMO_DATA`, `BIA_EXTRA_ARGS`; `apptainer run [--nv]` with `runs` and `data` bound |
| CI job `kubernetes` | builds the CPU image as `bioimage-agent:ci`, `helm/kind-action` (pinned by commit), `kind load`, server-side dry run, applies the kind overlay, waits for the Job and requires a log object with `state: succeeded` and `object_count > 0` |
