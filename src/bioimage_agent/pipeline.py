"""Segmentation pipeline: the six stages of one run, executed in the compute worker thread.

``fetch`` (resolve the source, read the plane, SHA-256 of the raw plane bytes)
→ ``normalize`` (float32 ``(x - p_low) / (p_high - p_low)``, not clipped)
→ ``segment`` → ``postprocess`` (drop objects below ``min_size_px``, relabel
1..N) → ``measure`` → ``write`` (labels, CSV, overlay, run log, manifest,
commit). ``CancelToken.raise_if_cancelled()`` runs between stages. A run of a
local OME-Zarr input also writes ``labels.ome.zarr`` (the analysed plane with a
``labels/`` group, :func:`write_ome_zarr_export`) inside its run directory: the
source under the data root is never modified.

Failure policy:

* A failure in ``fetch`` fails the job without writing a run: a manifest pins
  its input by array SHA-256, which does not exist until the plane was read.
* A later failure commits a run with ``status: failed``, the error and
  ``run.log.jsonl`` only.
* Cancellation commits nothing; the partial directory is removed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
import pandas as pd
from pydantic_core import to_jsonable_python

from . import labels_io, measure
from .domain.errors import BiaError, ErrorCode, ErrorPayload
from .domain.ports import CancelToken, ImageSource, SegmentationEngine
from .domain.types import (
    ArtifactInfo,
    EngineRecord,
    EnvironmentRecord,
    ImageMetadata,
    InputRecord,
    LevelInfo,
    PixelSize,
    PlaneSelection,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
    Stage,
    StageTiming,
    TileProgress,
)
from .settings import Settings

logger = logging.getLogger(__name__)

MAX_OBJECTS = 50_000
OVERLAY_MAX_SIDE = 1024

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
_LOG_LEVELS: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}


# --------------------------------------------------------------------------- collaborator ports


class PipelineTask(Protocol):
    """The job being executed (``jobs.JobContext`` satisfies it)."""

    @property
    def run_id(self) -> str: ...

    @property
    def request(self) -> SegmentRequest: ...

    @property
    def client(self) -> str | None: ...

    @property
    def cancel(self) -> CancelToken: ...

    def report(self, stage: Stage, fraction: float = 0.0) -> None: ...

    def record_timing(self, timing: StageTiming) -> None:
        """A stage finished; the same record goes into the run manifest's ``timings``."""
        ...

    def report_tiles(self, tiles: TileProgress) -> None: ...


class RunDraftPort(Protocol):
    """Paths of a run being written (``store.RunDraft`` satisfies it)."""

    @property
    def labels_path(self) -> Path: ...

    @property
    def measurements_path(self) -> Path: ...

    @property
    def overlay_path(self) -> Path: ...

    @property
    def log_path(self) -> Path: ...

    @property
    def ome_zarr_path(self) -> Path: ...

    def artifacts(self) -> list[ArtifactInfo]: ...


class RunWriter(Protocol):
    """Partial-write-then-commit run storage (``store.FsRunStore`` satisfies it)."""

    def begin(self, run_id: str) -> RunDraftPort: ...

    def commit(self, run_id: str, manifest: RunManifest) -> RunManifest: ...

    def discard(self, run_id: str) -> None: ...


class OverlayRenderer(Protocol):
    """``render.render_overlay``."""

    def __call__(
        self, plane: np.ndarray, labels: np.ndarray, *, low_pct: float = ..., high_pct: float = ..., max_side: int = ...
    ) -> bytes: ...


SourceOpener = Callable[[str], AbstractContextManager[ImageSource]]


# --------------------------------------------------------------------------- pure helpers


@dataclass(frozen=True)
class ResolvedPlane:
    """A plane selection validated against image metadata, with ``z=None`` resolved."""

    t: int
    c: int
    z: int | Literal["max"]
    level: int
    level_info: LevelInfo

    def selection(self) -> PlaneSelection:
        return PlaneSelection(t=self.t, c=self.c, z=self.z, level=self.level)


def _out_of_range(field: str, value: object, upper: int) -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"{field.split('.')[-1]}={value} is outside the image (valid 0..{upper - 1}).",
        field=field,
        recovery=f"Use a value between 0 and {upper - 1}; inspect_image lists the image dimensions.",
    )


def level_info(meta: ImageMetadata, level: int) -> LevelInfo:
    found = next((info for info in meta.levels if info.level == level), None)
    if found is None:
        raise _out_of_range("plane.level", level, max(len(meta.levels), 1))
    return found


def resolve_plane(meta: ImageMetadata, plane: PlaneSelection) -> ResolvedPlane:
    """Validate ``plane`` against ``meta``; ``z=None`` becomes the middle plane of the level."""
    info = level_info(meta, plane.level)
    if plane.t >= meta.size_t:
        raise _out_of_range("plane.t", plane.t, meta.size_t)
    if plane.c >= meta.size_c:
        raise _out_of_range("plane.c", plane.c, meta.size_c)
    z: int | Literal["max"]
    if plane.z is None:
        z = info.size_z // 2
    elif plane.z == "max":
        z = "max"
    else:
        if plane.z >= info.size_z:
            raise _out_of_range("plane.z", plane.z, info.size_z)
        z = plane.z
    return ResolvedPlane(t=plane.t, c=plane.c, z=z, level=plane.level, level_info=info)


def _fits(info: LevelInfo, settings: Settings) -> bool:
    return (
        max(info.size_x, info.size_y) <= settings.max_plane_side
        and info.size_x * info.size_y * 4 <= settings.max_plane_bytes
    )


def check_plane_size(meta: ImageMetadata, level: int, settings: Settings) -> None:
    """``INPUT_TOO_LARGE`` (field ``plane.level``) when the level exceeds the analysis limits."""
    info = level_info(meta, level)
    if _fits(info, settings):
        return
    smaller = next(
        (i.level for i in sorted(meta.levels, key=lambda i: i.level) if i.level > level and _fits(i, settings)), None
    )
    recovery = (
        f"Use level={smaller} or a coarser level."
        if smaller is not None
        else "No pyramid level of this image fits; crop or downsample the image first."
    )
    raise BiaError(
        ErrorCode.INPUT_TOO_LARGE,
        f"Level {level} is {info.size_x} × {info.size_y} px; the analysis limit is "
        f"{settings.max_plane_side} px per side and {settings.max_plane_bytes // (1024 * 1024)} MiB as float32.",
        field="plane.level",
        recovery=recovery,
    )


def analysis_pixel_size(meta: ImageMetadata, level: int) -> PixelSize | None:
    """Physical size of one analysis pixel: level-0 pixel size × the level downsample."""
    if meta.pixel_size is None:
        return None
    downsample = level_info(meta, level).downsample
    return PixelSize(x=meta.pixel_size.x * downsample, y=meta.pixel_size.y * downsample, z=meta.pixel_size.z)


def plane_sha256(plane: np.ndarray) -> str:
    """SHA-256 of the plane's C-order little-endian bytes."""
    little = np.ascontiguousarray(plane, dtype=plane.dtype.newbyteorder("<"))
    return hashlib.sha256(memoryview(little).cast("B")).hexdigest()


def normalize_plane(plane: np.ndarray, low_pct: float, high_pct: float) -> tuple[np.ndarray, float, float, int]:
    """Return ``(normalised float32, p_low, p_high, non-finite pixel count)``.

    ``(x - p_low) / (p_high - p_low)`` without clipping; percentiles over the
    finite pixels. A flat plane (``p_high <= p_low``) only subtracts ``p_low``.
    Non-finite input pixels become 0.
    """
    image = np.array(plane, dtype=np.float32, copy=True)
    finite = np.isfinite(image)
    nonfinite = int(image.size - np.count_nonzero(finite))
    values = image[finite] if nonfinite else image
    if values.size == 0:
        return np.zeros_like(image), 0.0, 0.0, nonfinite
    p_low, p_high = (float(v) for v in np.percentile(values, [low_pct, high_pct]))
    scale = p_high - p_low if p_high > p_low else 1.0
    image -= np.float32(p_low)
    image /= np.float32(scale)
    if nonfinite:
        image[~finite] = 0.0
    return image, p_low, p_high, nonfinite


def postprocess_labels(labels: np.ndarray, min_size_px: int) -> tuple[np.ndarray, int]:
    """Remove objects with fewer than ``min_size_px`` pixels and relabel 1..N in label order.

    Returns ``(labels in uint16 or uint32, removed object count)``.
    """
    source = np.asarray(labels)
    if source.dtype.kind == "b":
        source = source.astype(np.uint8)
    if source.size == 0 or int(source.max()) == 0:
        return np.zeros(source.shape, dtype=np.uint16), 0
    values = source  # indexed in its own integer dtype: no int64 copy of a large plane
    top = int(values.max())
    if top <= values.size:
        flat = values.ravel()
        # bincount casts to intp "safely"; uint64 has no safe cast even when its values are small.
        counts = np.bincount(flat.astype(np.int64) if flat.dtype == np.uint64 else flat, minlength=top + 1)
        ids = np.arange(top + 1)
        present = counts > 0
    else:  # sparse, very large label values: avoid a huge bincount
        ids, counts = np.unique(values, return_counts=True)
        present = np.ones(ids.shape, dtype=bool)
    keep = present & (counts >= min_size_px) & (ids != 0)
    removed = int(np.count_nonzero(present & (ids != 0)) - np.count_nonzero(keep))
    kept = int(np.count_nonzero(keep))
    out_dtype = np.uint16 if kept <= np.iinfo(np.uint16).max else np.uint32
    if top <= values.size:
        mapping = np.zeros(top + 1, dtype=out_dtype)
        mapping[keep] = np.arange(1, kept + 1, dtype=out_dtype)
        return mapping[values], removed
    new_ids = np.zeros(ids.shape, dtype=out_dtype)
    new_ids[keep] = np.arange(1, kept + 1, dtype=out_dtype)
    return new_ids[np.searchsorted(ids, values)], removed


def exports_ome_zarr(record: InputRecord) -> bool:
    """True for local OME-Zarr inputs, whose runs carry ``labels.ome.zarr`` (specification, File exchange)."""
    return record.format == "ome-zarr" and record.ref.startswith("file:")


def write_ome_zarr_export(
    draft: RunDraftPort, record: InputRecord, plane: np.ndarray, labels: np.ndarray, engine: EngineRecord | None
) -> None:
    """Write the analysed plane and its labels as ``labels.ome.zarr`` into the draft (NGFF 0.4).

    The display window is the run's normalisation range when the engine recorded one.
    """
    normalization = (engine.effective_params.get("normalization") if engine is not None else None) or {}
    low, high = normalization.get("low_value"), normalization.get("high_value")
    window = (float(low), float(high)) if isinstance(low, int | float) and isinstance(high, int | float) else None
    labels_io.write_ome_zarr(
        draft.ome_zarr_path,
        plane,
        labels,
        record.pixel_size,
        image_name=record.name,
        channel_name=record.channel_name,
        window=window,
    )


def _finite(value: Any) -> Any:
    """JSON-safe copy: non-finite floats become None (JSON has no NaN or Infinity)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite(v) for v in value]
    return value


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class RunLog:
    """``run.log.jsonl`` records (``ts``, ``level``, ``stage``, ``message``, ``extra``), mirrored to logging."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.records: list[dict[str, Any]] = []

    def add(self, level: LogLevel, stage: Stage | None, message: str, **extra: Any) -> None:
        record = {
            "ts": _iso(datetime.now(UTC)),
            "level": level,
            "stage": stage,
            "message": message,
            "extra": _finite(to_jsonable_python(extra, fallback=str)),
        }
        self.records.append(record)
        logger.log(_LOG_LEVELS[level], "%s [%s] %s %s", self.run_id, stage or "-", message, record["extra"] or "")

    def write(self, path: Path) -> None:
        lines = (json.dumps(r, ensure_ascii=False, separators=(",", ":"), allow_nan=False) for r in self.records)
        path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8", newline="\n")


class _StageClock:
    """Announces stage entry and records one timing per stage."""

    def __init__(self, task: PipelineTask) -> None:
        self._task = task
        self.timings: list[StageTiming] = []
        self.stage: Stage | None = None
        self._started = 0.0
        self._open = False

    def enter(self, stage: Stage) -> None:
        self.done()
        self.stage = stage
        self._started = time.perf_counter()
        self._open = True
        self._task.report(stage, 0.0)

    def done(self) -> None:
        if self._open and self.stage is not None:
            seconds = round(time.perf_counter() - self._started, 6)
            timing = StageTiming(stage=self.stage, seconds=seconds)
            self.timings.append(timing)
            self._open = False
            self._task.record_timing(timing)


@dataclass(frozen=True)
class _Fetched:
    plane: np.ndarray
    record: InputRecord
    pixel_size: PixelSize | None


# --------------------------------------------------------------------------- pipeline


class Pipeline:
    """Executes one :class:`PipelineTask`; owned by the compute worker thread."""

    def __init__(
        self,
        settings: Settings,
        *,
        open_source: SourceOpener,
        engines: Mapping[str, SegmentationEngine],
        render_overlay: OverlayRenderer,
        writer: RunWriter,
        environment: Callable[[], EnvironmentRecord],
    ) -> None:
        self._settings = settings
        self._open_source = open_source
        self._engines = engines
        self._render_overlay = render_overlay
        self._writer = writer
        self._environment = environment

    def run(self, task: PipelineTask) -> RunManifest:
        """Run all stages; return the committed manifest (succeeded or failed).

        Raises ``BiaError`` for fetch failures (no run written) and ``CANCELLED``.
        """
        request = task.request
        params = request.params
        log = RunLog(task.run_id)
        clock = _StageClock(task)
        created_at = datetime.now(UTC)
        log.add(
            "INFO", None, "run started", ref=request.ref, plane=request.plane, engine=params.engine, client=task.client
        )
        fetched = self._fetch(task, log, clock)
        engine_record: EngineRecord | None = None
        try:
            task.cancel.raise_if_cancelled()
            clock.enter("normalize")
            image, p_low, p_high, nonfinite = normalize_plane(fetched.plane, params.norm_low, params.norm_high)
            normalization = {
                "low_percentile": params.norm_low,
                "high_percentile": params.norm_high,
                "low_value": p_low,
                "high_value": p_high,
            }
            log.add("INFO", "normalize", "plane normalised", nonfinite_pixels=nonfinite, **normalization)
            clock.done()

            task.cancel.raise_if_cancelled()
            clock.enter("segment")
            raw_labels, engine_record = self._segment(task, image, params, normalization, fetched)
            del image
            log.add(
                "INFO",
                "segment",
                "segmentation finished",
                engine_version=engine_record.version,
                model_id=engine_record.model_id,
                device=engine_record.device,
            )
            clock.done()

            task.cancel.raise_if_cancelled()
            clock.enter("postprocess")
            labels, removed = postprocess_labels(raw_labels, params.min_size_px)
            del raw_labels
            count = int(labels.max()) if labels.size else 0
            log.add(
                "INFO",
                "postprocess",
                "objects filtered",
                objects=count,
                removed_small=removed,
                min_size_px=params.min_size_px,
            )
            if count > MAX_OBJECTS:
                raise BiaError(
                    ErrorCode.INPUT_TOO_LARGE,
                    f"The segmentation found {count} objects; the limit is {MAX_OBJECTS}.",
                    field="params.min_size_px",
                    recovery="Raise min_size_px or diameter_px, or analyse a smaller plane.",
                )
            clock.done()

            task.cancel.raise_if_cancelled()
            clock.enter("measure")
            table = measure.measure(labels, fetched.plane, fetched.pixel_size)
            if len(table) != count:
                log.add("WARNING", "measure", "measurement rows differ from object count", rows=len(table))
            log.add("INFO", "measure", "objects measured", rows=len(table), units=fetched.pixel_size is not None)
            clock.done()

            task.cancel.raise_if_cancelled()
            return self._write_succeeded(task, created_at, fetched, engine_record, labels, table, log, clock)
        except BiaError as exc:
            if exc.code is ErrorCode.CANCELLED:
                clock.done()
                log.add("WARNING", clock.stage, "run cancelled")
                self._writer.discard(task.run_id)
                raise
            error = exc.payload()
            log.add("ERROR", clock.stage, exc.message, code=exc.code.value, field=exc.field)
        except Exception as exc:
            logger.exception("run %s failed in stage %s", task.run_id, clock.stage)
            error = BiaError(
                ErrorCode.INTERNAL, f"The {clock.stage} stage failed: {type(exc).__name__}: {exc}"
            ).payload()
            log.add("ERROR", clock.stage, error.message, code=error.code.value)
        clock.done()
        return self._write_failed(task, created_at, fetched, engine_record, error, log, clock)

    # -- stages -------------------------------------------------------------------

    def _fetch(self, task: PipelineTask, log: RunLog, clock: _StageClock) -> _Fetched:
        request = task.request
        clock.enter("fetch")
        try:
            with self._open_source(request.ref) as source:
                meta = source.metadata()
                resolved = resolve_plane(meta, request.plane)
                check_plane_size(meta, resolved.level, self._settings)
                task.report("fetch", 0.2)
                plane = np.asarray(source.read_plane(resolved.t, resolved.c, resolved.z, resolved.level))
            if plane.ndim != 2 or plane.size == 0 or plane.dtype.kind not in "biuf":
                raise BiaError(
                    ErrorCode.SOURCE_INVALID,
                    f"The source returned a {plane.ndim}-D {plane.dtype} array instead of a 2-D numeric plane.",
                    field="ref",
                )
            height, width = (int(n) for n in plane.shape)
            if (
                max(height, width) > self._settings.max_plane_side
                or height * width * 4 > self._settings.max_plane_bytes
            ):
                raise BiaError(
                    ErrorCode.INPUT_TOO_LARGE,
                    f"The plane is {width} × {height} px, above the analysis limit.",
                    field="plane.level",
                )
            task.report("fetch", 0.8)
            sha = plane_sha256(plane)
            pixel_size = analysis_pixel_size(meta, resolved.level)
            channel = next((ch.name for ch in meta.channels if ch.index == resolved.c), None)
            record = InputRecord(
                ref=meta.ref,
                name=meta.name,
                url=meta.url,
                format=meta.format,
                reader=meta.reader,
                plane=request.plane,
                z_resolved=resolved.z,
                shape=(height, width),
                dtype=str(plane.dtype),
                downsample=resolved.level_info.downsample,
                array_sha256=sha,
                pixel_size=pixel_size,
                channel_name=channel,
                licence=meta.licence,
            )
        except BiaError as exc:
            clock.done()
            log.add("ERROR", "fetch", exc.message, code=exc.code.value, field=exc.field)
            raise
        except Exception as exc:
            clock.done()
            logger.exception("run %s: reading %s failed", task.run_id, request.ref)
            raise BiaError(
                ErrorCode.INTERNAL, f"Reading {request.ref} failed: {type(exc).__name__}: {exc}", field="ref"
            ) from exc
        log.add(
            "INFO",
            "fetch",
            "plane read",
            ref=record.ref,
            z_resolved=record.z_resolved,
            shape=record.shape,
            dtype=record.dtype,
            downsample=record.downsample,
            array_sha256=sha,
            pixel_size=pixel_size.model_dump() if pixel_size else None,
        )
        clock.done()
        return _Fetched(plane=plane, record=record, pixel_size=pixel_size)

    def _segment(
        self,
        task: PipelineTask,
        image: np.ndarray,
        params: SegmentationParams,
        normalization: dict[str, float],
        fetched: _Fetched,
    ) -> tuple[np.ndarray, EngineRecord]:
        engine = self._engines.get(params.engine)
        if engine is None:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"The {params.engine} engine is not available in this server.",
                field="params.engine",
            )
        output = engine.segment(
            image, params, task.cancel, lambda fraction: task.report("segment", fraction), task.report_tiles
        )
        labels = np.asarray(output.labels)
        if labels.shape != fetched.plane.shape or labels.dtype.kind not in "iub":
            raise BiaError(
                ErrorCode.INTERNAL,
                f"The {params.engine} engine returned labels of shape {labels.shape} and dtype {labels.dtype} "
                f"for a plane of shape {fetched.plane.shape}.",
            )
        if labels.size and labels.dtype.kind == "i" and int(labels.min()) < 0:
            raise BiaError(ErrorCode.INTERNAL, f"The {params.engine} engine returned negative labels.")
        effective = dict(output.effective_params)
        effective["normalization"] = normalization
        record = EngineRecord(
            name=params.engine,
            version=output.engine_version,
            model_id=output.model_id,
            model_sha256=output.model_sha256,
            model=output.model,
            model_version=output.model_version,
            device=output.device,
            effective_params=effective,
        )
        return labels, record

    def _write_succeeded(
        self,
        task: PipelineTask,
        created_at: datetime,
        fetched: _Fetched,
        engine_record: EngineRecord,
        labels: np.ndarray,
        table: pd.DataFrame,
        log: RunLog,
        clock: _StageClock,
    ) -> RunManifest:
        params = task.request.params
        clock.enter("write")
        draft = self._writer.begin(task.run_id)
        labels_io.write_labels(draft.labels_path, labels, fetched.pixel_size)
        task.report("write", 0.4)
        measure.write_csv(table, draft.measurements_path)
        task.report("write", 0.6)
        overlay = self._render_overlay(
            fetched.plane, labels, low_pct=params.norm_low, high_pct=params.norm_high, max_side=OVERLAY_MAX_SIDE
        )
        if not isinstance(overlay, bytes | bytearray) or not overlay:
            raise BiaError(ErrorCode.INTERNAL, "The overlay renderer returned no PNG bytes.")
        draft.overlay_path.write_bytes(bytes(overlay))
        if exports_ome_zarr(fetched.record):
            write_ome_zarr_export(draft, fetched.record, fetched.plane, labels, engine_record)
        task.report("write", 0.8)
        clock.done()
        count = int(labels.max()) if labels.size else 0
        log.add("INFO", "write", "artifacts written", objects=count)
        log.write(draft.log_path)
        manifest = self._manifest(
            task, created_at, fetched, engine_record, draft, clock, status="succeeded", object_count=count
        )
        return self._writer.commit(task.run_id, manifest)

    def _write_failed(
        self,
        task: PipelineTask,
        created_at: datetime,
        fetched: _Fetched,
        engine_record: EngineRecord | None,
        error: ErrorPayload,
        log: RunLog,
        clock: _StageClock,
    ) -> RunManifest:
        self._writer.discard(task.run_id)
        draft = self._writer.begin(task.run_id)
        log.write(draft.log_path)
        manifest = self._manifest(
            task, created_at, fetched, engine_record, draft, clock, status="failed", object_count=None, error=error
        )
        return self._writer.commit(task.run_id, manifest)

    def _manifest(
        self,
        task: PipelineTask,
        created_at: datetime,
        fetched: _Fetched,
        engine_record: EngineRecord | None,
        draft: RunDraftPort,
        clock: _StageClock,
        *,
        status: Literal["succeeded", "failed"],
        object_count: int | None,
        error: ErrorPayload | None = None,
    ) -> RunManifest:
        request = task.request
        return RunManifest(
            run_id=task.run_id,
            status=status,
            created_at=created_at,
            finished_at=datetime.now(UTC),
            client=task.client,
            parent_run=request.parent_run,
            edit_source=request.edit_source,
            input=fetched.record,
            params=request.params,
            engine=engine_record,
            environment=self._environment(),
            timings=list(clock.timings),
            object_count=object_count,
            artifacts=draft.artifacts(),
            error=error,
        )
