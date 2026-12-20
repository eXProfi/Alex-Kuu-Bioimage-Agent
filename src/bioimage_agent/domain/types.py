"""Domain value types shared by every module and every interface.

These models are the single source of the public JSON shapes: the REST API
(`schemas/openapi.json`), the run manifest (`schemas/run.schema.json`,
``bia.run/1``), the event stream (``bia.events/1``) and MCP tool results are all
generated from or validated against them. Keep field names stable; additive
changes only within a schema version.

Coordinate conventions used everywhere:

* Image arrays are addressed as 5-D ``(t, c, z, y, x)``. Sources normalise any
  on-disk axis order to this order and report the original order separately.
* "Full-resolution pixel coordinates" are ``(x, y)`` at pyramid level 0.
  Viewer tiles, label lookups and object contours use this space.
* An analysis plane is read at one pyramid level; its pixel size is the level-0
  pixel size multiplied by that level's downsample factor.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    WithJsonSchema,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from .errors import ErrorPayload

RUN_SCHEMA = "bia.run/1"
MEASUREMENTS_SCHEMA = "bia.measurements/1"
EVENTS_SCHEMA = "bia.events/1"
EVAL_SCHEMA = "bia.eval/1"
COMPARE_SCHEMA = "bia.compare/1"
BATCH_SCHEMA = "bia.batch/1"
FILTER_GRAMMAR = "bia.filter/1"
SAVED_FILTERS_SCHEMA = "bia.saved-filters/1"
MODEL_SCHEMA = "bia.model/1"
REGISTRY_SCHEMA = "bia.registry/1"
CLASSIFIER_SCHEMA = "bia.classifier/1"
DETECTION_SCHEMA = "bia.detection/1"
BATCH_MAX_ITEMS = 200

# IoU thresholds of every evaluation: 0.50, 0.55, …, 0.95.
IOU_THRESHOLDS: tuple[float, ...] = tuple(round(0.5 + 0.05 * i, 2) for i in range(10))
MLFLOW_EXPERIMENT = "bioimage-agent"

SourceKind = Literal["idr", "zarr", "file"]
ImageFormat = Literal["ome-zarr", "ome-tiff", "tiff", "png", "czi", "nd2", "lif", "oir", "vsi"]
EngineName = Literal["cellpose", "bioimageio", "baseline"]
# Producer of a stored run's labels: a segmentation engine, or labels imported as a manual edit.
RunEngineName = Literal["cellpose", "bioimageio", "baseline", "manual-edit"]
LabelFileFormat = Literal["ome-tiff", "tiff", "png", "npy"]
Device = Literal["cpu", "cuda", "auto"]
JobState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
Stage = Literal["fetch", "normalize", "segment", "postprocess", "measure", "write"]
STAGES: tuple[Stage, ...] = ("fetch", "normalize", "segment", "postprocess", "measure", "write")
RunStatus = Literal["succeeded", "failed"]
EditSource = Literal["parameters", "manual-edit", "engine-change"]
LabelTileMode = Literal["fill", "contour"]
QcFlag = Literal["over_split_candidate", "under_merge_candidate", "border", "tiny", "low_contrast"]
# The correction a QC finding suggests: merge its labels, split its object, delete it, or leave it (ignore).
QcAction = Literal["merge", "split", "delete", "ignore"]

# Allowed expected object diameter in analysis pixels (controls C6 and C7). The one range every
# interface validates against: REST and MCP report the same message, the Studio reads it from
# ``GET /api/segment/params``.
DIAMETER_MIN_PX = 3.0
DIAMETER_MAX_PX = 300.0


def _diameter_range(value: float) -> float:
    if not DIAMETER_MIN_PX <= value <= DIAMETER_MAX_PX:  # also rejects NaN
        raise PydanticCustomError(
            "diameter_range",
            "must be between {min} and {max} px, got {value}",
            {"min": f"{DIAMETER_MIN_PX:g}", "max": f"{DIAMETER_MAX_PX:g}", "value": f"{value:g}"},
        )
    return value


DiameterPx = Annotated[
    float,
    AfterValidator(_diameter_range),
    WithJsonSchema({"type": "number", "minimum": DIAMETER_MIN_PX, "maximum": DIAMETER_MAX_PX}),
]

# Ordered per-object measurement columns of ``bia.measurements/1``.
# ``*_um`` / ``*_um2`` columns are empty when the run has no physical pixel size.
MEASUREMENT_COLUMNS: tuple[str, ...] = (
    "label",
    "centroid_x_px",
    "centroid_y_px",
    "centroid_x_um",
    "centroid_y_um",
    "area_px",
    "area_um2",
    "perimeter_px",
    "perimeter_um",
    "equivalent_diameter_px",
    "equivalent_diameter_um",
    "major_axis_px",
    "minor_axis_px",
    "major_axis_um",
    "minor_axis_um",
    "eccentricity",
    "solidity",
    "circularity",
    "orientation_rad",
    "bbox_min_x_px",
    "bbox_min_y_px",
    "bbox_max_x_px",
    "bbox_max_y_px",
    "mean_intensity",
    "min_intensity",
    "max_intensity",
    "integrated_intensity",
    "touches_border",
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# --------------------------------------------------------------------------- images


class PixelSize(_Model):
    """Physical size of one level-0 pixel, always normalised to micrometres."""

    x: float = Field(gt=0)
    y: float = Field(gt=0)
    z: float | None = Field(default=None, gt=0)
    unit: Literal["µm"] = "µm"


class ChannelInfo(_Model):
    index: int = Field(ge=0)
    name: str
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$", description="Display colour as #RRGGBB")
    window: tuple[float, float] | None = Field(
        default=None, description="Suggested display range (start, end) from source metadata"
    )


class LevelInfo(_Model):
    level: int = Field(ge=0)
    size_x: int = Field(gt=0)
    size_y: int = Field(gt=0)
    size_z: int = Field(gt=0)
    downsample: float = Field(ge=1, description="Level-0 pixels per level pixel along x and y")


class ImageMetadata(_Model):
    ref: str = Field(description="Canonical image reference, e.g. idr:6001240 or file:demo/f2.tif")
    name: str
    source: SourceKind
    format: ImageFormat
    original_axes: str = Field(description="Axis order on disk, e.g. 'tczyx' or 'yx'")
    size_t: int = Field(gt=0)
    size_c: int = Field(gt=0)
    size_z: int = Field(gt=0)
    size_y: int = Field(gt=0)
    size_x: int = Field(gt=0)
    dtype: str
    levels: list[LevelInfo]
    channels: list[ChannelInfo]
    pixel_size: PixelSize | None = None
    url: str | None = Field(default=None, description="Resolved remote or local source location")
    licence: str | None = None
    study: str | None = None
    organism: str | None = None
    well: str | None = Field(
        default=None, description="Plate well recorded by the vendor metadata (microscope formats), e.g. E01"
    )
    reader: str | None = Field(
        default=None, description="Reader that decoded a microscope file, e.g. bioio-czi or bioio-bioformats"
    )


class ImageListItem(_Model):
    """One ``find_images`` entry: an image, or an IDR container to browse (project or dataset)."""

    ref: str = Field(
        description="idr:<id>, zarr:<url> or file:<path> for images; idr-project:<id> or idr-dataset:<id> "
        "for containers (pass it as query to list its children)"
    )
    name: str
    kind: Literal["image", "project", "dataset"] = "image"
    format: ImageFormat | None = None
    size_bytes: int | None = None
    modified: datetime | None = None
    children: int | None = Field(default=None, ge=0, description="Datasets of a project or images of a dataset")
    shape: tuple[int, int, int, int, int] | None = Field(
        default=None, description="(t, c, z, y, x) sizes when the listing reports them (IDR)"
    )


class ImagePage(_Model):
    items: list[ImageListItem]
    next_cursor: str | None = None
    total: int | None = None


class PlaneSelection(_Model):
    """The 2-D plane an analysis reads. ``z='max'`` requests a maximum projection."""

    t: int = Field(default=0, ge=0)
    c: int = Field(default=0, ge=0, description="Channel analysed (nuclear stain for nuclei)")
    z: int | Literal["max"] | None = Field(
        default=None, description="Z index, 'max' for a maximum projection, null for the middle plane"
    )
    level: int = Field(default=0, ge=0, description="Pyramid level the plane is read at")


class ChannelRender(_Model):
    """Display settings for one channel of a viewer tile."""

    index: int = Field(ge=0)
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    low: float
    high: float

    @model_validator(mode="after")
    def _ordered(self) -> ChannelRender:
        if not self.high > self.low:
            raise ValueError("high must be greater than low")
        return self


class Histogram(_Model):
    ref: str
    plane: PlaneSelection
    bins: list[float] = Field(description="Bin edges, len(counts) + 1")
    counts: list[int]
    min: float
    max: float
    p1: float
    p99: float
    p99_8: float


# --------------------------------------------------------------------------- segmentation


class SegmentationParams(_Model):
    engine: EngineName = "cellpose"
    model: str = Field(
        default="nuclei",
        description="Cellpose model type, 'otsu-watershed' (baseline), or the pinned bioimage.io RDF ID "
        "('nuclei' selects the engine's pinned nuclei model)",
    )
    diameter_px: DiameterPx | None = Field(
        default=None,
        description="Expected object diameter in analysis pixels; null = engine default. cellpose and baseline "
        "only; bioimageio ignores it (native scale) and lists it in effective_params.ignored_params",
    )
    flow_threshold: float = Field(default=0.4, ge=0, le=3, description="cellpose only")
    cellprob_threshold: float = Field(default=0.0, ge=-6, le=6, description="cellpose only")
    min_size_px: int = Field(default=15, ge=0, le=100_000)
    norm_low: float = Field(default=1.0, ge=0, lt=50, description="Lower normalisation percentile")
    norm_high: float = Field(default=99.8, gt=50, le=100, description="Upper normalisation percentile")
    tile_overlap: float = Field(default=0.1, ge=0.05, le=0.5)
    device: Device = "cpu"

    @model_validator(mode="after")
    def _engine_model(self) -> SegmentationParams:
        if self.engine == "baseline" and self.model == "nuclei":
            self.model = "otsu-watershed"
        return self


class SegmentRequest(_Model):
    ref: str
    plane: PlaneSelection = Field(default_factory=PlaneSelection)
    params: SegmentationParams = Field(default_factory=SegmentationParams)
    parent_run: str | None = None
    edit_source: EditSource | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def _lineage(self) -> SegmentRequest:
        if self.edit_source is not None and self.parent_run is None:
            raise ValueError("edit_source requires parent_run")
        if self.parent_run is not None and self.edit_source is None:
            self.edit_source = "parameters"
        return self


class EngineDescriptor(_Model):
    name: EngineName
    version: str
    models: list[str]
    available: bool
    reason: str | None = None
    weights_cached: bool | None = None
    devices: list[Literal["cpu", "cuda"]] = Field(default_factory=lambda: ["cpu"])
    weights: str | None = Field(
        default=None, description="Weights the engine runs, e.g. 'nucleitorch_0 (sha256 89ca45e4…)'; null = algorithmic"
    )
    licence: str | None = Field(default=None, description="Licence of the engine's code and weights (SPDX)")


class ModelIdentity(_Model):
    """Identity of a pinned published model: ``engine.model`` of a run manifest."""

    rdf_id: str = Field(description="bioimage.io resource ID, e.g. affable-shark")
    version: str = Field(description="Resource version from the RDF")
    weights_format: Literal["torchscript", "pytorch_state_dict", "onnx"]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the weights file that ran")


class SegmentationOutput(_Model):
    """What an engine returns. ``labels`` is held outside the model as a NumPy array."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    labels: Any = Field(description="2-D integer label array, 0 = background")
    engine_version: str
    model_id: str
    model_sha256: str | None = None
    model: ModelIdentity | None = None
    model_version: str | None = None
    device: Literal["cpu", "cuda"]
    effective_params: dict[str, Any] = Field(default_factory=dict)


class PinnedFileInfo(_Model):
    name: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cached: bool = Field(description="Present in the model cache (not hashed by listing)")


class PinnedModelInfo(_Model):
    """A published model pinned in code (``bia models list``)."""

    engine: EngineName
    identity: ModelIdentity
    name: str
    licence: str
    source: str = Field(description="Versioned download location of the model files")
    cache_dir: str
    files: list[PinnedFileInfo]
    cached: bool = Field(description="Every pinned file is present in the cache")


class ModelSelfTest(_Model):
    """The model's own packaged test: test input through the model, compared with the test output."""

    status: Literal["passed", "failed"]
    output: str = Field(description="Output tensor compared")
    elements: int = Field(ge=0)
    mismatched_elements: int = Field(ge=0)
    mismatched_ppm: float = Field(ge=0)
    max_abs_diff: float = Field(ge=0)
    relative_tolerance: float = Field(ge=0)
    absolute_tolerance: float = Field(ge=0)
    allowed_mismatched_ppm: float = Field(ge=0)
    tolerance_source: str = Field(description="RDF config or the bioimageio.spec default")
    device: Literal["cpu", "cuda"]
    seconds: float = Field(ge=0)


class ModelPullReport(_Model):
    """Result of ``bia models pull``: files verified against their pins and the self-test passed."""

    model: PinnedModelInfo
    downloaded: list[str] = Field(description="Files fetched by this call; the rest were already cached")
    self_test: ModelSelfTest


# --------------------------------------------------------------------------- jobs


class TileProgress(_Model):
    """Network tiles of the segment stage: ``done`` of ``total`` in a ``rows`` × ``cols`` grid (row-major)."""

    done: int = Field(ge=0)
    total: int = Field(ge=1)
    rows: int = Field(ge=1)
    cols: int = Field(ge=1)


class StageTiming(_Model):
    stage: Stage
    seconds: float = Field(ge=0)


class JobInfo(_Model):
    job_id: str
    kind: Literal["segment"] = "segment"
    state: JobState
    stage: Stage | None = None
    progress: float = Field(default=0.0, ge=0, le=1)
    run_id: str = Field(description="Run ID reserved for this job's result")
    ref: str
    plane: PlaneSelection
    engine: EngineName
    parent_run: str | None = None
    client: str | None = Field(default=None, description="studio, cli, mcp:<client name> or api")
    idempotency_key: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    queue_position: int | None = None
    cancel_requested: bool = False
    object_count: int | None = None
    error: ErrorPayload | None = None
    timings: list[StageTiming] = Field(
        default_factory=list,
        description="Stages finished so far, each timed once; equal to the run manifest's timings when it succeeds",
    )
    tiles: TileProgress | None = Field(
        default=None, description="Tile progress of the segment stage; null for engines that do not tile the plane"
    )


# --------------------------------------------------------------------------- runs


class ArtifactInfo(_Model):
    name: str = Field(description="File name inside the run directory")
    media_type: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class InputRecord(_Model):
    ref: str
    name: str
    url: str | None = None
    format: ImageFormat
    reader: str | None = None
    plane: PlaneSelection
    z_resolved: int | Literal["max"] = Field(description="Concrete Z used (middle plane resolved)")
    shape: tuple[int, int] = Field(description="(height, width) of the analysed plane")
    dtype: str
    downsample: float = Field(ge=1, description="Level-0 pixels per analysis pixel")
    array_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    pixel_size: PixelSize | None = Field(
        default=None, description="Physical size of one analysis pixel (level downsample applied)"
    )
    channel_name: str | None = None
    licence: str | None = None


class EngineRecord(_Model):
    name: RunEngineName = Field(description="Engine that produced the labels; 'manual-edit' for imported labels")
    version: str
    model_id: str
    model_sha256: str | None = None
    model: ModelIdentity | None = Field(default=None, description="Pinned published model (bioimageio engine)")
    model_version: str | None = Field(
        default=None,
        description="Model registry version that ran (cellpose engine: 'base' or a trained version such as 'v2'); "
        "null for engines without a registry and for runs stored before task_0015",
    )
    device: Literal["cpu", "cuda"]
    effective_params: dict[str, Any] = Field(default_factory=dict)


class LabelEdit(_Model):
    """Imported label file of a ``manual-edit`` child run and what it changed against the parent's labels.

    Labels are compared by value: ``added`` labels exist only in the import, ``removed`` only in the
    parent, ``changed`` in both with a different pixel set. Label lists are capped at
    :data:`EDIT_LIST_MAX` entries each; the counts are exact.
    """

    file_name: str = Field(max_length=255, description="Base name of the imported file")
    file_format: LabelFileFormat
    file_bytes: int = Field(ge=0)
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the imported file bytes")
    parent_labels_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="Label content hash of the parent")
    labels_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="Label content hash of this run")
    added_count: int = Field(ge=0)
    removed_count: int = Field(ge=0)
    changed_count: int = Field(ge=0)
    unchanged_count: int = Field(ge=0)
    changed_pixels: int = Field(ge=0, description="Pixels whose label value differs from the parent")
    added: list[int] = Field(default_factory=list, max_length=50)
    removed: list[int] = Field(default_factory=list, max_length=50)
    changed: list[int] = Field(default_factory=list, max_length=50)


EDIT_LIST_MAX = 50


class EditSummary(_Model):
    """Correction operations behind a ``manual-edit`` run, as counted by the editor that saved it.

    Studio mapping: brush, fill and polygon count as ``paint``; eraser and delete as ``erase``.
    Undone operations are not counted.
    """

    merge: int = Field(default=0, ge=0, le=1_000_000)
    split: int = Field(default=0, ge=0, le=1_000_000)
    paint: int = Field(default=0, ge=0, le=1_000_000)
    erase: int = Field(default=0, ge=0, le=1_000_000)

    def describe(self) -> str:
        """Short text such as '1 merge, 2 paint'; empty when nothing was counted."""
        parts = [f"{count} {name}" for name, count in self.model_dump().items() if count]
        return ", ".join(parts)


class EnvironmentRecord(_Model):
    python: str
    platform: str
    packages: dict[str, str]


class RunManifest(_Model):
    """Immutable provenance record, ``manifest.json`` of every stored run (``bia.run/1``)."""

    schema_: Literal["bia.run/1"] = Field(default=RUN_SCHEMA, alias="schema")
    run_id: str = Field(pattern=r"^run_\d{8}T\d{6}Z_[0-9a-f]{8}$")
    status: RunStatus
    created_at: datetime
    finished_at: datetime
    client: str | None = None
    parent_run: str | None = None
    edit_source: EditSource | None = None
    input: InputRecord
    params: SegmentationParams
    engine: EngineRecord | None = None
    environment: EnvironmentRecord
    timings: list[StageTiming] = Field(default_factory=list)
    object_count: int | None = Field(default=None, ge=0)
    artifacts: list[ArtifactInfo] = Field(default_factory=list)
    error: ErrorPayload | None = None
    edit: LabelEdit | None = Field(default=None, description="Imported labels of a manual-edit run")
    edits: EditSummary | None = Field(
        default=None, description="Editor operations of a manual-edit run (merge, split, paint, erase counts)"
    )

    @model_validator(mode="after")
    def _edit_lineage(self) -> RunManifest:
        if self.edit is not None and (self.edit_source != "manual-edit" or self.parent_run is None):
            raise ValueError("edit requires edit_source 'manual-edit' and parent_run")
        if self.edits is not None and self.edit is None:
            raise ValueError("edits requires edit (a manual-edit run)")
        return self

    def artifact(self, name: str) -> ArtifactInfo | None:
        return next((a for a in self.artifacts if a.name == name), None)


class RunSummary(_Model):
    run_id: str
    status: RunStatus
    created_at: datetime
    finished_at: datetime
    ref: str
    image_name: str
    plane: PlaneSelection
    z_resolved: int | Literal["max"]
    engine: RunEngineName
    model_id: str | None = None
    model_version: str | None = Field(default=None, description="Model registry version (cellpose runs)")
    object_count: int | None = None
    parent_run: str | None = None
    edit_source: EditSource | None = None
    client: str | None = None
    duration_s: float = Field(ge=0)
    error_code: str | None = None

    @classmethod
    def from_manifest(cls, m: RunManifest) -> RunSummary:
        return cls(
            run_id=m.run_id,
            status=m.status,
            created_at=m.created_at,
            finished_at=m.finished_at,
            ref=m.input.ref,
            image_name=m.input.name,
            plane=m.input.plane,
            z_resolved=m.input.z_resolved,
            engine=m.engine.name if m.engine else m.params.engine,
            model_id=m.engine.model_id if m.engine else None,
            model_version=m.engine.model_version if m.engine else None,
            object_count=m.object_count,
            parent_run=m.parent_run,
            edit_source=m.edit_source,
            client=m.client,
            duration_s=max(0.0, (m.finished_at - m.created_at).total_seconds()),
            error_code=m.error.code.value if m.error else None,
        )


class RunPage(_Model):
    items: list[RunSummary]
    next_cursor: str | None = None
    total: int


class RunHistoryItem(_Model):
    """One row of the Runs & Provenance history: a stored run or a cancelled job (which stores no run)."""

    run_id: str
    status: Literal["succeeded", "failed", "cancelled"]
    created_at: datetime
    ref: str
    image_name: str
    engine: RunEngineName
    model_id: str | None = None
    params: SegmentationParams | None = Field(default=None, description="Absent for cancelled jobs")
    device: Literal["cpu", "cuda"] | None = None
    object_count: int | None = None
    duration_s: float = Field(ge=0)
    parent_run: str | None = None
    edit_source: EditSource | None = None
    client: str | None = None
    error_code: str | None = None


class ReproduceReport(_Model):
    original_run: str
    new_run: str
    original_labels_sha256: str
    new_labels_sha256: str
    identical: bool


class LineageEdge(_Model):
    parent: str
    child: str
    edit_source: EditSource | None = None
    change: str = Field(description="Short description of what the child changed, e.g. 'diameter_px 17→25'")


class Lineage(_Model):
    """Every run connected to ``run_id`` through ``parent_run`` links (its whole family tree)."""

    run_id: str
    roots: list[str] = Field(description="Runs of the family without a stored parent")
    nodes: list[RunSummary]
    edges: list[LineageEdge]


# --------------------------------------------------------------------------- comparison and evaluation


class ManifestChange(_Model):
    key: str = Field(description="Dotted manifest path, e.g. params.diameter_px")
    a: Any = None
    b: Any = None


class AreaStats(_Model):
    count: int = Field(ge=0)
    mean: float | None = None
    median: float | None = None


class AreaComparison(_Model):
    unit: Literal["µm²", "px"]
    a: AreaStats
    b: AreaStats
    wasserstein: float | None = Field(description="1-D Wasserstein distance between the two area distributions")
    bin_edges: list[float] | None = Field(
        default=None,
        description="Shared histogram bin edges (len(counts) + 1); absent when an MCP result drops the histogram "
        "to fit its budget",
    )
    counts_a: list[int] | None = None
    counts_b: list[int] | None = None


class MatchStats(_Model):
    """One-to-one object matching between two label images of the same plane.

    Unmatched objects are classified (Difference mode of the Compare runs view): an A object
    mostly covering two or more unmatched B objects (each with at least half its area inside it)
    is *split*; a B object mostly covering two or more unmatched A objects is *merged*; the
    remaining unmatched A objects are *removed* and B objects *added*.
    """

    iou_threshold: float
    matched: int = Field(ge=0)
    only_a: int = Field(ge=0, description="Objects of run A without a partner (removed or merged in B)")
    only_b: int = Field(ge=0, description="Objects of run B without a partner (added or split in B)")
    mean_iou: float | None = None
    f1: float | None = Field(default=None, description="F1 of B against A as reference")
    split: int = Field(default=0, ge=0, description="A objects split into two or more B objects")
    merged: int = Field(default=0, ge=0, description="B objects that merge two or more A objects")
    added: int = Field(default=0, ge=0, description="Unmatched B objects that are no part of a split")
    removed: int = Field(default=0, ge=0, description="Unmatched A objects that are no part of a merge")


class SplitGroup(_Model):
    a: int = Field(ge=1, description="Label in run A")
    b: list[int] = Field(min_length=2, description="Labels of run B it was split into")


class MergeGroup(_Model):
    b: int = Field(ge=1, description="Label in run B")
    a: list[int] = Field(min_length=2, description="Labels of run A it merges")


class CompareObjects(_Model):
    """Per-object Difference categories of two runs of one plane; counts equal ``CompareReport.matching``."""

    run_a: str
    run_b: str
    iou_threshold: float
    matched: list[tuple[int, int]] = Field(description="(label in A, label in B) pairs with IoU ≥ the threshold")
    split: list[SplitGroup]
    merged: list[MergeGroup]
    added: list[int] = Field(description="Labels of run B")
    removed: list[int] = Field(description="Labels of run A")


class CompareReport(_Model):
    """``compare_runs`` result (``bia.compare/1``); compact JSON ≤ 8 KiB."""

    schema_: Literal["bia.compare/1"] = Field(default=COMPARE_SCHEMA, alias="schema")
    run_a: str
    run_b: str
    relation: Literal["a-parent-of-b", "b-parent-of-a", "same-family", "unrelated"]
    same_input: bool = Field(description="Both runs analysed the same plane (equal input SHA-256)")
    object_count_a: int | None = None
    object_count_b: int | None = None
    object_count_delta: int | None = Field(default=None, description="object_count_b - object_count_a")
    labels_identical: bool | None = None
    area: AreaComparison | None = None
    matching: MatchStats | None = Field(default=None, description="Present when both runs analysed the same plane")
    manifest_diff: list[ManifestChange] = Field(description="Changed manifest keys (identity and timing excluded)")
    unchanged_keys: int = Field(ge=0)
    diff_truncated: bool = False


class GroundTruthInfo(_Model):
    """An annotated set for evaluation and whether its pinned files are present under the data root."""

    id: str
    name: str
    description: str
    licence: str
    citation: str
    source: str
    images: int = Field(ge=0)
    present: int = Field(ge=0, description="Images whose image and mask files are present")
    ready: bool
    directory: str
    refs: list[str] = Field(description="Image references to segment")
    fetch_command: str


class ThresholdMetrics(_Model):
    iou: float
    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    ap: float | None = Field(default=None, description="TP / (TP + FP + FN)")


class EngineEvaluation(_Model):
    engine: EngineName
    model_id: str | None = None
    params: SegmentationParams | None = Field(
        default=None, description="Segmentation parameters shared by the engine's runs (the device may differ)"
    )
    images: int = Field(ge=0)
    runs: list[str]
    gt_objects: int = Field(ge=0)
    pred_objects: int = Field(ge=0)
    thresholds: list[ThresholdMetrics]
    f1_at_50: float | None = None
    ap_at_50: float | None = None
    ap_at_75: float | None = None
    precision_at_50: float | None = None
    recall_at_50: float | None = None
    mean_matched_iou: float | None = Field(default=None, description="Mean IoU of the pairs matched at IoU 0.5")


class ImageEvaluation(_Model):
    image: str
    ref: str
    engine: EngineName
    run_id: str
    gt_objects: int = Field(ge=0)
    pred_objects: int = Field(ge=0)
    tp: int = Field(ge=0, description="At IoU 0.5")
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    f1_at_50: float | None = None
    ap_at_50: float | None = None
    mean_matched_iou: float | None = None
    overlay: str = Field(description="Error overlay artifact: TP green, FP magenta, FN amber")


class EvalMissing(_Model):
    image: str
    engine: EngineName
    reason: str


class FrozenGate(_Model):
    """The quality gate frozen before the first run on the set."""

    rule: str
    floor_engine: EngineName
    candidate_engine: EngineName
    floor_f1: float | None = None
    candidate_f1: float | None = None
    passed: bool | None = Field(default=None, description="None when an engine has no complete result")


class TrackingRecord(_Model):
    logged: bool
    uri: str | None = None
    experiment: str = MLFLOW_EXPERIMENT
    mlflow_run_id: str | None = None
    error: str | None = None


class EvalReport(_Model):
    """Evaluation of runs against a ground-truth set (``bia.eval/1``)."""

    schema_: Literal["bia.eval/1"] = Field(default=EVAL_SCHEMA, alias="schema")
    eval_id: str = Field(pattern=r"^eval_\d{8}T\d{6}Z_[0-9a-f]{8}$")
    created_at: datetime
    client: str | None = None
    ground_truth: str = Field(description="Ground-truth set ID, e.g. f3")
    ground_truth_name: str
    licence: str
    matching: str = Field(description="Matching and counting rules")
    thresholds: list[float]
    engines: list[EngineEvaluation]
    images: list[ImageEvaluation]
    missing: list[EvalMissing] = Field(default_factory=list)
    gate: FrozenGate
    artifacts: list[ArtifactInfo] = Field(default_factory=list)
    tracking: TrackingRecord | None = None


class EvalSummary(_Model):
    eval_id: str
    created_at: datetime
    ground_truth: str
    engines: dict[str, float | None] = Field(description="Engine → F1 at IoU 0.5")
    images: int = Field(ge=0)
    gate_passed: bool | None = None


class EvaluateRequest(_Model):
    ground_truth: str = "f3"
    runs: list[str] | None = Field(
        default=None,
        description="Runs to evaluate, one parameter set per engine; default: per image and engine the newest "
        "level-0 run without a parent made with the engine's default parameters",
    )
    engines: list[EngineName] | None = Field(default=None, description="Restrict the automatic selection")


# --------------------------------------------------------------------------- experiment tracking


class TrackingRun(_Model):
    mlflow_run_id: str
    name: str | None = None
    kind: Literal["run", "evaluation"]
    run_id: str | None = Field(default=None, description="bia run ID (kind run)")
    engine: str | None = None
    start_time: datetime | None = None
    params: dict[str, str] = Field(default_factory=dict)
    metrics: dict[str, float] = Field(default_factory=dict)


class TrackingStatus(_Model):
    enabled: bool = Field(description="BIA_MLFLOW_URI is set")
    available: bool = Field(description="MLflow is installed and the store answers")
    uri: str | None = None
    experiment: str = MLFLOW_EXPERIMENT
    experiment_id: str | None = None
    ui_url: str | None = None
    reason: str | None = None
    runs: list[TrackingRun] = Field(default_factory=list)


# --------------------------------------------------------------------------- measurements and QC


class ColumnSummary(_Model):
    column: str
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    median: float | None = None


class ObjectClasses(_Model):
    """Class column of a measurements page: ``values[i]`` is the class index of ``rows[i]`` (null = unclassified)."""

    classifier_id: str
    name: str
    class_names: list[str]
    values: list[int | None]


class MeasurementsPage(_Model):
    run_id: str
    schema_: Literal["bia.measurements/1"] = Field(default=MEASUREMENTS_SCHEMA, alias="schema")
    total: int = Field(ge=0, description="Objects in the run")
    matched: int = Field(ge=0, description="Objects matching the filter")
    filter: str | None = None
    sort: str | None = None
    descending: bool = False
    units_available: bool
    summary: list[ColumnSummary] = Field(description="Statistics of key columns over matched rows")
    columns: list[str]
    rows: list[list[float | int | None]]
    next_cursor: str | None = None
    classes: ObjectClasses | None = Field(
        default=None, description="Class column of the page's rows when an object classifier was applied to the run"
    )


FilterOp = Literal[">", ">=", "<", "<=", "==", "!="]
SAVED_FILTER_NAME_MAX = 60
SAVED_FILTERS_PER_RUN = 50


class FilterClause(_Model):
    column: str
    op: FilterOp
    value: float


class FilterCheck(_Model):
    """Result of validating filter text against one run (``bia.filter/1``); never an HTTP error."""

    grammar: Literal["bia.filter/1"] = FILTER_GRAMMAR
    run_id: str
    ok: bool
    filter: str | None = Field(default=None, description="Canonical filter text; null for an empty filter")
    clauses: list[FilterClause] = Field(default_factory=list)
    total: int = Field(ge=0, description="Objects in the run")
    matched: int | None = Field(default=None, ge=0, description="Objects matching a valid filter")
    error: ErrorPayload | None = None
    span: tuple[int, int] | None = Field(
        default=None, description="[start, end) character offsets of the offending clause in the submitted text"
    )


class HistogramBins(_Model):
    column: str
    edges: list[float] = Field(description="Bin edges (bins + 1) over the finite values of all objects")
    all: list[int] = Field(description="Objects per bin, all objects")
    matched: list[int] = Field(description="Objects per bin, objects matching the filter")


class ScatterSample(_Model):
    x: str
    y: str
    points: list[tuple[float, float, int]] = Field(description="(x, y, label) of matching objects")
    available: int = Field(ge=0, description="Matching objects with finite x and y")
    sampled: bool = Field(description="points is a deterministic random subset of the available objects")


class MeasurementSummary(_Model):
    """Server-side chart data of a filtered measurement table (the Studio never loads every row)."""

    run_id: str
    schema_: Literal["bia.measurements/1"] = Field(default=MEASUREMENTS_SCHEMA, alias="schema")
    total: int = Field(ge=0)
    matched: int = Field(ge=0)
    filter: str | None = None
    units_available: bool
    stats: list[ColumnSummary] = Field(description="Statistics over matched rows")
    histogram: HistogramBins
    scatter: ScatterSample


class SavedFilter(_Model):
    name: str = Field(min_length=1, max_length=SAVED_FILTER_NAME_MAX)
    filter: str = Field(description="Canonical bia.filter/1 text")
    created_at: datetime
    updated_at: datetime


class SavedFilters(_Model):
    """Named filters of one run, stored outside the immutable run directory (``bia.saved-filters/1``)."""

    schema_: Literal["bia.saved-filters/1"] = Field(default=SAVED_FILTERS_SCHEMA, alias="schema")
    run_id: str
    items: list[SavedFilter] = Field(default_factory=list, max_length=SAVED_FILTERS_PER_RUN)


class SaveFilterRequest(_Model):
    filter: str = Field(
        min_length=1, max_length=4096, description="bia.filter/1 text (the grammar itself allows 1024 characters)"
    )


class Point(_Model):
    x: float
    y: float


class QcFinding(_Model):
    flag: QcFlag
    labels: list[int]
    message: str
    suggestion: str
    action: QcAction = Field(description="Suggested correction: merge the labels, split, delete or ignore")
    metric: str = Field(max_length=80, description="The measurement that triggered the rule, e.g. '3 labels'")
    severity: Literal["info", "warning"]
    bbox: tuple[float, float, float, float] = Field(
        description="(min_x, min_y, max_x, max_y) in full-resolution pixels"
    )


class DiameterRequest(_Model):
    """Estimate the object diameter of one plane before segmenting it (Estimate diameter)."""

    ref: str = Field(min_length=1)
    plane: PlaneSelection = Field(default_factory=PlaneSelection)
    norm_low: float = Field(default=1.0, ge=0, lt=50)
    norm_high: float = Field(default=99.8, gt=50, le=100)


class DiameterEstimate(_Model):
    ref: str
    plane: PlaneSelection
    z_resolved: int | Literal["max"]
    shape: tuple[int, int] = Field(description="(height, width) of the analysis plane")
    diameter_px: float = Field(gt=0, description="Estimated object diameter in analysis pixels")
    diameter_um: float | None = Field(default=None, description="The same in µm when the plane has a pixel size")
    suggested_px: float = Field(description="diameter_px rounded to 0.1 px and clamped to the allowed range")
    method: Literal["cellpose-size-model", "otsu-components"] = Field(
        description="cellpose-size-model: Cellpose's nuclei size model (as a run with diameter null uses); "
        "otsu-components: median equivalent diameter of Otsu foreground components (Cellpose unavailable)"
    )
    region: tuple[int, int, int, int] = Field(description="(y0, x0, y1, x1) analysis-pixel window evaluated")
    objects: int | None = Field(default=None, description="Components measured (otsu-components only)")
    seconds: float = Field(ge=0)


class ParamRange(_Model):
    min: float | None = None
    max: float | None = None
    exclusive_min: bool = False
    exclusive_max: bool = False


class SegmentParamsInfo(_Model):
    """Defaults and allowed ranges of ``SegmentationParams``, read by the Studio form (control C6)."""

    defaults: SegmentationParams
    ranges: dict[str, ParamRange]
    tile_size_px: int = Field(description="Cellpose network tile side (bsize)")
    max_edit_side_px: int = Field(description="Largest analysis plane side the Studio label editor accepts")


class ObjectDetail(_Model):
    run_id: str
    label: int = Field(ge=1)
    values: dict[str, float | int | None]
    contour: list[Point] = Field(description="Outer contour in full-resolution pixel coordinates")
    flags: list[QcFlag] = Field(default_factory=list)


# --------------------------------------------------------------------------- MCP traffic


McpTransport = Literal["http", "stdio", "in-process"]
"""How an MCP session reaches the server; ``in-process`` is the Studio's built-in assistant (task_0009)."""


class McpCallRecord(_Model):
    call_id: str
    ts: datetime
    client: str | None = Field(default=None, description="clientInfo name and version from initialize")
    transport: McpTransport
    session_id: str | None = Field(default=None, description="MCP session that sent the request")
    method: str = Field(description="JSON-RPC method, e.g. tools/call")
    tool: str | None = None
    request_bytes: int = Field(ge=0)
    response_bytes: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
    ok: bool
    error_code: str | None = None
    error_message: str | None = Field(default=None, description="ErrorPayload message of a failed call")
    recovery: str | None = Field(default=None, description="ErrorPayload recovery of a failed call")
    run_id: str | None = None
    job_id: str | None = None


class McpExchange(_Model):
    """The complete JSON-RPC request and response of one recorded call, as compact JSON text.

    Kept in memory for the most recent calls only (Tool call inspector); a text
    longer than the kept limit is cut and flagged, its byte size stays in the record.
    """

    request: str
    response: str
    request_truncated: bool = False
    response_truncated: bool = False


class McpCallDetail(_Model):
    call: McpCallRecord
    exchange: McpExchange | None = Field(default=None, description="null when the bodies are no longer kept")


class McpClientInfo(_Model):
    session_id: str
    client: str | None
    transport: McpTransport
    connected_at: datetime
    last_seen: datetime
    calls: int = Field(ge=0)


# --------------------------------------------------------------------------- status and overview


class QueueStatus(_Model):
    running: int = Field(ge=0)
    queued: int = Field(ge=0)
    capacity: int = Field(ge=1, description="Maximum queued jobs")


class NapariStatus(_Model):
    """Whether "Open in napari" can launch a viewer on the server's desktop."""

    available: bool
    version: str | None = Field(default=None, description="Installed napari version")
    reason: str | None = Field(default=None, description="Why the launcher is unavailable")


class NapariLaunch(_Model):
    run_id: str
    pid: int = Field(ge=1, description="Process ID of the napari viewer started on the server machine")
    command: list[str]


class StatusInfo(_Model):
    version: str
    ready: bool
    device: Literal["cpu", "cuda"]
    gpu_name: str | None = None
    engines: list[EngineDescriptor]
    queue: QueueStatus
    mcp_clients: int = Field(ge=0)
    run_count: int = Field(ge=0)
    store_bytes: int = Field(ge=0)
    data_root: str
    runs_dir: str
    offline: bool = Field(description="True when remote sources are disabled")
    mcp_stdio_command: list[str] = Field(
        description="argv that starts this installation's stdio MCP companion, bridged to this server"
    )
    napari: NapariStatus = Field(
        default_factory=lambda: NapariStatus(available=False, reason="Not reported"),
        description="napari launcher availability on the server machine",
    )


class Overview(_Model):
    """First MCP call: scope, capabilities and the next valid call (budget: 4 KiB)."""

    product: str
    version: str
    engines: list[EngineDescriptor]
    sources: list[str] = Field(description="Accepted reference forms with examples")
    allowed_hosts: list[str]
    data_root: str
    recent_runs: list[RunSummary] = Field(description="Most recent runs, newest first (≤ 20)")
    queue: QueueStatus
    next: str = Field(description="Suggested next call with an example argument")


# --------------------------------------------------------------------------- batches (task_0007)

BatchState = Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]
BatchItemState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
BatchStopReason = Literal["cancel_requested", "server_restart", "internal_error"]


class BatchRequest(_Model):
    """Segment many images with one plane selection and one parameter set.

    The images are ``refs``, or the result of ``find_images`` with ``query``
    (e.g. ``idr-dataset:7754``) and/or ``folder``; the selection is expanded once
    when the batch is created and stored with it. The ``idempotency_key`` is
    bound to the other fields: the same key with the same request resumes the
    batch (only items that are not succeeded run again); with a different
    request it is ``INVALID_ARGUMENT``.
    """

    refs: list[str] | None = Field(default=None, min_length=1, max_length=BATCH_MAX_ITEMS)
    query: str | None = Field(default=None, min_length=1, max_length=512)
    folder: str | None = Field(default=None, min_length=1, max_length=1024)
    plane: PlaneSelection = Field(default_factory=PlaneSelection)
    best_focus: bool = Field(default=False, description="Choose the sharpest Z independently for each image")
    params: SegmentationParams = Field(default_factory=SegmentationParams)
    idempotency_key: str | None = Field(
        default=None, min_length=1, max_length=128, description="Generated when absent; returned in BatchInfo"
    )

    @model_validator(mode="after")
    def _selection(self) -> BatchRequest:
        if self.refs is None and self.query is None and self.folder is None:
            raise ValueError("give refs, or query and/or folder")
        if self.refs is not None and (self.query is not None or self.folder is not None):
            raise ValueError("refs cannot be combined with query or folder")
        if self.best_focus and self.plane.z is not None:
            raise ValueError("best_focus requires an unspecified plane.z")
        return self


class AreaBox(_Model):
    """Five-number summary of object areas of one batch item (box plot)."""

    unit: Literal["µm²", "px"]
    min: float
    q1: float
    median: float
    q3: float
    max: float


class BatchItem(_Model):
    index: int = Field(ge=0, description="Position in the batch, 0-based")
    ref: str
    name: str
    state: BatchItemState = "queued"
    attempts: int = Field(default=0, ge=0, description="Times the item was started (resumes add attempts)")
    job_id: str | None = None
    run_id: str | None = Field(default=None, description="Run of the last attempt (succeeded or failed run)")
    focus_z: int | Literal["max"] | None = Field(default=None, description="Z selected when best focus was requested")
    object_count: int | None = Field(default=None, ge=0)
    area: AreaBox | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_s: float | None = Field(default=None, ge=0, description="Job runtime of the last attempt")
    error: ErrorPayload | None = None


class BatchCounts(_Model):
    total: int = Field(ge=0)
    queued: int = Field(ge=0)
    running: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    cancelled: int = Field(ge=0, description="Not processed because the batch was cancelled or interrupted")


class BatchSummary(_Model):
    """A batch without its items (lists and events)."""

    schema_: Literal["bia.batch/1"] = Field(default=BATCH_SCHEMA, alias="schema")
    batch_id: str = Field(pattern=r"^batch_\d{8}T\d{6}Z_[0-9a-f]{8}$")
    state: BatchState
    idempotency_key: str
    client: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    resumes: int = Field(default=0, ge=0, description="Times the batch was resumed with its idempotency key")
    cancel_requested: bool = False
    message: str | None = Field(default=None, description="Why the batch stopped early, e.g. server restart")
    stop_reason: BatchStopReason | None = Field(
        default=None, description="Machine-readable reason of a cancelled batch (localized by clients)"
    )
    current: int | None = Field(default=None, description="Index of the running item")
    counts: BatchCounts
    request: BatchRequest


class BatchInfo(BatchSummary):
    """``bia.batch/1``: the batch summary document with its items (one page of them for MCP)."""

    items: list[BatchItem]
    next_cursor: str | None = Field(default=None, description="Continue the item list (MCP pages)")


# --------------------------------------------------------------------------- deploy and telemetry (task_0008)


TELEMETRY_WINDOWS_S: tuple[int, ...] = (300, 900, 3600)
PRUNE_MAX_LISTED = 500


class GpuInfo(_Model):
    name: str
    driver_version: str | None = None
    memory_total_bytes: int = Field(ge=0)
    source: Literal["nvidia-smi"] = Field(description="How the GPU is read")


class TelemetrySeries(_Model):
    """Samples of one telemetry window as parallel columns (oldest first); null = not measurable."""

    t: list[datetime] = Field(description="Sample times (UTC)")
    cpu_percent: list[float | None] = Field(description="Whole-machine CPU utilisation, 0-100")
    memory_used_bytes: list[int | None]
    disk_read_bps: list[float | None] = Field(description="Bytes per second read from local disks")
    disk_write_bps: list[float | None]
    net_recv_bps: list[float | None] = Field(description="Bytes per second received over the network (downloads)")
    gpu_percent: list[float | None] = Field(description="GPU utilisation, 0-100; null without an NVIDIA GPU")
    gpu_memory_used_bytes: list[int | None]
    queue_running: list[int]
    queue_queued: list[int]
    store_bytes: list[int] = Field(description="Bytes of committed runs in the run store")


class QueueStats(_Model):
    """Queue gauge: live counts plus wait and run times of the recent jobs of this server."""

    running: int = Field(ge=0)
    queued: int = Field(ge=0)
    capacity: int = Field(ge=1, description="Maximum queued jobs")
    concurrency: int = Field(default=1, ge=1, description="Jobs that run at the same time (one compute owner)")
    recent_jobs: int = Field(ge=0, description="Finished jobs the averages are computed from")
    avg_wait_s: float | None = Field(default=None, description="Mean time from submit to start")
    avg_run_s: float | None = Field(default=None, description="Mean time from start to finish")
    est_clear_s: float | None = Field(default=None, description="Estimated time until the queue is empty")


class Telemetry(_Model):
    interval_s: float = Field(gt=0, description="Sampling interval")
    window_s: int = Field(gt=0, description="Time span of the returned series")
    history_s: int = Field(gt=0, description="Longest window kept in memory")
    cpu_count: int = Field(ge=1)
    memory_total_bytes: int = Field(ge=0)
    gpu: GpuInfo | None = None
    gpu_reason: str | None = Field(default=None, description="Why GPU values are null")
    series: TelemetrySeries
    queue: QueueStats


class StoreUsage(_Model):
    """Run store size by kind and the free space of its disk."""

    runs_dir: str
    run_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0, description="Everything under the run store directory")
    runs_bytes: int = Field(ge=0, description="Committed run artifacts and manifests, run logs excluded")
    logs_bytes: int = Field(ge=0, description="Run logs (run.log.jsonl)")
    other_bytes: int = Field(ge=0, description="Evaluations, job and batch records, runs being written")
    disk_total_bytes: int = Field(ge=0)
    disk_free_bytes: int = Field(ge=0)
    oldest_run_at: datetime | None = None


class PruneRequest(_Model):
    older_than_days: float = Field(ge=0, le=36500, description="Prune runs created more than this many days ago")
    dry_run: bool = Field(default=True, description="List what would be deleted without deleting")
    force: bool = Field(
        default=False, description="Also delete runs that kept runs name as parent_run (their lineage link breaks)"
    )
    run_ids: list[str] | None = Field(
        default=None,
        max_length=PRUNE_MAX_LISTED,
        description=(
            "Delete only these runs (the would_delete of the dry run that was confirmed); every other run "
            "counts as kept, and listed runs that no longer qualify are kept. Null: every qualifying run"
        ),
    )


class PruneCandidate(_Model):
    run_id: str
    created_at: datetime
    status: RunStatus
    bytes: int = Field(ge=0, description="Bytes of the run directory")
    children: list[str] = Field(default_factory=list, description="Kept runs whose parent_run is this run")


class PruneReport(_Model):
    dry_run: bool
    force: bool
    older_than_days: float
    cutoff: datetime = Field(description="Runs created before this time are candidates")
    runs_dir: str
    candidates: int = Field(ge=0, description="Runs older than the cutoff")
    deleted: list[str] = Field(description="Runs deleted (empty for a dry run)")
    would_delete: list[PruneCandidate] = Field(
        description=f"Runs that are (or would be) deleted, oldest first; at most {PRUNE_MAX_LISTED} listed"
    )
    would_delete_count: int = Field(ge=0, description="All runs that are (or would be) deleted")
    kept_parents: list[PruneCandidate] = Field(
        description="Old runs kept because newer runs name them as parent_run (delete them with force)"
    )
    kept_active: list[PruneCandidate] = Field(
        default_factory=list,
        description="Old runs kept because a queued or running job (of any process) names them as parent_run",
    )
    bytes_freed: int = Field(ge=0, description="Bytes deleted, or that the same request without dry_run would delete")
    errors: list[str] = Field(default_factory=list, description="Runs that could not be deleted, with the reason")


LogLevelName = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class LogRecord(_Model):
    """One structured log line of this server process (the JSON object written to stderr)."""

    seq: int = Field(ge=1)
    ts: datetime
    level: LogLevelName
    logger: str
    message: str
    fields: dict[str, Any] = Field(default_factory=dict, description="Structured extra fields of the record")


class LogPage(_Model):
    items: list[LogRecord] = Field(description="Newest last")
    capacity: int = Field(ge=1, description="Records kept in memory")
    dropped: int = Field(ge=0, description="Records that left the buffer since the server started")


ComputeTargetKind = Literal["local", "docker", "kubernetes", "slurm"]


class ComputeTarget(_Model):
    kind: ComputeTargetKind
    active: bool = Field(description="This server process runs on this target")
    facts: dict[str, str] = Field(default_factory=dict, description="What the process detected about the target")
    artifacts: list[str] = Field(description="Images, manifests and scripts that run the product there")
    command: str = Field(description="How to run a segmentation on this target")


class DeployInfo(_Model):
    environment: ComputeTargetKind = Field(description="Where this server process runs")
    image_variant: Literal["cpu", "cuda"] | None = Field(default=None, description="Product image variant, if any")
    torch: str | None = Field(default=None, description="Installed PyTorch build, e.g. 2.15.0+cpu")
    targets: list[ComputeTarget]


CiState = Literal["not_configured", "offline", "ok", "error"]


class CiJob(_Model):
    name: str
    status: str = Field(description="GitHub status: queued, in_progress, completed, ...")
    conclusion: str | None = Field(default=None, description="success, failure, cancelled, skipped, ...")
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_s: float | None = None
    html_url: str | None = None


class CiArtifact(_Model):
    name: str
    size_bytes: int = Field(ge=0)
    expired: bool


class CiRun(_Model):
    id: int
    number: int
    workflow: str
    branch: str | None = None
    sha: str
    event: str
    status: str
    conclusion: str | None = None
    html_url: str
    created_at: datetime
    updated_at: datetime
    jobs: list[CiJob]
    artifacts: list[CiArtifact]


class CiStatus(_Model):
    state: CiState
    repository: str | None = Field(default=None, description="owner/name from BIA_GITHUB_REPO")
    workflow: str = Field(description="Workflow file read from GitHub Actions")
    message: str | None = Field(default=None, description="Why there is no run, or the error")
    run: CiRun | None = None
    fetched_at: datetime | None = None


# --------------------------------------------------------------------------- training and model registry (task_0015)

ModelStatus = Literal["candidate", "stopped", "production", "archived", "rejected"]
ModelAction = Literal["promote", "reject", "rollback"]
TrainingState = Literal["starting", "running", "paused", "evaluating", "succeeded", "stopped", "failed"]
SplitName = Literal["train", "val"]
BASE_VERSION = "base"
TRAINING_MIN_IMAGES = 3
AUTO_TRAIN_AFTER = 10  # default N of the auto-train toggle "after N new corrections" (control C21)


class TrainingImage(_Model):
    """One corrected image of the TrainingSet: its newest ``manual-edit`` run and its split."""

    key: str = Field(description="Image key: reference and plane, e.g. file:f4/images/a.png#t0c0z0l0")
    ref: str
    image_name: str
    plane: PlaneSelection
    correction_run: str = Field(description="Newest succeeded manual-edit run of the image (its labels train)")
    source_run: str = Field(description="Parent of the correction run (the segmentation that was corrected)")
    labels_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    objects: int = Field(ge=0)
    edits: int = Field(ge=0, description="Objects added, removed or changed by the correction")
    diameter_px: float | None = Field(default=None, description="Diameter the source run used (evaluation scale)")
    split: SplitName


class TrainingSet(_Model):
    """Corrections saved in the Segmentation tab, split by image with a fixed seed."""

    project: str | None = Field(default=None, description="Data-root folder the images belong to; null = all")
    seed: int
    val_fraction: float
    images: list[TrainingImage]
    train_count: int = Field(ge=0)
    val_count: int = Field(ge=0)
    objects: int = Field(ge=0)
    hash: str = Field(description="SHA-256 of the image keys, label hashes and splits")
    min_images: int = TRAINING_MIN_IMAGES
    ready: bool = Field(description="At least min_images corrected images (Teach the model enabled)")
    reason: str | None = None


class TrainingHyperparameters(_Model):
    epochs: int = Field(default=100, ge=1, le=2000)
    learning_rate: float = Field(default=0.005, gt=0, le=1)
    weight_decay: float = Field(default=1e-5, ge=0, le=1)
    batch_size: int = Field(default=8, ge=1, le=64)
    min_train_masks: int = Field(default=1, ge=0, le=1000)


class TrainingRequest(_Model):
    project: str | None = Field(default=None, max_length=200, description="Data-root folder; null = all corrections")
    hyperparameters: TrainingHyperparameters = Field(default_factory=TrainingHyperparameters)
    device: Device = "auto"


class TrainingPlan(_Model):
    """What ``start_training`` would do (``bia train --dry-run``)."""

    training_set: TrainingSet
    base_version: str
    base_model: str
    cellpose_version: str = Field(description="Pinned Cellpose version the worker must run")
    hyperparameters: TrainingHyperparameters
    device: Device
    worker_python: str = Field(description="Interpreter of the training worker process (BIA_TRAINING_PYTHON)")
    steps: list[str]


class TrainingEpoch(_Model):
    epoch: int = Field(ge=1)
    train_loss: float
    val_loss: float | None = None
    learning_rate: float
    seconds: float = Field(ge=0, description="Wall time of this epoch")


class TrainingJob(_Model):
    """State of one training job (worker process); live through ``training.updated`` events."""

    training_id: str = Field(pattern=r"^train_[0-9a-f]{12}$")
    state: TrainingState
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    client: str | None = None
    project: str | None = None
    base_version: str
    version: str | None = Field(default=None, description="Registry version created for the result")
    hyperparameters: TrainingHyperparameters
    training_set_hash: str
    train_images: int = Field(ge=0)
    val_images: int = Field(ge=0)
    epoch: int = Field(default=0, ge=0)
    history: list[TrainingEpoch] = Field(default_factory=list)
    eta_s: float | None = None
    device: Literal["cpu", "cuda"] | None = None
    gpu_name: str | None = None
    gpu_utilization: float | None = Field(default=None, description="Percent, sampled per epoch")
    gpu_memory_mb: float | None = None
    worker_python: str
    pause_requested: bool = False
    stop_requested: bool = False
    log: list[str] = Field(default_factory=list, description="Newest training log lines (at most 200)")
    error: ErrorPayload | None = None


class ModelMetrics(_Model):
    """Scores of one model on the validation images (corrected labels as reference)."""

    f1_at_50: float | None
    ap_at_50: float | None
    f1_curve: list[float | None] = Field(description="F1 at each IoU threshold of IOU_THRESHOLDS")
    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    false_splits: int = Field(ge=0, description="Reference objects split into two or more predicted objects")
    false_merges: int = Field(ge=0, description="Predicted objects that merge two or more reference objects")


class ImageDelta(_Model):
    key: str
    image_name: str
    ref: str
    correction_run: str
    f1_production: float | None
    f1_candidate: float | None
    delta: float | None = Field(description="f1_candidate - f1_production at IoU 0.5")


class PromotionGate(_Model):
    """Frozen before the first full training run (docs/evidence/training_task_0015.md)."""

    rule: str
    min_improvement: float
    max_image_drop: float
    passed: bool
    improvement: float | None
    images_better: int = Field(ge=0)
    images_total: int = Field(ge=0)
    worst_image: str | None = Field(default=None, description="Key of the image with the largest drop")
    worst_delta: float | None = None
    reasons: list[str] = Field(default_factory=list)


class ModelWeights(_Model):
    file: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ModelExportInfo(_Model):
    """bioimage.io package of a version, validated by bioimageio.spec and self-tested by the engine."""

    file: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    format_version: str
    validation: str = Field(description="bioimageio.spec validation summary status")
    self_test: ModelSelfTest
    created_at: datetime


class ModelVersion(_Model):
    """Registry entry ``bia.model/1``; append-only except ``status`` (kept in ``registry.json``)."""

    schema_: Literal["bia.model/1"] = Field(default=MODEL_SCHEMA, alias="schema")
    version: str = Field(pattern=r"^(base|v[1-9][0-9]*)$")
    status: ModelStatus
    created_at: datetime
    engine: Literal["cellpose"] = "cellpose"
    base_version: str | None = None
    base_model: str
    cellpose_version: str
    torch_version: str | None = None
    device: Literal["cpu", "cuda"] | None = None
    training_id: str | None = None
    training_set: TrainingSet | None = None
    hyperparameters: TrainingHyperparameters | None = None
    epochs_done: int = Field(default=0, ge=0)
    train_losses: list[float] = Field(default_factory=list)
    val_losses: list[float | None] = Field(default_factory=list)
    diam_mean: float
    diam_labels: float | None = Field(default=None, description="Mean object diameter of the training labels (px)")
    weights: ModelWeights
    production_metrics: ModelMetrics | None = None
    candidate_metrics: ModelMetrics | None = None
    per_image: list[ImageDelta] = Field(default_factory=list)
    gate: PromotionGate | None = None
    seconds: float | None = Field(default=None, ge=0, description="Training wall time")
    export: ModelExportInfo | None = None


class RegistryEvent(_Model):
    revision: int = Field(ge=1)
    at: datetime
    action: Literal["register", "promote", "reject", "rollback", "auto_train"]
    version: str | None = None
    production_before: str
    production_after: str
    client: str | None = None


class RegistryState(_Model):
    """``registry.json`` (``bia.registry/1``): statuses and production pointer; every write needs its revision."""

    schema_: Literal["bia.registry/1"] = Field(default=REGISTRY_SCHEMA, alias="schema")
    revision: int = Field(ge=0)
    production: str
    statuses: dict[str, ModelStatus]
    auto_train_after: int | None = Field(default=None, ge=1, le=1000, description="Null = auto-train off")
    history: list[RegistryEvent] = Field(default_factory=list)


class ModelVersionSummary(_Model):
    version: str
    status: ModelStatus
    base_version: str | None
    base_model: str
    cellpose_version: str
    created_at: datetime
    training_set_hash: str | None
    images: int = Field(ge=0)
    f1_at_50: float | None = Field(description="Validation F1@0.5 of this version (candidate metrics)")
    gate_passed: bool | None
    runs: int = Field(ge=0, description="Stored runs that recorded this version")
    exported: bool


class ModelsPage(_Model):
    """``App.models`` (MCP tool ``models``): registry revision, production and version summaries."""

    revision: int
    production: str
    auto_train_after: int | None
    versions: list[ModelVersionSummary]
    training: TrainingJob | None = Field(default=None, description="Running or newest training job (log omitted)")


class ModelStatusRequest(_Model):
    action: ModelAction
    version: str | None = Field(default=None, description="Version to promote or reject; rollback ignores it")
    expected_revision: int = Field(ge=0)


class AutoTrainRequest(_Model):
    after: int | None = Field(default=None, ge=1, le=1000, description="Null switches auto-train off")
    expected_revision: int = Field(ge=0)


ActiveReason = Literal["low_cell_probability", "flow_error", "models_disagree", "unusual_size", "qc_flags"]


class ActiveSuggestion(_Model):
    rank: int = Field(ge=1)
    run_id: str
    ref: str
    image_name: str
    model_version: str | None
    uncertainty: float = Field(ge=0, le=1)
    reasons: list[ActiveReason]
    signals: dict[str, float] = Field(description="Raw signal per reason, each scaled to 0..1")


class ActiveLearningPage(_Model):
    items: list[ActiveSuggestion]
    considered: int = Field(ge=0, description="Uncorrected segmentation runs ranked")
    rule: str


# --------------------------------------------------------------------------- object classifier (task_0015)

CLASSIFIER_MIN_EXAMPLES = 5
CLASSIFIER_ACCURACY_THRESHOLD = 0.8  # frozen at activation (docs/evidence/training_task_0015.md)


class ClassifierExample(_Model):
    run_id: str
    label: int = Field(ge=1)
    class_name: str = Field(min_length=1, max_length=40)


class ClassifierTrainRequest(_Model):
    name: str = Field(min_length=1, max_length=60)
    classes: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(min_length=2, max_length=8)
    examples: list[ClassifierExample] = Field(min_length=1, max_length=5000)
    features: list[str] | None = Field(
        default=None,
        description="Measurement columns or classifier descriptors; default: size, shape, intensity, descriptors",
    )
    held_out_examples: list[ClassifierExample] | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
        description="Separate held-out set from other runs: train on every example, score on these; "
        "default: hold out a stratified share of the examples",
    )


class FeatureImportance(_Model):
    feature: str
    importance: float


class ClassifierVersion(_Model):
    """``bia.classifier/1``: a trained object classifier (model file in the skops format, never pickle)."""

    schema_: Literal["bia.classifier/1"] = Field(default=CLASSIFIER_SCHEMA, alias="schema")
    classifier_id: str = Field(pattern=r"^clf_[0-9a-f]{12}$")
    name: str
    created_at: datetime
    client: str | None = None
    classes: list[str]
    features: list[str]
    examples: list[ClassifierExample]
    examples_per_class: dict[str, int]
    held_out: int = Field(ge=0)
    held_out_examples: list[ClassifierExample] | None = Field(
        default=None,
        description="The separate held-out set the metrics were computed on; "
        "null when a stratified share of the examples was held out",
    )
    confusion: list[list[int]] = Field(description="Rows = true class, columns = predicted class (held-out)")
    accuracy: float = Field(ge=0, le=1)
    threshold: float = Field(ge=0, le=1, description="Accuracy threshold frozen at activation")
    passed: bool
    feature_importance: list[FeatureImportance]
    seed: int
    file: ModelWeights
    sklearn_version: str
    skops_version: str


class ClassifierApplyRequest(_Model):
    classifier_id: str
    run_ids: list[str] = Field(min_length=1, max_length=200)


class ClassFractions(_Model):
    run_id: str
    classifier_id: str
    class_names: list[str]
    counts: list[int]
    fractions: list[float]
    total: int = Field(ge=0)


class ClassifierApplyResult(_Model):
    classifier_id: str
    runs: list[ClassFractions]


# --------------------------------------------------------------------------- events


EventType = Literal[
    "job.created",
    "job.updated",
    "job.finished",
    "run.created",
    "run.deleted",
    "mcp.call",
    "mcp.client",
    "status.changed",
    "batch.created",
    "batch.updated",
    "batch.finished",
    "experiment.updated",
    "training.updated",
    "training.finished",
    "registry.changed",
]


class RunsDeleted(_Model):
    """``data`` of a ``run.deleted`` event: runs removed from the store (a prune here or in another process)."""

    run_ids: list[str]


class Event(_Model):
    """Envelope of the ``bia.events/1`` WebSocket stream; ``seq`` is strictly increasing."""

    schema_: Literal["bia.events/1"] = Field(default=EVENTS_SCHEMA, alias="schema")
    seq: int = Field(ge=1)
    ts: datetime
    type: EventType
    data: Annotated[
        dict[str, Any],
        Field(description="JobInfo, RunSummary, RunsDeleted, McpCallRecord, McpClientInfo, StatusInfo or BatchSummary"),
    ]

    @field_validator("data")
    @classmethod
    def _object(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(v, dict):
            raise ValueError("data must be an object")
        return v


# ------------------------------------------------------------------- MCP Console and assistant (task_0009)

TRANSCRIPT_SCHEMA = "bia.transcript/1"
AgentProviderName = Literal["ollama", "anthropic"]


class ColdStartStep(_Model):
    method: str = Field(description="initialize, tools/list or tools/call")
    tool: str | None = None
    request_bytes: int = Field(ge=0)
    response_bytes: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
    budget_bytes: int = Field(ge=1, description="Byte budget of this response")
    within_budget: bool


class ColdStartReceipt(_Model):
    """Sizes of a fresh MCP session measured by the server's own traffic recorder (Cold start receipt)."""

    measured_at: datetime
    client: str
    session_id: str
    transport: McpTransport
    protocol_version: str | None = None
    server: str = Field(description="serverInfo name/version")
    steps: list[ColdStartStep]
    tools: list[str]
    resource_templates: list[str]


class McpBudgets(_Model):
    initialize: int
    tools_list: int
    overview: int
    inspect_image: int
    result: int
    overlay_png: int


class McpLimits(_Model):
    """Security & limits: what an MCP or REST client may reach and how large answers may be."""

    allowed_hosts: list[str]
    data_root: str
    runs_dir: str
    max_download_bytes: int = Field(ge=0)
    max_plane_side: int = Field(ge=0)
    queue: QueueStatus
    bind: str = Field(description="host:port the server listens on")
    token_required: bool = Field(description="Every API and MCP request needs the bearer token")
    offline: bool
    budgets: McpBudgets


class TokenUsage(_Model):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)


class ToolDefinition(_Model):
    """One tool as an agent provider receives it: copied from the MCP ``tools/list`` result."""

    name: str
    description: str
    input_schema: dict[str, Any]


class AgentToolUse(_Model):
    id: str
    name: str
    arguments: dict[str, Any]


class AgentMessage(_Model):
    """Provider-neutral conversation message; providers translate it to their wire format."""

    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_uses: list[AgentToolUse] = Field(default_factory=list, description="assistant: tools it asked for")
    tool_use_id: str | None = Field(default=None, description="tool: the request this result answers")
    tool_name: str | None = None
    is_error: bool = False


class AgentReply(_Model):
    text: str = ""
    tool_uses: list[AgentToolUse] = Field(default_factory=list)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    stop_reason: str | None = None


class ToolCallOutcome(_Model):
    """Result of one tool call made through the product MCP server (ToolCaller port)."""

    text: str = Field(description="Text content of the tool result (compact JSON)")
    is_error: bool
    error: ErrorPayload | None = None
    call_id: str | None = Field(default=None, description="McpCallRecord of this call in the traffic log")
    request_bytes: int = Field(default=0, ge=0)
    response_bytes: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)


class AssistantContext(_Model):
    """What the Studio has open when the question is asked; given to the agent as context."""

    ref: str | None = Field(default=None, max_length=2048)
    run_id: str | None = Field(default=None, max_length=128)


class AssistantMessageRequest(_Model):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] = Field(
        description="The question; surrounding whitespace is removed and a blank question is rejected"
    )
    context: AssistantContext | None = None


ToolCallState = Literal["running", "ok", "error"]


class ToolCallCard(_Model):
    index: int = Field(ge=1, description="1-based position within the turn")
    tool: str
    arguments: dict[str, Any]
    state: ToolCallState
    call_id: str | None = None
    request_bytes: int = Field(default=0, ge=0)
    response_bytes: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    error: ErrorPayload | None = None
    result: Any = Field(default=None, description="Parsed JSON of the tool result text (text when not JSON)")


CitationKind = Literal["run", "filter", "manifest"]


class Citation(_Model):
    kind: CitationKind
    run_id: str
    filter: str | None = Field(default=None, description="kind filter: the measurements filter")
    uri: str = Field(description="bia:// resource the citation points to")
    in_text: bool = Field(description="The answer text names it (run ID or filter)")
    measured: bool = Field(
        default=True,
        description="kind filter: a measurements call with this filter on this run exists in the conversation",
    )


class NumberCheck(_Model):
    """A number in the answer: whether a tool call of the conversation holds it and whether the answer cites it."""

    text: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    grounded: bool = Field(description="A tool argument or tool result of the conversation contains this value")
    in_question: bool = Field(
        default=False,
        description="Not grounded, but a question of the conversation holds it (the user's number, not a measurement)",
    )
    cited: bool = Field(
        default=True,
        description="The answer names its source: a run ID the tools returned, or a Sources line when no run was used",
    )


TurnState = Literal["running", "answered", "failed"]


class AssistantTurn(_Model):
    turn_id: str
    question: str
    context: AssistantContext | None = None
    asked_at: datetime
    state: TurnState
    tool_calls: list[ToolCallCard] = Field(default_factory=list)
    answer: str | None = None
    answered_at: datetime | None = None
    citations: list[Citation] = Field(default_factory=list)
    numbers: list[NumberCheck] = Field(default_factory=list)
    checks: list[str] = Field(
        default_factory=list, description="Self-check notes the assistant sent back to the model before it answered"
    )
    error: ErrorPayload | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)


class Conversation(_Model):
    conversation_id: str
    created_at: datetime
    provider: AgentProviderName
    model: str
    client: str = Field(description="MCP clientInfo name the assistant connects with")
    state: Literal["idle", "running"]
    turns: list[AssistantTurn] = Field(default_factory=list)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost_usd: float | None = Field(description="0 for a local provider; null when not computed")


class AssistantStatus(_Model):
    configured: bool
    provider: AgentProviderName | None = None
    model: str | None = None
    endpoint: str | None = Field(default=None, description="Provider base URL (never a key)")
    local: bool = Field(default=False, description="The provider runs on this machine (no cost)")
    hint: str | None = Field(default=None, description="How to configure the provider when it is not")
    client: str
    connected: bool = Field(description="The assistant's in-process MCP session is open")
    tools: list[str] = Field(default_factory=list)
    busy: bool = False


class TranscriptProvider(_Model):
    name: AgentProviderName
    model: str
    endpoint: str
    local: bool
    cost_usd: float | None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class TranscriptTotals(_Model):
    turns: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    failed_calls: int = Field(ge=0)
    request_bytes: int = Field(ge=0)
    response_bytes: int = Field(ge=0)
    ungrounded_numbers: int = Field(ge=0, description="Answer numbers that no tool argument or result contains")
    uncited_numbers: int = Field(ge=0, description="Answer numbers in answers that cite no run or Sources line")
    unmeasured_filters: int = Field(
        default=0, ge=0, description="Cited filters that no measurements call applied to the cited run"
    )
    self_checks: int = Field(default=0, ge=0, description="Answers sent back to the model by the self-check")


class Transcript(_Model):
    """Exported assistant conversation (``bia.transcript/1``): the JSON receipt beside the Markdown."""

    schema_: Literal["bia.transcript/1"] = Field(default=TRANSCRIPT_SCHEMA, alias="schema")
    conversation_id: str
    created_at: datetime
    exported_at: datetime
    product: str
    version: str
    mcp_client: str
    provider: TranscriptProvider
    turns: list[AssistantTurn]
    totals: TranscriptTotals


# --------------------------------------------------------------------------- experiments and statistics (task_0014)

EXPERIMENT_SCHEMA = "bia.experiment/1"
STATS_SCHEMA = "bia.stats/1"
# Columns of the plate layout CSV, in this order (import and export).
LAYOUT_CSV_COLUMNS: tuple[str, ...] = ("well", "condition", "compound", "concentration", "unit", "replicate")
# Plate format (wells) → (rows, columns).
PLATE_FORMATS: dict[int, tuple[int, int]] = {6: (2, 3), 12: (3, 4), 24: (4, 6), 48: (6, 8), 96: (8, 12), 384: (16, 24)}
PlateFormat = Literal[6, 12, 24, 48, 96, 384]
WELL_PATTERN = r"^[A-P](0[1-9]|1[0-9]|2[0-4])$"
WellId = Annotated[str, Field(pattern=WELL_PATTERN, description="Row letter and two-digit column, e.g. B03")]
CONDITION_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
ConditionId = Annotated[str, Field(pattern=CONDITION_ID_PATTERN)]
MAX_EXPERIMENT_OPS = 50
MAX_LAYOUT_CSV_BYTES = 256 * 1024
ImageWellSource = Literal["metadata", "filename", "manual"]
TestFamily = Literal["kruskal_dunn", "welch_games_howell"]
StatsMetric = Literal["marker_ratio", "marker_mean", "positive_pct", "count", "area", "colocalization"]
QuickPresetId = Literal["marker-positive", "count-nuclei", "nuclear-intensity", "cell-ring", "custom", "colocalization"]


class QuickPreset(_Model):
    schema_: Literal["bia.preset/1"] = Field(default="bia.preset/1", alias="schema")
    id: QuickPresetId
    version: Literal[1] = 1
    metric: StatsMetric
    requires_marker: bool


class CustomQuickSettings(_Model):
    metric: StatsMetric = "count"
    diameter_px: DiameterPx | None = None
    ring_px: int = Field(default=5, ge=1, le=50)
    positive_threshold: float | None = Field(default=None, allow_inf_nan=False)


EffectMagnitude = Literal["negligible", "small", "medium", "large"]
Significance = Literal["ns", "*", "**", "***"]
QcCheckId = Literal["focus", "count_outliers", "edge_effect"]
QcStatus = Literal["pass", "warn", "unavailable"]


class Condition(_Model):
    """One experimental condition of the plate legend (vehicle, a compound at one concentration, a control)."""

    id: ConditionId = Field(description="Stable identifier derived from the name (lower case)")
    name: str = Field(min_length=1, max_length=80)
    compound: str | None = Field(default=None, max_length=80, description="Compound or treatment; empty for vehicle")
    concentration: float | None = Field(
        default=None, ge=0, allow_inf_nan=False, description="Dose in `unit`; 0 or empty for vehicle"
    )
    unit: str | None = Field(default=None, max_length=16, description="Dose unit, e.g. nM, µM, ng/mL")
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$", description="Legend and plate-map colour")


class WellAssignment(_Model):
    well: WellId
    condition: ConditionId
    replicate: int = Field(default=1, ge=1, le=99, description="Replicate number recorded for the well")


class WellImage(_Model):
    """An image (field of view) of a well, mapped from vendor metadata or the file name."""

    well: WellId
    ref: str = Field(min_length=1, max_length=1024)
    field: int = Field(default=1, ge=1, le=999, description="Field of view within the well, 1-based")
    source: ImageWellSource = "manual"


class Exclusion(_Model):
    well: WellId
    reason: str = Field(min_length=3, max_length=200, description="Why the well is excluded (mandatory)")
    created_at: datetime
    client: str | None = None


class ExperimentAnalysis(_Model):
    """How the plate is analysed: the segmentation batch and the per-object readout."""

    nuclear_channel: int = Field(default=0, ge=0, description="Channel segmented (nuclear stain)")
    marker_channel: int | None = Field(
        default=None, ge=0, description="Channel measured inside nuclei and in a cytoplasm ring (marker)"
    )
    z: int | Literal["max"] | None = Field(default=None, description="Z index, 'max' projection or middle plane")
    best_focus: bool = False
    second_marker_channel: int | None = Field(default=None, ge=0)
    preset: QuickPreset | None = None
    params: SegmentationParams = Field(default_factory=SegmentationParams)
    ring_px: int = Field(default=5, ge=1, le=50, description="Width of the cytoplasm ring around each nucleus")
    positive_threshold: float | None = Field(
        default=None,
        allow_inf_nan=False,
        description="Marker intensity above which a nucleus is positive; empty = 95th percentile of the "
        "reference wells",
    )
    batch_id: str | None = Field(default=None, description="Segmentation batch of the plate (set by analyze)")


class Experiment(_Model):
    """``bia.experiment/1``: plate layout, conditions, replicates, images and exclusions; revisioned."""

    schema_: Literal["bia.experiment/1"] = Field(default=EXPERIMENT_SCHEMA, alias="schema")
    experiment_id: str = Field(pattern=r"^exp_\d{8}T\d{6}Z_[0-9a-f]{8}$")
    name: str = Field(min_length=1, max_length=120)
    revision: int = Field(ge=1, description="Increases by one with every accepted edit")
    created_at: datetime
    updated_at: datetime
    client: str | None = Field(default=None, description="Client of the last accepted edit")
    plate_format: PlateFormat = 96
    reference_condition: ConditionId | None = Field(
        default=None, description="Condition every other condition is compared with (vehicle)"
    )
    conditions: list[Condition] = Field(default_factory=list)
    wells: list[WellAssignment] = Field(default_factory=list, description="Assigned wells, sorted by well")
    images: list[WellImage] = Field(default_factory=list)
    exclusions: list[Exclusion] = Field(default_factory=list)
    analysis: ExperimentAnalysis = Field(default_factory=ExperimentAnalysis)


class ExperimentSummary(_Model):
    experiment_id: str
    name: str
    revision: int
    updated_at: datetime
    plate_format: PlateFormat
    conditions: int = Field(ge=0)
    wells: int = Field(ge=0)
    images: int = Field(ge=0)
    exclusions: int = Field(ge=0)
    batch_id: str | None = None


class CreateExperimentRequest(_Model):
    name: str = Field(min_length=1, max_length=120)
    plate_format: PlateFormat = 96


class UpsertConditionOp(_Model):
    op: Literal["upsert_condition"]
    name: str = Field(min_length=1, max_length=80)
    id: ConditionId | None = Field(default=None, description="Existing condition to change; new when absent")
    compound: str | None = Field(default=None, max_length=80)
    concentration: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    unit: str | None = Field(default=None, max_length=16)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$", description="Palette colour when absent")


class RemoveConditionOp(_Model):
    op: Literal["remove_condition"]
    id: ConditionId


class AssignWellsOp(_Model):
    op: Literal["assign"]
    wells: list[WellId] = Field(min_length=1, max_length=384)
    condition: ConditionId | None = Field(description="Condition painted; null clears the wells")
    replicate: int | None = Field(default=None, ge=1, le=99, description="Replicate; unchanged (or 1) when absent")


class ExcludeWellsOp(_Model):
    op: Literal["exclude"]
    wells: list[WellId] = Field(min_length=1, max_length=384)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)] = Field(
        description="Why the wells are excluded (3-200 characters after trimming); shown in exports and Methods"
    )


class IncludeWellsOp(_Model):
    op: Literal["include"]
    wells: list[WellId] = Field(min_length=1, max_length=384)


class SetReferenceOp(_Model):
    op: Literal["set_reference"]
    condition: ConditionId


class SetImagesOp(_Model):
    op: Literal["set_images"]
    images: list[WellImage] = Field(max_length=BATCH_MAX_ITEMS)


class SetAnalysisOp(_Model):
    op: Literal["set_analysis"]
    nuclear_channel: int | None = Field(default=None, ge=0)
    marker_channel: int | None = Field(default=None, ge=0)
    clear_marker: bool = Field(default=False, description="Remove the marker channel")
    ring_px: int | None = Field(default=None, ge=1, le=50)
    positive_threshold: float | None = Field(default=None, allow_inf_nan=False)
    clear_threshold: bool = Field(default=False, description="Back to the automatic threshold")


class ImportLayoutOp(_Model):
    op: Literal["import_layout"]
    csv: str = Field(max_length=MAX_LAYOUT_CSV_BYTES, description="Layout CSV text (well,condition,…,replicate)")


class RestoreOp(_Model):
    op: Literal["restore"]
    revision: int = Field(ge=1, description="Earlier revision whose content becomes current (undo)")


class RenameOp(_Model):
    op: Literal["rename"]
    name: str = Field(min_length=1, max_length=120)


ExperimentOp = Annotated[
    UpsertConditionOp
    | RemoveConditionOp
    | AssignWellsOp
    | ExcludeWellsOp
    | IncludeWellsOp
    | SetReferenceOp
    | SetImagesOp
    | SetAnalysisOp
    | ImportLayoutOp
    | RestoreOp
    | RenameOp,
    Field(discriminator="op"),
]


class ExperimentEdit(_Model):
    """Ops applied atomically to ``expected_revision``; a stale revision is ``REVISION_CONFLICT``."""

    expected_revision: int = Field(ge=1)
    ops: list[ExperimentOp] = Field(min_length=1, max_length=MAX_EXPERIMENT_OPS)


class PlateImportItem(_Model):
    ref: str
    name: str
    format: ImageFormat | None = None
    well: WellId | None = None
    field: int | None = Field(default=None, ge=1)
    source: Literal["metadata", "filename"] | None = None
    reason: str | None = Field(default=None, description="Why the file is not mapped or not readable")


class PlateImportPreview(_Model):
    """Proposed well mapping of a folder: confirm it with a ``set_images`` edit."""

    folder: str
    pattern: str | None = Field(default=None, description="Custom file-name pattern used (named groups row, col)")
    items: list[PlateImportItem]
    mapped: int = Field(ge=0)
    unmapped: int = Field(ge=0)
    formats: dict[str, int] = Field(description="Files per format")
    metadata_source: str | None = Field(default=None, description="Vendor metadata used for wells, e.g. Zeiss CZI")


class PlateImportRequest(_Model):
    folder: str = Field(min_length=1, max_length=1024, description="Folder reference, e.g. file:f5/plate")
    pattern: str | None = Field(
        default=None, max_length=256, description="Custom file-name regex with named groups row, col (field)"
    )


class AnalyzeExperimentRequest(_Model):
    """Segment every mapped image as one batch; ``expected_revision`` guards against a stale layout."""

    expected_revision: int = Field(ge=1)
    nuclear_channel: int | None = Field(default=None, ge=0)
    marker_channel: int | None = Field(default=None, ge=0)
    z: int | Literal["max"] | None = None
    best_focus: bool | None = None
    params: SegmentationParams = Field(default_factory=SegmentationParams)


class GroupStats(_Model):
    condition: ConditionId
    name: str
    n_wells: int = Field(ge=0, description="Wells analysed (excluded wells do not count)")
    n_excluded: int = Field(ge=0)
    n_objects: int = Field(ge=0)
    median: float | None = None
    q1: float | None = None
    q3: float | None = None
    mean: float | None = None
    sd: float | None = None
    tested: bool = Field(description="Part of the inferential test (at least 3 wells)")
    reason: str | None = Field(default=None, description="Why the condition is descriptive only")


class OmnibusTest(_Model):
    test: Literal["kruskal_wallis", "welch_anova"]
    statistic: float
    df1: float
    df2: float | None = None
    p_value: float
    groups: int = Field(ge=2)


class Comparison(_Model):
    condition: ConditionId
    name: str
    reference: ConditionId
    n: int = Field(ge=0)
    n_reference: int = Field(ge=0)
    median_difference: float = Field(description="Median of the condition's wells minus the reference median")
    cliffs_delta: float = Field(ge=-1, le=1, description="P(x > y) − P(x < y), condition x against reference y")
    magnitude: EffectMagnitude
    p_value: float = Field(description="Unadjusted two-sided p (Dunn z test or Games–Howell)")
    p_adjusted: float = Field(description="Holm-adjusted (Dunn) or Games–Howell family-wise p")
    significance: Significance


class DoseResponseFit(_Model):
    """Four-parameter logistic fit of per-well values against log10 concentration."""

    compound: str
    unit: str | None = None
    ic50: float | None = Field(default=None, description="Half-maximal concentration (IC50/EC50) in `unit`")
    ci_low: float | None = None
    ci_high: float | None = None
    log10_ic50_se: float | None = None
    hill: float | None = None
    top: float | None = None
    bottom: float | None = None
    r_squared: float | None = None
    n_wells: int = Field(ge=0)
    n_concentrations: int = Field(ge=0)
    ci_method: str = Field(description="How the 95 % confidence interval was computed")
    message: str | None = Field(default=None, description="Why no fit was reported")


class QcCheck(_Model):
    id: QcCheckId
    status: QcStatus
    value: float | None = None
    threshold: str = Field(description="Rule the value is checked against")
    detail: str
    wells: list[WellId] = Field(
        default_factory=list,
        description="Flagged wells still included (suggested exclusions); flagged wells already excluded are "
        "named in detail",
    )


class ExclusionNote(_Model):
    well: WellId
    reason: str


class StatsFiles(_Model):
    """Figures and exports of one result: ``uri`` + name is the MCP resource, ``url`` + name the REST path."""

    key: str = Field(description="Result key (revision, metric, test and input digest)")
    uri: str = Field(description="bia:// resource prefix, e.g. bia://experiments/{id}/files/{key}/")
    url: str = Field(description="REST prefix, e.g. /api/experiments/{id}/files/{key}/")
    figures: list[str] = Field(description="Figure files: SVG and PNG (300 dpi)")
    exports: list[str] = Field(description="CSV tables, Methods text, and standalone HTML/PDF reports")
    screen: list[str] = Field(
        default_factory=list,
        description="Dark-theme SVGs of the Studio's Results panel (same data as the figures; not exports)",
    )


class StatsResult(_Model):
    """``bia.stats/1``: per-well group comparison of one experiment revision (complete over REST and CLI; the
    MCP tool shortens it to 16 KiB when needed and sets ``truncated``)."""

    schema_: Literal["bia.stats/1"] = Field(default=STATS_SCHEMA, alias="schema")
    experiment_id: str
    revision: int = Field(ge=1)
    batch_id: str | None = None
    metric: StatsMetric
    metric_label: str
    metric_unit: str | None = None
    unit_of_analysis: Literal["well"] = "well"
    test_family: TestFamily
    correction: Literal["holm", "games_howell"]
    alpha: float = 0.05
    reference: ConditionId | None = None
    wells_total: int = Field(ge=0, description="Assigned wells")
    wells_analysed: int = Field(ge=0, description="Assigned, not excluded, with at least one analysed image")
    positive_threshold: float | None = Field(default=None, description="Marker threshold used for positive_pct")
    groups: list[GroupStats]
    omnibus: OmnibusTest | None = None
    comparisons: list[Comparison]
    dose_response: list[DoseResponseFit]
    qc: list[QcCheck]
    exclusions: list[ExclusionNote]
    notes: list[str] = Field(description="Assumptions and refusals in plain language")
    methods_text: str
    files: StatsFiles
    truncated: bool = Field(
        default=False,
        description="True only in a size-limited MCP result: some conditions or the Methods text were left out; "
        "the complete result is files.uri + result.json",
    )


class WellRow(_Model):
    """One well of the per-well table (all readouts; the unit of analysis)."""

    well: WellId
    condition: ConditionId | None = None
    replicate: int | None = None
    excluded: bool = False
    exclusion_reason: str | None = None
    images: int = Field(ge=0)
    analysed_images: int = Field(ge=0)
    count: float | None = Field(default=None, description="Nuclei per well (sum over fields)")
    area: float | None = Field(default=None, description="Median nuclear area (µm², or px without pixel size)")
    marker_mean: float | None = None
    marker_ratio: float | None = None
    colocalization: float | None = None
    positive_pct: float | None = None
    focus: float | None = Field(default=None, description="Median focus score (variance of the Laplacian)")
    run_ids: list[str] = Field(default_factory=list)


class WellTable(_Model):
    experiment_id: str
    revision: int
    batch_id: str | None = None
    area_unit: Literal["µm²", "px"] | None = None
    positive_threshold: float | None = None
    rows: list[WellRow]


class FixtureFile(_Model):
    format: str
    ref: str = Field(description="file: reference under the data root")
    licence: str
    credit: str
    source: str
    present: bool


class PlateFixtureInfo(_Model):
    """Fixture F5 (task_0014): a public multiwell plate with conditions plus one sample per vendor format."""

    id: Literal["f5"] = "f5"
    name: str
    licence: str
    citation: str
    source: str
    directory: str
    plate_folder: str = Field(description="Folder of the plate images (data-root relative)")
    plate_images: int = Field(ge=0, description="Plate images present")
    plate_expected: int = Field(ge=0)
    layout_csv: str = Field(description="Layout CSV derived from the published plate map (data-root relative)")
    samples: list[FixtureFile]
    ready: bool
    fetch_command: str = "bia fixtures fetch f5"


# --------------------------------------------------------------------------- quick analysis


class DetectedChannel(_Model):
    index: int = Field(ge=0)
    name: str
    role: Literal["nuclei", "marker", "cytoplasm", "unknown"]
    confidence: Literal["high", "low"]
    reason: str


class DetectedField(_Model):
    ref: str
    name: str
    format: ImageFormat
    channels: list[DetectedChannel]
    pixel_size: PixelSize | None = None
    size_z: int = Field(ge=1)
    size_y: int | None = Field(default=None, gt=0, description="Plane height in level-0 pixels")
    size_x: int | None = Field(default=None, gt=0, description="Plane width in level-0 pixels")
    well: WellId | None = None
    field: int | None = Field(default=None, ge=1)
    well_source: ImageWellSource | None = None


class SkippedFile(_Model):
    path: str
    reason: str


class DetectionWarning(_Model):
    code: Literal["empty", "incomplete_plate", "unmapped_wells", "unknown_pixel_size", "confirm_channels", "multiple_z"]
    message: str


class DetectionReport(_Model):
    """Metadata and proposed mappings from a local folder preview."""

    schema_: Literal["bia.detection/1"] = Field(default=DETECTION_SCHEMA, alias="schema")
    folder: str
    formats: dict[ImageFormat, int]
    plate_format: PlateFormat | None = None
    fields: list[DetectedField]
    skipped: list[SkippedFile]
    warnings: list[DetectionWarning]


class RunEstimate(_Model):
    """Expected compute time of a quick analysis, measured from earlier runs of this store.

    ``seconds`` is the median duration of the newest comparable succeeded runs
    (same engine, model and requested device; analysed plane area within a
    factor of two of the detected fields) times ``fields``. Without comparable
    runs ``seconds`` and ``per_field_seconds`` are null: no number is invented.
    """

    fields: int = Field(ge=0, description="Fields the plan segments")
    seconds: float | None = Field(default=None, ge=0, description="Estimated total compute time; null = no basis")
    per_field_seconds: float | None = Field(default=None, ge=0, description="Median seconds per field of the basis")
    runs: int = Field(default=0, ge=0, description="Comparable runs in the basis (newest first, at most 20)")
    engine: EngineName = "cellpose"
    device: Literal["cpu", "cuda"] | None = Field(default=None, description="Device the basis runs used")


class QuickAnalysisPlan(_Model):
    """The detected inputs and the requests consumed by Batch and Experiment."""

    detection: DetectionReport
    preset: QuickPresetId = "marker-positive"
    preset_version: Literal[1] = 1
    batch: BatchRequest
    analysis: ExperimentAnalysis
    metric: StatsMetric = "positive_pct"
    estimate: RunEstimate | None = Field(default=None, description="Compute time from earlier runs of this store")


QuickExampleId = Literal["synthetic-plate", "bbbc013"]


class ExamplePreparation(_Model):
    """Progress of the data preparation of a Home example (a download runs in the background)."""

    state: JobState
    stage: Literal["write", "download", "convert"] | None = None
    progress: float = Field(default=0.0, ge=0, le=1)
    bytes_done: int = Field(default=0, ge=0)
    bytes_total: int = Field(default=0, ge=0)
    cancel_requested: bool = False
    started_at: datetime
    finished_at: datetime | None = None
    error: ErrorPayload | None = None


class QuickExample(_Model):
    """An example project of the Home empty state: its data folder, source, size and licence."""

    id: QuickExampleId
    folder: str = Field(description="Data-root folder Home scans once the data is ready")
    layout_csv: str | None = Field(default=None, description="Data-root path of the example's layout CSV")
    network: bool = Field(description="Preparing the data downloads it")
    download_bytes: int = Field(default=0, ge=0, description="Bytes downloaded when the data is missing")
    licence: str
    source: str | None = None
    citation: str | None = None
    ready: bool = Field(description="Every image and the layout CSV are present")
    unavailable: Literal["offline"] | None = Field(default=None, description="Why preparing is not possible now")
    preparation: ExamplePreparation | None = Field(default=None, description="The latest preparation of this process")


class ConfirmQuickDetection(_Model):
    folder: str = Field(min_length=1, max_length=1024)
    name: str = Field(min_length=1, max_length=120)
    preview_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    nuclear_channel: int = Field(ge=0)
    marker_channel: int | None = Field(default=None, ge=0)
    second_marker_channel: int | None = Field(default=None, ge=0)
    plate_format: PlateFormat | None = None
    preset: QuickPresetId = "marker-positive"
    custom: CustomQuickSettings | None = None
    diameter_px: DiameterPx | None = None
    z: Annotated[int, Field(ge=0)] | Literal["middle", "max"] | None = None
    well_overrides: dict[str, WellId] = Field(default_factory=dict, max_length=BATCH_MAX_ITEMS)


class QuickTrialRequest(_Model):
    expected_revision: int = Field(ge=1)


class WatchFolderRequest(_Model):
    folder: str = Field(min_length=1, max_length=1024)
    settle_seconds: float = Field(default=30, ge=1, le=600, allow_inf_nan=False)


class QuickFolderPage(_Model):
    folder: str
    parent: str | None
    children: list[str]


LOCATE_MAX_FILES = 5000
LOCATE_MAX_BODY_BYTES = 2 * 1024 * 1024


class DroppedFile(_Model):
    """One file of a folder dropped or chosen in the browser: only its relative name and size are sent."""

    path: str = Field(min_length=1, max_length=512, description="Path below the dropped folder, '/'-separated")
    size: int = Field(ge=0, description="Size in bytes")


class LocateFolderRequest(_Model):
    """A folder named by the browser; the server finds the folder under the data root with this exact listing."""

    name: str = Field(min_length=1, max_length=255, description="Name of the dropped folder")
    files: list[DroppedFile] = Field(min_length=1, max_length=LOCATE_MAX_FILES)


class LocatedFolder(_Model):
    status: Literal["found", "not_found", "ambiguous", "search_limit"] = Field(
        description="found: exactly one folder matches; ambiguous: several match; "
        "search_limit: the data root is larger than the search bound"
    )
    folder: str | None = Field(default=None, description="The matching folder relative to the data root")
    candidates: list[str] = Field(
        default_factory=list, description="Folders with the same name (at most 10), matching or not"
    )
    searched: int = Field(ge=0, description="Directories visited")


class WatchFolderStatus(_Model):
    folder: str | None = None
    experiment_revision: int | None = None
    active: bool = False
    pending: int = 0
    skipped: list[SkippedFile] = Field(default_factory=list)
    error: str | None = None


class QuickAnalysisResult(_Model):
    experiment: Experiment
    batch: BatchInfo
    wells: WellTable
