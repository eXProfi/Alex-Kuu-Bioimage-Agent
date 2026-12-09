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

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import ErrorPayload

RUN_SCHEMA = "bia.run/1"
MEASUREMENTS_SCHEMA = "bia.measurements/1"
EVENTS_SCHEMA = "bia.events/1"

SourceKind = Literal["idr", "zarr", "file"]
ImageFormat = Literal["ome-zarr", "ome-tiff", "tiff", "png"]
EngineName = Literal["cellpose", "baseline"]
Device = Literal["cpu", "cuda", "auto"]
JobState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
Stage = Literal["fetch", "normalize", "segment", "postprocess", "measure", "write"]
STAGES: tuple[Stage, ...] = ("fetch", "normalize", "segment", "postprocess", "measure", "write")
RunStatus = Literal["succeeded", "failed"]
EditSource = Literal["parameters", "manual-edit", "engine-change"]
LabelTileMode = Literal["fill", "contour"]
QcFlag = Literal["over_split_candidate", "under_merge_candidate", "border", "tiny", "low_contrast"]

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


class ImageListItem(_Model):
    ref: str
    name: str
    format: ImageFormat | None = None
    size_bytes: int | None = None
    modified: datetime | None = None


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
    model: str = Field(default="nuclei", description="Cellpose model type, or 'otsu-watershed'")
    diameter_px: float | None = Field(
        default=None, ge=3, le=300, description="Expected object diameter in analysis pixels; null = engine default"
    )
    flow_threshold: float = Field(default=0.4, ge=0, le=3)
    cellprob_threshold: float = Field(default=0.0, ge=-6, le=6)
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


class SegmentationOutput(_Model):
    """What an engine returns. ``labels`` is held outside the model as a NumPy array."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    labels: Any = Field(description="2-D integer label array, 0 = background")
    engine_version: str
    model_id: str
    model_sha256: str | None = None
    device: Literal["cpu", "cuda"]
    effective_params: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------- jobs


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


# --------------------------------------------------------------------------- runs


class ArtifactInfo(_Model):
    name: str = Field(description="File name inside the run directory")
    media_type: str
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class StageTiming(_Model):
    stage: Stage
    seconds: float = Field(ge=0)


class InputRecord(_Model):
    ref: str
    name: str
    url: str | None = None
    format: ImageFormat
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
    name: EngineName
    version: str
    model_id: str
    model_sha256: str | None = None
    device: Literal["cpu", "cuda"]
    effective_params: dict[str, Any] = Field(default_factory=dict)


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
    engine: EngineName
    model_id: str | None = None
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
            engine=m.params.engine,
            model_id=m.engine.model_id if m.engine else None,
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


class ReproduceReport(_Model):
    original_run: str
    new_run: str
    original_labels_sha256: str
    new_labels_sha256: str
    identical: bool


# --------------------------------------------------------------------------- measurements and QC


class ColumnSummary(_Model):
    column: str
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    median: float | None = None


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


class Point(_Model):
    x: float
    y: float


class QcFinding(_Model):
    flag: QcFlag
    labels: list[int]
    message: str
    suggestion: str
    severity: Literal["info", "warning"]
    bbox: tuple[float, float, float, float] = Field(
        description="(min_x, min_y, max_x, max_y) in full-resolution pixels"
    )


class ObjectDetail(_Model):
    run_id: str
    label: int = Field(ge=1)
    values: dict[str, float | int | None]
    contour: list[Point] = Field(description="Outer contour in full-resolution pixel coordinates")
    flags: list[QcFlag] = Field(default_factory=list)


# --------------------------------------------------------------------------- MCP traffic


class McpCallRecord(_Model):
    call_id: str
    ts: datetime
    client: str | None = Field(default=None, description="clientInfo name and version from initialize")
    transport: Literal["http", "stdio"]
    method: str = Field(description="JSON-RPC method, e.g. tools/call")
    tool: str | None = None
    request_bytes: int = Field(ge=0)
    response_bytes: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
    ok: bool
    error_code: str | None = None
    run_id: str | None = None
    job_id: str | None = None


class McpClientInfo(_Model):
    session_id: str
    client: str | None
    transport: Literal["http", "stdio"]
    connected_at: datetime
    last_seen: datetime
    calls: int = Field(ge=0)


# --------------------------------------------------------------------------- status and overview


class QueueStatus(_Model):
    running: int = Field(ge=0)
    queued: int = Field(ge=0)
    capacity: int = Field(ge=1, description="Maximum queued jobs")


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


# --------------------------------------------------------------------------- events


EventType = Literal[
    "job.created",
    "job.updated",
    "job.finished",
    "run.created",
    "mcp.call",
    "mcp.client",
    "status.changed",
]


class Event(_Model):
    """Envelope of the ``bia.events/1`` WebSocket stream; ``seq`` is strictly increasing."""

    schema_: Literal["bia.events/1"] = Field(default=EVENTS_SCHEMA, alias="schema")
    seq: int = Field(ge=1)
    ts: datetime
    type: EventType
    data: Annotated[
        dict[str, Any], Field(description="JobInfo, RunSummary, McpCallRecord, McpClientInfo or StatusInfo")
    ]

    @field_validator("data")
    @classmethod
    def _object(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(v, dict):
            raise ValueError("data must be an object")
        return v
