"""REST routes of connection packet §4. Every route delegates to one ``App`` operation.

Blocking ``App`` calls run outside the event loop: plain ``def`` endpoints run in
Starlette's thread pool; job waits (up to 30 s) use a separate bounded limiter so
long waits never starve tile and table requests.
"""

from __future__ import annotations

import functools
import math
from typing import TYPE_CHECKING, Annotated, Any, Literal

import anyio
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from bioimage_agent import __version__
from bioimage_agent.domain.errors import BiaError, ErrorCode, ErrorPayload, label_file_too_large
from bioimage_agent.domain.types import (
    BATCH_MAX_ITEMS,
    LOCATE_MAX_BODY_BYTES,
    ActiveLearningPage,
    AnalyzeExperimentRequest,
    AutoTrainRequest,
    BatchInfo,
    BatchRequest,
    BatchSummary,
    ChannelRender,
    CiStatus,
    ClassFractions,
    ClassifierApplyRequest,
    ClassifierApplyResult,
    ClassifierTrainRequest,
    ClassifierVersion,
    CompareObjects,
    CompareReport,
    ConfirmQuickDetection,
    CreateExperimentRequest,
    DeployInfo,
    DetectionReport,
    DiameterEstimate,
    DiameterRequest,
    EditSummary,
    EvalReport,
    EvalSummary,
    EvaluateRequest,
    Experiment,
    ExperimentEdit,
    ExperimentSummary,
    FilterCheck,
    GroundTruthInfo,
    Histogram,
    ImageMetadata,
    ImagePage,
    JobInfo,
    LabelTileMode,
    Lineage,
    LocatedFolder,
    LocateFolderRequest,
    LogLevelName,
    LogPage,
    McpCallRecord,
    McpClientInfo,
    MeasurementsPage,
    MeasurementSummary,
    ModelExportInfo,
    ModelsPage,
    ModelStatusRequest,
    ModelVersion,
    NapariLaunch,
    ObjectDetail,
    Overview,
    PlaneSelection,
    PlateFixtureInfo,
    PlateImportPreview,
    PlateImportRequest,
    PruneReport,
    PruneRequest,
    QcFinding,
    QuickExample,
    QuickFolderPage,
    QuickPreset,
    QuickTrialRequest,
    RegistryState,
    ReproduceReport,
    RunEstimate,
    RunHistoryItem,
    RunManifest,
    RunPage,
    SavedFilters,
    SaveFilterRequest,
    SegmentParamsInfo,
    SegmentRequest,
    StatsMetric,
    StatsResult,
    StatusInfo,
    StoreUsage,
    Telemetry,
    TestFamily,
    TrackingStatus,
    TrainingJob,
    TrainingPlan,
    TrainingRequest,
    TrainingSet,
    WatchFolderRequest,
    WatchFolderStatus,
    WellTable,
)
from bioimage_agent.logging_setup import LOG_BUFFER_RECORDS, recent_logs

from .models import DetectFolderRequest, HealthLive, HealthReady, LabelAt

__all__ = [
    "IMAGE_TILE_CACHE",
    "LABEL_TILE_CACHE",
    "MAX_TILE_CHANNELS",
    "WAIT_CONCURRENCY",
    "client_label",
    "get_app",
    "parse_channels",
    "parse_z",
    "router",
]

IMAGE_TILE_CACHE = "private, max-age=300"
LABEL_TILE_CACHE = "private, max-age=31536000, immutable"  # runs are immutable
ARTIFACT_CACHE = "private, max-age=31536000, immutable"
MAX_TILE_CHANNELS = 16
WAIT_CONCURRENCY = 16  # concurrent blocking job waits; extra waiters get the current status


def get_app(request: Request) -> Any:
    """The ``App`` bound by :func:`bioimage_agent.api.create_api`."""
    return request.app.state.bia_app


if TYPE_CHECKING:
    from bioimage_agent.app import App

    BiaApp = App
else:
    # Resolved at runtime by FastAPI; the App module is not imported by the API package.
    BiaApp = Annotated[Any, Depends(get_app)]

ClientHeader = Annotated[
    str | None,
    Header(description="Caller label for jobs: 'studio' from the web client; anything else is recorded as 'api'"),
]

_ERRORS: dict[int | str, dict[str, Any]] = {
    "default": {"model": ErrorPayload, "description": "Structured error (ErrorPayload)"},
}
_Z_HELP = "Z index, 'max' for a maximum projection, 'mid' or empty for the middle plane"
_FILTER_HELP = (
    "bia.filter/1: clauses '<column> <op> <number>' joined by 'and', e.g. 'area_um2 > 30 and solidity >= 0.9'"
)
# Transport cap above the grammar's 1024-character limit, so parse_filter reports over-long text
# with the same error on every route and through MCP.
_FILTER_QUERY_MAX = 4096
_COLUMN_HELP = "A bia.measurements/1 column"
_PNG: dict[int | str, dict[str, Any]] = {200: {"content": {"image/png": {}}, "description": "PNG image"}}

router = APIRouter(responses=_ERRORS)


# ------------------------------------------------------------------ helpers


def client_label(header: str | None) -> Literal["studio", "api"]:
    """Job ``client`` for a REST call: ``studio`` when the web client says so, otherwise ``api``."""
    return "studio" if header is not None and header.strip().lower() == "studio" else "api"


def parse_z(value: str | None) -> int | Literal["max"] | None:
    """``z`` query value: an index, ``max`` (projection), or ``mid``/empty (middle plane → ``None``)."""
    if value is None or value.strip() == "" or value.strip().lower() == "mid":
        return None
    text = value.strip().lower()
    if text == "max":
        return "max"
    if text.isdigit():
        return int(text)
    raise BiaError(ErrorCode.INVALID_ARGUMENT, "z must be an integer ≥ 0, 'mid' or 'max'.", field="z")


def parse_channels(spec: str) -> list[ChannelRender]:
    """Parse ``index:RRGGBB:low:high`` items joined by ``;`` (``#`` before the colour is optional)."""
    items = [item.strip() for item in spec.split(";") if item.strip()]
    if not items:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "ch must name at least one channel.", field="ch")
    if len(items) > MAX_TILE_CHANNELS:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"ch may name at most {MAX_TILE_CHANNELS} channels.", field="ch")
    channels: list[ChannelRender] = []
    for item in items:
        parts = item.split(":")
        if len(parts) != 4:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, f"ch item {item!r} must have the form index:RRGGBB:low:high.", field="ch"
            )
        index_text, color, low_text, high_text = parts
        try:
            low, high = float(low_text), float(high_text)
            if not (math.isfinite(low) and math.isfinite(high)):
                raise ValueError("low and high must be finite")
            channels.append(
                ChannelRender(
                    index=int(index_text),
                    color=color if color.startswith("#") else f"#{color}",
                    low=low,
                    high=high,
                )
            )
        except (ValueError, ValidationError) as exc:
            detail = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"ch item {item!r}: {detail}", field="ch") from exc
    return channels


def _columns(value: str | None) -> list[str] | None:
    if value is None:
        return None
    names = [name.strip() for name in value.split(",") if name.strip()]
    return names or None


def _wait_limiter(request: Request) -> anyio.CapacityLimiter:
    state = request.app.state
    limiter = getattr(state, "wait_limiter", None)
    if limiter is None:
        limiter = anyio.CapacityLimiter(WAIT_CONCURRENCY)
        state.wait_limiter = limiter
    return limiter


def _png(content: bytes, cache_control: str) -> Response:
    return Response(content=content, media_type="image/png", headers={"Cache-Control": cache_control})


# ------------------------------------------------------------------ health


@router.get("/health/live", response_model=HealthLive, tags=["health"])
async def health_live() -> HealthLive:
    return HealthLive()


@router.get(
    "/health/ready",
    response_model=HealthReady,
    tags=["health"],
    responses={503: {"model": HealthReady, "description": "Server is starting or stopping"}},
)
async def health_ready(request: Request) -> Any:
    if getattr(request.app.state, "ready", False):
        return HealthReady(status="ready", version=__version__, store=request.app.state.store)
    return JSONResponse(status_code=503, content=HealthReady(status="starting", version=__version__).model_dump())


# ------------------------------------------------------------------ status


@router.get("/api/status", response_model=StatusInfo, tags=["status"])
def status(bia: BiaApp) -> StatusInfo:
    return bia.status()


@router.get("/api/overview", response_model=Overview, tags=["status"])
def overview(bia: BiaApp) -> Overview:
    return bia.overview()


# ------------------------------------------------------------------ images


@router.get("/api/images", response_model=ImagePage, tags=["images"])
def find_images(
    bia: BiaApp,
    query: Annotated[str | None, Query(max_length=256)] = None,
    folder: Annotated[str | None, Query(max_length=1024)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 25,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> ImagePage:
    return bia.find_images(query=query, folder=folder, limit=limit, cursor=cursor)


@router.get("/api/images/metadata", response_model=ImageMetadata, tags=["images"])
def image_metadata(bia: BiaApp, ref: Annotated[str, Query(min_length=1, max_length=2048)]) -> ImageMetadata:
    return bia.inspect_image(ref)


@router.get("/api/images/histogram", response_model=Histogram, tags=["images"])
def image_histogram(
    bia: BiaApp,
    ref: Annotated[str, Query(min_length=1, max_length=2048)],
    t: Annotated[int, Query(ge=0)] = 0,
    c: Annotated[int, Query(ge=0)] = 0,
    z: Annotated[str | None, Query(description=_Z_HELP)] = None,
    level: Annotated[int, Query(ge=0)] = 0,
    bins: Annotated[int, Query(ge=2, le=4096)] = 256,
) -> Histogram:
    plane = PlaneSelection(t=t, c=c, z=parse_z(z), level=level)
    return bia.histogram(ref, plane, bins=bins)


@router.get("/api/images/tile", response_class=Response, responses=_PNG, tags=["images"])
def image_tile(
    bia: BiaApp,
    ref: Annotated[str, Query(min_length=1, max_length=2048)],
    scale: Annotated[int, Query(ge=1, description="Level-0 pixels per tile pixel (power of two)")],
    x: Annotated[int, Query(ge=0, description="Tile column")],
    y: Annotated[int, Query(ge=0, description="Tile row")],
    ch: Annotated[str, Query(min_length=1, max_length=1024, description="index:RRGGBB:low:high items joined by ';'")],
    t: Annotated[int, Query(ge=0)] = 0,
    z: Annotated[int, Query(ge=0)] = 0,
) -> Response:
    channels = parse_channels(ch)
    content = bia.image_tile(ref, t=t, z=z, scale=scale, tx=x, ty=y, channels=channels)
    return _png(content, IMAGE_TILE_CACHE)


# ------------------------------------------------------------------ jobs


@router.post("/api/segment", status_code=202, response_model=JobInfo, tags=["jobs"])
def start_segmentation(bia: BiaApp, body: SegmentRequest, x_bia_client: ClientHeader = None) -> JobInfo:
    return bia.start_segmentation(body, client=client_label(x_bia_client))


@router.get("/api/segment/params", response_model=SegmentParamsInfo, tags=["jobs"])
def segment_params(bia: BiaApp) -> SegmentParamsInfo:
    """Defaults and allowed ranges of the segmentation parameters (the Studio form validates against them)."""
    return bia.segment_params()


@router.post("/api/segment/estimate-diameter", response_model=DiameterEstimate, tags=["jobs"])
def estimate_diameter(bia: BiaApp, body: DiameterRequest) -> DiameterEstimate:
    """Estimate the object diameter of one plane (Cellpose size model; Otsu components without Cellpose)."""
    return bia.estimate_diameter(body)


@router.get("/api/jobs", response_model=list[JobInfo], tags=["jobs"])
def list_jobs(bia: BiaApp) -> list[JobInfo]:
    return bia.list_jobs()


@router.get("/api/jobs/{job_id}", response_model=JobInfo, tags=["jobs"])
def job_status(bia: BiaApp, job_id: str) -> JobInfo:
    return bia.job(job_id, "status")


@router.post("/api/jobs/{job_id}/cancel", response_model=JobInfo, tags=["jobs"])
def cancel_job(bia: BiaApp, job_id: str) -> JobInfo:
    return bia.job(job_id, "cancel")


@router.get("/api/jobs/{job_id}/wait", response_model=JobInfo, tags=["jobs"])
async def wait_job(
    request: Request,
    bia: BiaApp,
    job_id: str,
    timeout_s: Annotated[float, Query(ge=0, le=30, allow_inf_nan=False)] = 30.0,
) -> JobInfo:
    limiter = _wait_limiter(request)
    if limiter.available_tokens < 1:
        # Every wait slot is busy: answer immediately instead of queueing behind other waiters.
        return await run_in_threadpool(bia.job, job_id, "status")
    return await anyio.to_thread.run_sync(functools.partial(bia.job, job_id, "wait", timeout_s), limiter=limiter)


# ------------------------------------------------------------------ batches


@router.post("/api/batches", status_code=202, response_model=BatchInfo, tags=["batches"])
def start_batch(bia: BiaApp, body: BatchRequest, x_bia_client: ClientHeader = None) -> BatchInfo:
    """Create a batch; the same idempotency_key and request again returns or resumes it (only missing items)."""
    return bia.start_batch(body, client=client_label(x_bia_client))


@router.get("/api/batches", response_model=list[BatchSummary], tags=["batches"])
def list_batches(bia: BiaApp, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[BatchSummary]:
    return bia.list_batches(limit=limit)


@router.get("/api/batches/{batch_id}", response_model=BatchInfo, tags=["batches"])
def batch_status(
    bia: BiaApp,
    batch_id: str,
    limit: Annotated[int, Query(ge=1, le=BATCH_MAX_ITEMS)] = BATCH_MAX_ITEMS,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
) -> BatchInfo:
    return bia.batch(batch_id, "status", limit=limit, cursor=cursor)


@router.post("/api/batches/{batch_id}/cancel", response_model=BatchInfo, tags=["batches"])
def cancel_batch(bia: BiaApp, batch_id: str) -> BatchInfo:
    """Stop at the next item boundary: the running item finishes, the remaining items become cancelled."""
    return bia.batch(batch_id, "cancel")


@router.get("/api/batches/{batch_id}/wait", response_model=BatchInfo, tags=["batches"])
async def wait_batch(
    request: Request,
    bia: BiaApp,
    batch_id: str,
    timeout_s: Annotated[float, Query(ge=0, le=30, allow_inf_nan=False)] = 30.0,
) -> BatchInfo:
    limiter = _wait_limiter(request)
    if limiter.available_tokens < 1:
        return await run_in_threadpool(bia.batch, batch_id, "status")
    return await anyio.to_thread.run_sync(functools.partial(bia.batch, batch_id, "wait", timeout_s), limiter=limiter)


@router.get(
    "/api/batches/{batch_id}/summary.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "Batch summary, one row per item"}},
    tags=["batches"],
)
def batch_summary_csv(bia: BiaApp, batch_id: str) -> Response:
    text = bia.batch_summary_csv(batch_id)
    return Response(
        content=text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{batch_id}_summary.csv"', "Cache-Control": "no-store"},
    )


# ------------------------------------------------------------------ runs


@router.get("/api/runs", response_model=RunPage, tags=["runs"])
def list_runs(
    bia: BiaApp,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    ref: Annotated[str | None, Query(max_length=2048)] = None,
) -> RunPage:
    return bia.list_runs(limit=limit, cursor=cursor, ref=ref)


@router.get("/api/runs/history", response_model=list[RunHistoryItem], tags=["runs"])
def run_history(bia: BiaApp, limit: Annotated[int, Query(ge=1, le=500)] = 200) -> list[RunHistoryItem]:
    return bia.run_history(limit=limit)


@router.get("/api/runs/compare", response_model=CompareReport, tags=["runs"])
def compare_runs(
    bia: BiaApp,
    a: Annotated[str, Query(min_length=1, max_length=64, description="Reference run, e.g. the parent")],
    b: Annotated[str, Query(min_length=1, max_length=64, description="Compared run, e.g. the child")],
) -> CompareReport:
    return bia.compare_runs(a, b)


@router.get("/api/runs/compare/objects", response_model=CompareObjects, tags=["runs"])
def compare_objects(
    bia: BiaApp,
    a: Annotated[str, Query(min_length=1, max_length=64, description="Reference run, e.g. the parent")],
    b: Annotated[str, Query(min_length=1, max_length=64, description="Compared run, e.g. the child")],
) -> CompareObjects:
    """Per-object Difference categories at IoU 0.5; list lengths equal the compare report's matching counts."""
    return bia.compare_objects(a, b)


@router.get("/api/runs/{run_id}", response_model=RunManifest, tags=["runs"])
def get_run(bia: BiaApp, run_id: str) -> RunManifest:
    return bia.get_run(run_id)


@router.get("/api/runs/{run_id}/measurements", response_model=MeasurementsPage, tags=["runs"])
def measurements(
    bia: BiaApp,
    run_id: str,
    filter: Annotated[str | None, Query(max_length=_FILTER_QUERY_MAX, description=_FILTER_HELP)] = None,
    sort: Annotated[str | None, Query(max_length=64)] = None,
    descending: bool = False,
    columns: Annotated[str | None, Query(max_length=2048, description="Comma-separated column names")] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 50,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    offset: Annotated[
        int | None, Query(ge=0, description="Row index of the page start instead of a cursor (virtualised tables)")
    ] = None,
) -> MeasurementsPage:
    return bia.measurements(
        run_id,
        filter=filter,
        sort=sort,
        descending=descending,
        columns=_columns(columns),
        limit=limit,
        cursor=cursor,
        offset=offset,
    )


@router.get("/api/runs/{run_id}/measurements/check", response_model=FilterCheck, tags=["runs"])
def check_filter(
    bia: BiaApp,
    run_id: str,
    filter: Annotated[str | None, Query(max_length=_FILTER_QUERY_MAX, description=_FILTER_HELP)] = None,
) -> FilterCheck:
    """Validate filter text against the run: canonical text, clauses and matched count, or the error and
    the span of the offending clause (``ok: false``; answered with 200 so editors can validate while typing)."""
    return bia.check_filter(run_id, filter)


@router.get("/api/runs/{run_id}/measurements/summary", response_model=MeasurementSummary, tags=["runs"])
def measurement_summary(
    bia: BiaApp,
    run_id: str,
    filter: Annotated[str | None, Query(max_length=_FILTER_QUERY_MAX, description=_FILTER_HELP)] = None,
    histogram: Annotated[str | None, Query(max_length=64, description=_COLUMN_HELP + " (default: area)")] = None,
    x: Annotated[str | None, Query(max_length=64, description=_COLUMN_HELP + " (default: area)")] = None,
    y: Annotated[str, Query(max_length=64, description=_COLUMN_HELP)] = "mean_intensity",
    bins: Annotated[int, Query(ge=1, le=200)] = 40,
    sample: Annotated[int, Query(ge=1, le=10_000, description="Most scatter points returned")] = 2000,
) -> MeasurementSummary:
    return bia.measurement_summary(run_id, filter=filter, histogram=histogram, x=x, y=y, bins=bins, sample=sample)


@router.get(
    "/api/runs/{run_id}/measurements.csv",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "Filtered measurement table (bia.measurements/1)"}},
    tags=["runs"],
)
def export_measurements(
    bia: BiaApp,
    run_id: str,
    filter: Annotated[str | None, Query(max_length=_FILTER_QUERY_MAX, description=_FILTER_HELP)] = None,
    sort: Annotated[str | None, Query(max_length=64)] = None,
    descending: bool = False,
    columns: Annotated[
        str | None, Query(max_length=2048, description="Comma-separated column names (default: all, in order)")
    ] = None,
) -> StreamingResponse:
    """The rows matching ``filter`` streamed as CSV; ``X-BIA-Rows`` and ``X-BIA-Filter`` echo the result."""
    export = bia.export_measurements(run_id, filter=filter, sort=sort, descending=descending, columns=_columns(columns))
    headers = {
        "Content-Disposition": f'attachment; filename="{export.file_name}"',
        "Cache-Control": "no-store",
        "X-BIA-Rows": str(export.rows),
    }
    if export.filter is not None:
        headers["X-BIA-Filter"] = export.filter
    return StreamingResponse(export.chunks, media_type="text/csv; charset=utf-8", headers=headers)


@router.get("/api/runs/{run_id}/filters", response_model=SavedFilters, tags=["runs"])
def saved_filters(bia: BiaApp, run_id: str) -> SavedFilters:
    return bia.saved_filters(run_id)


@router.put("/api/runs/{run_id}/filters/{name}", response_model=SavedFilters, tags=["runs"])
def save_filter(
    bia: BiaApp, run_id: str, name: Annotated[str, PathParam(max_length=200)], body: SaveFilterRequest
) -> SavedFilters:
    """Create or replace a named filter of the run (stored canonical); returns every saved filter."""
    return bia.save_filter(run_id, name, body.filter)


@router.delete("/api/runs/{run_id}/filters/{name}", response_model=SavedFilters, tags=["runs"])
def delete_filter(bia: BiaApp, run_id: str, name: Annotated[str, PathParam(max_length=200)]) -> SavedFilters:
    """Remove a named filter (idempotent); returns every saved filter."""
    return bia.delete_filter(run_id, name)


@router.get("/api/runs/{run_id}/objects/{label}", response_model=ObjectDetail, tags=["runs"])
def object_detail(bia: BiaApp, run_id: str, label: Annotated[int, PathParam(ge=1)]) -> ObjectDetail:
    return bia.object_detail(run_id, label)


@router.get("/api/runs/{run_id}/label-at", response_model=LabelAt, tags=["runs"])
def label_at(
    bia: BiaApp,
    run_id: str,
    x: Annotated[float, Query(allow_inf_nan=False, description="Level-0 pixel x")],
    y: Annotated[float, Query(allow_inf_nan=False, description="Level-0 pixel y")],
) -> LabelAt:
    return LabelAt(label=bia.label_at(run_id, x, y))


@router.get("/api/runs/{run_id}/qc", response_model=list[QcFinding], tags=["runs"])
def qc_findings(bia: BiaApp, run_id: str) -> list[QcFinding]:
    return bia.qc_findings(run_id)


@router.get("/api/runs/{run_id}/qc/{index}/thumbnail", response_class=Response, responses=_PNG, tags=["runs"])
def qc_thumbnail(bia: BiaApp, run_id: str, index: Annotated[int, PathParam(ge=0)]) -> Response:
    """Crop of QC finding ``index`` (position in ``/qc``) with its labels outlined, 96 × 96 px."""
    return _png(bia.qc_thumbnail(run_id, index), LABEL_TILE_CACHE)


@router.get("/api/runs/{run_id}/plane.png", response_class=Response, responses=_PNG, tags=["runs"])
def plane_png(bia: BiaApp, run_id: str) -> Response:
    """The run's analysis plane in grey at analysis resolution (the Studio's segmentation workbench)."""
    return _png(bia.plane_png(run_id), LABEL_TILE_CACHE)


@router.get(
    "/api/runs/{run_id}/labels.npy",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "Label image, NumPy .npy"}},
    tags=["runs"],
)
def labels_npy(bia: BiaApp, run_id: str) -> Response:
    """The run's labels as ``.npy`` (uint16 or uint32, little-endian) for the Studio label editor."""
    return Response(
        content=bia.labels_npy(run_id),
        media_type="application/octet-stream",
        headers={
            "Cache-Control": LABEL_TILE_CACHE,
            "Content-Disposition": f'attachment; filename="{run_id}_labels.npy"',
        },
    )


@router.get("/api/runs/{run_id}/label-tile", response_class=Response, responses=_PNG, tags=["runs"])
def label_tile(
    bia: BiaApp,
    run_id: str,
    scale: Annotated[int, Query(ge=1, description="Level-0 pixels per tile pixel (power of two)")],
    x: Annotated[int, Query(ge=0)],
    y: Annotated[int, Query(ge=0)],
    mode: LabelTileMode = "fill",
    highlight: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    content = bia.label_tile(run_id, scale=scale, tx=x, ty=y, mode=mode, highlight=highlight)
    return _png(content, LABEL_TILE_CACHE)


@router.get(
    "/api/runs/{run_id}/artifacts/{name}",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "Artifact file download"}},
    tags=["runs"],
)
def artifact(bia: BiaApp, run_id: str, name: str) -> Response:
    """A run artifact; the directory artifact ``labels.ome.zarr`` arrives as ``labels.ome.zarr.zip``."""
    path = bia.artifact_path(run_id, name)
    if path.is_dir():
        return Response(
            bia.artifact_archive(run_id, name),
            media_type="application/zip",
            headers={
                "Cache-Control": ARTIFACT_CACHE,
                "Content-Disposition": f'attachment; filename="{name}.zip"',
            },
        )
    info = bia.get_run(run_id).artifact(name)
    media_type = info.media_type if info is not None else "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=name, headers={"Cache-Control": ARTIFACT_CACHE})


_LABEL_FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "description": "Edited label file bytes (OME-TIFF, TIFF, 16-bit PNG or .npy), at most "
        "BIA_MAX_LABELS_UPLOAD_BYTES (default 160 MiB)",
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.post(
    "/api/runs/{run_id}/import-labels",
    status_code=201,
    response_model=RunManifest,
    tags=["runs"],
    openapi_extra=_LABEL_FILE_BODY,
)
async def import_labels(
    request: Request,
    bia: BiaApp,
    run_id: str,
    filename: Annotated[str, Query(min_length=1, max_length=255, description="File name; its suffix sets the format")],
    edits: Annotated[
        str | None,
        Query(
            max_length=256,
            description='Editor operation counts as JSON, e.g. {"merge":1,"split":0,"paint":0,"erase":0}',
        ),
    ] = None,
    x_bia_client: ClientHeader = None,
) -> RunManifest:
    """Store edited labels of ``run_id`` as a re-measured ``manual-edit`` child run (controls C9 and J6)."""
    summary = _edit_summary(edits)
    limit: int = bia.settings.max_labels_upload_bytes
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise label_file_too_large(None, limit)
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise label_file_too_large(None, limit)
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The request body holds no label file.", field="file")
    return await run_in_threadpool(bia.import_labels, run_id, data, filename, client_label(x_bia_client), summary)


def _edit_summary(text: str | None) -> EditSummary | None:
    if text is None or not text.strip():
        return None
    try:
        return EditSummary.model_validate_json(text)
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        where = ".".join(str(p) for p in first["loc"])
        detail = f"{where}: {first['msg']}" if where else first["msg"]
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"edits: {detail}", field="edits") from None


@router.post("/api/runs/{run_id}/open-in-napari", status_code=202, response_model=NapariLaunch, tags=["runs"])
def open_in_napari(bia: BiaApp, run_id: str) -> NapariLaunch:
    """Launch napari on the server machine with the run's layers (control C11; loopback-bound servers only)."""
    return bia.open_in_napari(run_id)


@router.post("/api/runs/{run_id}/reproduce", status_code=202, response_model=JobInfo, tags=["runs"])
def reproduce(bia: BiaApp, run_id: str, x_bia_client: ClientHeader = None) -> JobInfo:
    return bia.reproduce(run_id, client=client_label(x_bia_client))


@router.get("/api/runs/{run_id}/reproduce-report", response_model=ReproduceReport, tags=["runs"])
def reproduce_report(
    bia: BiaApp, run_id: str, new_run: Annotated[str, Query(min_length=1, max_length=64)]
) -> ReproduceReport:
    return bia.reproduce_report(run_id, new_run)


@router.get("/api/runs/{run_id}/lineage", response_model=Lineage, tags=["runs"])
def lineage(bia: BiaApp, run_id: str) -> Lineage:
    return bia.lineage(run_id)


# ------------------------------------------------------------------ evaluation and tracking


@router.get("/api/ground-truth", response_model=list[GroundTruthInfo], tags=["evaluation"])
def ground_truth(bia: BiaApp) -> list[GroundTruthInfo]:
    return bia.ground_truth_sets()


@router.get("/api/evaluations", response_model=list[EvalSummary], tags=["evaluation"])
def list_evaluations(bia: BiaApp) -> list[EvalSummary]:
    return bia.list_evaluations()


@router.post("/api/evaluations", status_code=201, response_model=EvalReport, tags=["evaluation"])
def evaluate(bia: BiaApp, body: EvaluateRequest, x_bia_client: ClientHeader = None) -> EvalReport:
    return bia.evaluate(body, client=client_label(x_bia_client))


@router.get("/api/evaluations/{eval_id}", response_model=EvalReport, tags=["evaluation"])
def get_evaluation(bia: BiaApp, eval_id: str) -> EvalReport:
    return bia.get_evaluation(eval_id)


@router.get(
    "/api/evaluations/{eval_id}/artifacts/{name}",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "Evaluation artifact download"}},
    tags=["evaluation"],
)
def evaluation_artifact(bia: BiaApp, eval_id: str, name: str) -> FileResponse:
    path = bia.evaluation_artifact_path(eval_id, name)
    media = {".json": "application/json", ".csv": "text/csv", ".png": "image/png"}.get(
        path.suffix, "application/octet-stream"
    )
    # The evaluation ID in the file name keeps downloads of different evaluations apart.
    return FileResponse(path, media_type=media, filename=f"{eval_id}_{name}", headers={"Cache-Control": ARTIFACT_CACHE})


@router.get("/api/tracking", response_model=TrackingStatus, tags=["evaluation"])
def tracking(bia: BiaApp, limit: Annotated[int, Query(ge=1, le=200)] = 20) -> TrackingStatus:
    return bia.tracking_status(limit=limit)


# ------------------------------------------------------------------ experiments (task_0014)

_EXPERIMENT_MEDIA = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".csv": "text/csv; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".html": "text/html; charset=utf-8",
    ".pdf": "application/pdf",
}


@router.get("/api/experiments", response_model=list[ExperimentSummary], tags=["experiments"])
def list_experiments(bia: BiaApp) -> list[ExperimentSummary]:
    return bia.list_experiments()


@router.post("/api/quick/detect", response_model=DetectionReport, tags=["quick analysis"])
def detect_folder(bia: BiaApp, body: DetectFolderRequest, response: Response) -> DetectionReport:
    """Preview supported files and microscope metadata before submitting analysis."""
    report, digest = bia.preview_quick_detection(body.folder)
    response.headers["X-BIA-Detection-Digest"] = digest
    return report


@router.post("/api/quick/locate", response_model=LocatedFolder, tags=["quick analysis"])
async def locate_quick_folder(bia: BiaApp, request: Request) -> LocatedFolder:
    """Find the data-root folder whose name and file listing equal a folder dropped in the browser.

    The body (`LocateFolderRequest`) carries only the folder name and relative file names and
    sizes; it is limited to 2 MiB and 5000 files. Nothing outside the data root is listed.
    """
    limit = LOCATE_MAX_BODY_BYTES
    declared = request.headers.get("content-length")
    too_large = BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"The folder listing is larger than {limit // (1024 * 1024)} MiB.",
        field="files",
        recovery="Drop a smaller folder or choose it in the server folder browser.",
    )
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise too_large
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise too_large
        chunks.append(chunk)
    try:
        body = LocateFolderRequest.model_validate_json(b"".join(chunks))
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        where = ".".join(str(p) for p in first["loc"])
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"{where}: {first['msg']}", field="files") from None
    return await run_in_threadpool(bia.locate_quick_folder, body)


@router.get("/api/quick/presets", response_model=list[QuickPreset], tags=["quick analysis"])
def quick_presets(bia: BiaApp) -> list[QuickPreset]:
    """The versioned analysis presets (`bia.preset/1`) Home and `bia quick` share."""
    return bia.quick_presets()


@router.get("/api/quick/estimate", response_model=RunEstimate, tags=["quick analysis"])
def quick_estimate(
    bia: BiaApp,
    fields: Annotated[int, Query(ge=1, le=BATCH_MAX_ITEMS)],
    area_px: Annotated[int, Query(ge=1, le=1 << 40)],
) -> RunEstimate:
    """Compute time of `fields` fields of `area_px` pixels from earlier comparable runs (as `bia quick --dry-run`)."""
    return bia.quick_estimate(fields, area_px)


@router.get("/api/quick/examples", response_model=list[QuickExample], tags=["quick analysis"])
def quick_examples(bia: BiaApp) -> list[QuickExample]:
    """The Home example projects with their folder, download size, licence and preparation."""
    return bia.quick_examples()


@router.post(
    "/api/quick/examples/{example_id}/prepare", status_code=202, response_model=QuickExample, tags=["quick analysis"]
)
def prepare_quick_example(bia: BiaApp, example_id: Annotated[str, PathParam(max_length=40)]) -> QuickExample:
    """Write the synthetic example, or start the BBBC013 download; poll `GET /api/quick/examples`."""
    return bia.prepare_quick_example(example_id)


@router.post("/api/quick/examples/{example_id}/cancel", response_model=QuickExample, tags=["quick analysis"])
def cancel_quick_example(bia: BiaApp, example_id: Annotated[str, PathParam(max_length=40)]) -> QuickExample:
    return bia.cancel_quick_example(example_id)


@router.get("/api/quick/folders", response_model=QuickFolderPage, tags=["quick analysis"])
def browse_quick_folders(
    bia: BiaApp, folder: Annotated[str, Query(min_length=1, max_length=1024)] = "."
) -> QuickFolderPage:
    return bia.browse_quick_folders(folder)


@router.post("/api/quick/confirm", status_code=201, response_model=Experiment, tags=["quick analysis"])
def confirm_quick_detection(bia: BiaApp, body: ConfirmQuickDetection, x_bia_client: ClientHeader = None) -> Experiment:
    return bia.confirm_quick_detection(body, client=client_label(x_bia_client))


@router.post("/api/quick/{experiment_id}/trial", status_code=202, response_model=BatchInfo, tags=["quick analysis"])
def start_quick_trial(
    bia: BiaApp, experiment_id: str, body: QuickTrialRequest, x_bia_client: ClientHeader = None
) -> BatchInfo:
    return bia.start_quick_trial(experiment_id, body, client=client_label(x_bia_client))


@router.post("/api/experiments", status_code=201, response_model=Experiment, tags=["experiments"])
def create_experiment(bia: BiaApp, body: CreateExperimentRequest, x_bia_client: ClientHeader = None) -> Experiment:
    return bia.create_experiment(body, client=client_label(x_bia_client))


@router.get("/api/experiments/{experiment_id}/watch", response_model=WatchFolderStatus, tags=["quick analysis"])
def watch_status(bia: BiaApp, experiment_id: str) -> WatchFolderStatus:
    return bia.watch_folder(experiment_id)


@router.put("/api/experiments/{experiment_id}/watch", response_model=WatchFolderStatus, tags=["quick analysis"])
def start_folder_watch(bia: BiaApp, experiment_id: str, body: WatchFolderRequest) -> WatchFolderStatus:
    return bia.watch_folder(experiment_id, body)


@router.delete("/api/experiments/{experiment_id}/watch", response_model=WatchFolderStatus, tags=["quick analysis"])
def stop_folder_watch(bia: BiaApp, experiment_id: str) -> WatchFolderStatus:
    return bia.watch_folder(experiment_id, stop=True)


@router.get("/api/experiments/{experiment_id}", response_model=Experiment, tags=["experiments"])
def get_experiment(
    bia: BiaApp,
    experiment_id: str,
    revision: Annotated[int | None, Query(ge=1, description="An earlier revision; the current one when absent")] = None,
) -> Experiment:
    return bia.get_experiment(experiment_id, revision)


@router.post("/api/experiments/{experiment_id}/edit", response_model=Experiment, tags=["experiments"])
def edit_experiment(
    bia: BiaApp, experiment_id: str, body: ExperimentEdit, x_bia_client: ClientHeader = None
) -> Experiment:
    """Apply ops atomically; a stale ``expected_revision`` answers 409 ``REVISION_CONFLICT``."""
    return bia.edit_experiment(experiment_id, body, client=client_label(x_bia_client))


@router.get(
    "/api/experiments/{experiment_id}/layout.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "Plate layout CSV"}},
    tags=["experiments"],
)
def experiment_layout_csv(bia: BiaApp, experiment_id: str) -> Response:
    return Response(
        content=bia.experiment_layout_csv(experiment_id).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{experiment_id}_layout.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/api/experiments/{experiment_id}/import-preview", response_model=PlateImportPreview, tags=["experiments"])
def preview_plate_import(bia: BiaApp, experiment_id: str, body: PlateImportRequest) -> PlateImportPreview:
    """Propose wells for a folder (vendor metadata, then file names); confirm with a ``set_images`` edit."""
    return bia.preview_plate_import(experiment_id, body.folder, body.pattern)


@router.post(
    "/api/experiments/{experiment_id}/analyze", status_code=202, response_model=BatchInfo, tags=["experiments"]
)
def analyze_experiment(
    bia: BiaApp, experiment_id: str, body: AnalyzeExperimentRequest, x_bia_client: ClientHeader = None
) -> BatchInfo:
    return bia.analyze_experiment(experiment_id, body, client=client_label(x_bia_client))


@router.get("/api/experiments/{experiment_id}/wells", response_model=WellTable, tags=["experiments"])
def experiment_wells(bia: BiaApp, experiment_id: str) -> WellTable:
    return bia.experiment_wells(experiment_id)


@router.get("/api/experiments/{experiment_id}/stats", response_model=StatsResult, tags=["experiments"])
def experiment_stats(
    bia: BiaApp,
    experiment_id: str,
    metric: StatsMetric | None = None,
    test_family: TestFamily = "kruskal_dunn",
) -> StatsResult:
    return bia.experiment_stats(experiment_id, metric, test_family)


@router.get(
    "/api/experiments/{experiment_id}/files/{key}/{name}",
    response_class=FileResponse,
    responses={
        200: {
            "content": {"image/svg+xml": {}, "image/png": {}, "text/csv": {}, "text/html": {}, "application/pdf": {}},
            "description": "Figure or export",
        }
    },
    tags=["experiments"],
)
def experiment_file(bia: BiaApp, experiment_id: str, key: str, name: str, download: bool = False) -> FileResponse:
    path = bia.experiment_file(experiment_id, key, name)
    media = _EXPERIMENT_MEDIA.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(
        path,
        media_type=media,
        filename=f"{experiment_id}_{name}" if download or path.suffix == ".html" else None,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": ARTIFACT_CACHE},
    )


@router.get("/api/fixtures/f5", response_model=PlateFixtureInfo, tags=["experiments"])
def plate_fixture(bia: BiaApp) -> PlateFixtureInfo:
    """State of fixture F5; fetch it with ``bia fixtures fetch f5``."""
    return bia.plate_fixture()


# ------------------------------------------------------------------ training, model registry, classifier


@router.get("/api/training/set", response_model=TrainingSet, tags=["training"])
def training_set(
    bia: BiaApp, project: Annotated[str | None, Query(max_length=200, description="Data-root folder")] = None
) -> TrainingSet:
    """Corrections saved in the Segmentation tab, split by image with the fixed seed."""
    return bia.training_set(project)


@router.post("/api/training/plan", response_model=TrainingPlan, tags=["training"])
def plan_training(bia: BiaApp, body: TrainingRequest) -> TrainingPlan:
    """The split, base model and job plan of a training run, without starting it."""
    return bia.plan_training(body)


@router.post("/api/training", status_code=202, response_model=TrainingJob, tags=["training"])
def start_training(bia: BiaApp, body: TrainingRequest, x_bia_client: ClientHeader = None) -> TrainingJob:
    """Teach the model: fine-tune the production model on the training set in a worker process."""
    return bia.start_training(body, client=client_label(x_bia_client))


@router.get("/api/training", response_model=list[TrainingJob], tags=["training"])
def list_training(bia: BiaApp, limit: Annotated[int, Query(ge=1, le=200)] = 20) -> list[TrainingJob]:
    return bia.list_training(limit)


@router.get("/api/training/{training_id}", response_model=TrainingJob, tags=["training"])
def training_job(bia: BiaApp, training_id: str) -> TrainingJob:
    return bia.training(training_id)


@router.post("/api/training/{training_id}/{action}", response_model=TrainingJob, tags=["training"])
def training_control(bia: BiaApp, training_id: str, action: Literal["pause", "resume", "stop"]) -> TrainingJob:
    """Pause, resume or stop at the next batch; stop keeps the checkpoint as a stopped candidate."""
    return bia.training_control(training_id, action)


@router.get("/api/training/{training_id}/wait", response_model=TrainingJob, tags=["training"])
async def wait_training(
    request: Request,
    bia: BiaApp,
    training_id: str,
    timeout_s: Annotated[float, Query(ge=0, le=30, allow_inf_nan=False)] = 30.0,
) -> TrainingJob:
    limiter = _wait_limiter(request)
    if limiter.available_tokens < 1:
        return await run_in_threadpool(bia.training, training_id)
    return await anyio.to_thread.run_sync(functools.partial(bia.wait_training, training_id, timeout_s), limiter=limiter)


@router.get("/api/active-learning", response_model=ActiveLearningPage, tags=["training"])
def active_learning(
    bia: BiaApp,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
    project: Annotated[str | None, Query(max_length=200, description="Data-root folder")] = None,
) -> ActiveLearningPage:
    """Uncorrected Cellpose runs ranked by uncertainty, with reasons."""
    return bia.active_learning(limit=limit, project=project)


@router.get("/api/models", response_model=ModelsPage, tags=["models"])
def models(bia: BiaApp) -> ModelsPage:
    """Model registry: revision, production version, versions and the newest training job."""
    return bia.models()


@router.get("/api/models/registry", response_model=RegistryState, tags=["models"])
def registry_state(bia: BiaApp) -> RegistryState:
    """``bia.registry/1``: the revisioned registry with its change history."""
    return bia.registry_state()


@router.post("/api/models/status", response_model=RegistryState, tags=["models"])
def set_model_status(bia: BiaApp, body: ModelStatusRequest, x_bia_client: ClientHeader = None) -> RegistryState:
    """Promote, reject or roll back on the revision the caller saw (409 REVISION_CONFLICT when stale)."""
    return bia.set_model_status(body, client=client_label(x_bia_client))


@router.post("/api/models/auto-train", response_model=RegistryState, tags=["models"])
def set_auto_train(bia: BiaApp, body: AutoTrainRequest, x_bia_client: ClientHeader = None) -> RegistryState:
    """Start training automatically after N new corrections (null turns it off)."""
    return bia.set_auto_train(body, client=client_label(x_bia_client))


@router.get("/api/models/{version}", response_model=ModelVersion, tags=["models"])
def model_version(bia: BiaApp, version: str) -> ModelVersion:
    """``bia.model/1``: lineage, metrics, per-image deltas and gate of one version."""
    return bia.model_version(version)


@router.post("/api/models/{version}/export", response_model=ModelExportInfo, tags=["models"])
def export_model(bia: BiaApp, version: str) -> ModelExportInfo:
    """Export a trained version as a bioimage.io package, validated and self-tested."""
    return bia.export_model(version)


@router.get(
    "/api/models/{version}/package",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}, "description": "bioimage.io package"}},
    tags=["models"],
)
def model_package(bia: BiaApp, version: str) -> FileResponse:
    path = bia.model_package_path(version)
    return FileResponse(path, media_type="application/zip", filename=f"bioimage-agent-cellpose-{version}.zip")


@router.get("/api/classifiers", response_model=list[ClassifierVersion], tags=["classifier"])
def classifiers(bia: BiaApp) -> list[ClassifierVersion]:
    return bia.classifiers()


@router.post("/api/classifiers", status_code=201, response_model=ClassifierVersion, tags=["classifier"])
def train_classifier(bia: BiaApp, body: ClassifierTrainRequest, x_bia_client: ClientHeader = None) -> ClassifierVersion:
    """Train an object classifier from at least 5 example objects per class (skops file)."""
    return bia.train_classifier(body, client=client_label(x_bia_client))


@router.get("/api/classifiers/{classifier_id}", response_model=ClassifierVersion, tags=["classifier"])
def classifier_version(bia: BiaApp, classifier_id: str) -> ClassifierVersion:
    return bia.classifier_version(classifier_id)


@router.post("/api/classifiers/apply", response_model=ClassifierApplyResult, tags=["classifier"])
def apply_classifier(
    bia: BiaApp, body: ClassifierApplyRequest, x_bia_client: ClientHeader = None
) -> ClassifierApplyResult:
    """Classify every object of the runs; adds the class column to their measurements."""
    return bia.apply_classifier(body, client=client_label(x_bia_client))


@router.get("/api/class-fractions", response_model=list[ClassFractions], tags=["classifier"])
def class_fractions(
    bia: BiaApp, run_ids: Annotated[list[str], Query(min_length=1, max_length=500)]
) -> list[ClassFractions]:
    """Class counts and fractions of the newest classifier applied to each run (Experiment tab)."""
    return bia.class_fractions(run_ids)


# ------------------------------------------------------------------ MCP traffic


@router.get("/api/mcp/calls", response_model=list[McpCallRecord], tags=["mcp"])
def mcp_calls(bia: BiaApp, limit: Annotated[int, Query(ge=1, le=1000)] = 100) -> list[McpCallRecord]:
    return bia.mcp_calls(limit=limit)


@router.get("/api/mcp/clients", response_model=list[McpClientInfo], tags=["mcp"])
def mcp_clients(bia: BiaApp) -> list[McpClientInfo]:
    return bia.mcp_clients()


# ------------------------------------------------------------------ deploy & CI (task_0008)


@router.get("/api/deploy", response_model=DeployInfo, tags=["deploy"])
def deploy_info(bia: BiaApp) -> DeployInfo:
    return bia.deploy_info()


@router.get("/api/telemetry", response_model=Telemetry, tags=["deploy"])
def telemetry(
    bia: BiaApp, window_s: Annotated[int, Query(description="Window in seconds: 300, 900 or 3600")] = 900
) -> Telemetry:
    return bia.telemetry(window_s=window_s)


@router.get("/api/store/usage", response_model=StoreUsage, tags=["deploy"])
def store_usage(bia: BiaApp) -> StoreUsage:
    return bia.store_usage()


@router.post("/api/runs/prune", response_model=PruneReport, tags=["runs"])
def prune_runs(bia: BiaApp, body: PruneRequest) -> PruneReport:
    """Delete runs older than ``older_than_days``; ``dry_run`` (default true) only lists them."""
    return bia.prune_runs(body)


@router.get("/api/logs", response_model=LogPage, tags=["deploy"])
def logs(
    limit: Annotated[int, Query(ge=1, le=LOG_BUFFER_RECORDS)] = 200,
    level: Annotated[LogLevelName, Query(description="Lowest level returned")] = "INFO",
) -> LogPage:
    return recent_logs(limit=limit, min_level=level)


@router.get("/api/ci", response_model=CiStatus, tags=["deploy"])
def ci_status(bia: BiaApp, refresh: bool = False) -> CiStatus:
    return bia.ci_status(refresh=refresh)
