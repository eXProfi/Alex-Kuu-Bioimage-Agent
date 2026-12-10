"""Composition root and the only owner of domain state.

:func:`build_app` binds settings, the run store, the job manager with its
compute worker, image sources, engines, renderers and the event bus into one
:class:`App`. The REST API, the WebSocket stream, the product MCP server and
the CLI call only :class:`App` methods, so every surface sees the same runs,
jobs and events.

Collaborators from outer modules (sources, render, engines) are keyword
parameters of :func:`build_app` with production defaults resolved there, so
tests and embedders can pass doubles without touching the modules below.
"""

from __future__ import annotations

import errno
import json
import logging
import math
import secrets
import sys
import threading
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Literal, Protocol

import numpy as np
import pandas as pd

from . import __version__, fixtures, labels_io, qc
from .domain.errors import BiaError, ErrorCode
from .domain.ports import CancelToken, ImageSource, PinnedModelProvider, ProgressFn, SegmentationEngine
from .domain.types import (
    MEASUREMENT_COLUMNS,
    ChannelRender,
    ColumnSummary,
    EngineDescriptor,
    Histogram,
    ImageListItem,
    ImageMetadata,
    ImagePage,
    JobInfo,
    LabelTileMode,
    McpCallRecord,
    McpClientInfo,
    MeasurementsPage,
    ModelPullReport,
    ObjectDetail,
    Overview,
    PinnedModelInfo,
    PlaneSelection,
    Point,
    QcFinding,
    ReproduceReport,
    RunManifest,
    RunPage,
    RunSummary,
    SegmentRequest,
    StatusInfo,
)
from .environment import environment_record
from .events import EventBus
from .filters import MeasurementFilter, parse_columns, parse_filter, parse_sort, sort_table
from .jobs import MAX_WAIT_S, JobContext, JobManager, JobOutcome
from .paging import check_digest, decode_cursor, next_cursor, query_digest, read_cursor
from .pipeline import OverlayRenderer, Pipeline, check_plane_size, plane_sha256, resolve_plane
from .settings import Settings
from .store import OVERLAY_NAME, FsRunStore, LruCache, replace_with_retry

logger = logging.getLogger(__name__)

PRODUCT_NAME = "Bioimage Agent Studio"
OVERVIEW_BUDGET_BYTES = 4096
OVERVIEW_RECENT_RUNS = 20
SOURCE_CACHE_SIZE = 8
QC_CACHE_SIZE = 16
QC_CACHE_FINDINGS = 200_000  # findings kept across cached runs
MCP_CALLS_KEPT = 1000
MCP_SESSIONS_KEPT = 256
MAX_FIND_LIMIT = 200
MAX_RUNS_LIMIT = 500
MAX_MEASUREMENTS_LIMIT = 5000
MAX_SUMMARY_COLUMNS = 8
MIN_HISTOGRAM_BINS, MAX_HISTOGRAM_BINS = 2, 4096
DEMO_RELATIVE_PATH = Path("demo") / "f2_synthetic.ome.tif"
DEMO_REF = "file:demo/f2_synthetic.ome.tif"
EXAMPLE_IDR_REF = "idr:6001240"
_KEY_SUMMARY_COLUMNS = ("area_um2", "area_px", "circularity", "mean_intensity")


# --------------------------------------------------------------------------- collaborator ports


SourceResolver = Callable[[str, Settings], ImageSource]


class ImageFinder(Protocol):
    """``sources.find_images``."""

    def __call__(
        self, settings: Settings, *, query: str | None, folder: str | None, offset: int, limit: int
    ) -> tuple[list[ImageListItem], int]: ...


class ImageTileRenderer(Protocol):
    """``render.render_image_tile``."""

    def __call__(
        self, source: ImageSource, *, t: int, z: int, scale: int, tx: int, ty: int, channels: list[ChannelRender]
    ) -> bytes: ...


class LabelTileRenderer(Protocol):
    """``render.render_label_tile``."""

    def __call__(
        self,
        labels: np.ndarray,
        *,
        downsample: float,
        scale: int,
        tx: int,
        ty: int,
        mode: LabelTileMode,
        highlight: int | None,
    ) -> bytes: ...


@dataclass(frozen=True)
class Renderer:
    """The three PNG renderers the App uses (production: the ``render`` module)."""

    image_tile: ImageTileRenderer
    label_tile: LabelTileRenderer
    overlay: OverlayRenderer


def default_renderer() -> Renderer:
    from . import render  # resolved at composition time: render is an outer module

    return Renderer(
        image_tile=render.render_image_tile, label_tile=render.render_label_tile, overlay=render.render_overlay
    )


# --------------------------------------------------------------------------- open sources


@dataclass(eq=False)
class _OpenSource:
    source: ImageSource
    leases: int = 0
    evicted: bool = False


@dataclass
class _SourceCache:
    """LRU of open image sources; an evicted source closes once its last lease ends."""

    resolve: Callable[[str], ImageSource]
    capacity: int = SOURCE_CACHE_SIZE
    _items: OrderedDict[str, _OpenSource] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @contextmanager
    def lease(self, ref: str) -> Iterator[ImageSource]:
        entry = self._acquire(ref)
        try:
            yield entry.source
        finally:
            with self._lock:
                entry.leases -= 1
                close_now = entry.evicted and entry.leases == 0
            if close_now:
                _close_quietly(entry.source)

    def _acquire(self, ref: str) -> _OpenSource:
        with self._lock:
            entry = self._items.get(ref)
            if entry is not None:
                self._items.move_to_end(ref)
                entry.leases += 1
                return entry
        opened = self.resolve(ref)  # outside the lock: may reach the network
        to_close: list[ImageSource] = []
        with self._lock:
            entry = self._items.get(ref)
            if entry is not None:  # opened concurrently by another thread
                to_close.append(opened)
                self._items.move_to_end(ref)
            else:
                entry = _OpenSource(opened)
                self._items[ref] = entry
                while len(self._items) > self.capacity:
                    _, old = self._items.popitem(last=False)
                    old.evicted = True
                    if old.leases == 0:
                        to_close.append(old.source)
            entry.leases += 1
        for source in to_close:
            _close_quietly(source)
        return entry

    def close_all(self) -> None:
        with self._lock:
            entries = list(self._items.values())
            self._items.clear()
            for entry in entries:
                entry.evicted = True
            idle = [e.source for e in entries if e.leases == 0]
        for source in idle:
            _close_quietly(source)


def _close_quietly(source: ImageSource) -> None:
    try:
        source.close()
    except Exception:
        logger.warning("closing image source %s failed", getattr(source, "ref", "?"), exc_info=True)


# --------------------------------------------------------------------------- the App


class App:
    """The application: every interface calls these methods. Thread-safe."""

    settings: Settings
    events: EventBus

    def __init__(
        self,
        settings: Settings,
        *,
        source_resolver: SourceResolver,
        image_finder: ImageFinder,
        engines: Mapping[str, SegmentationEngine],
        renderer: Renderer,
        start_worker: bool = True,
        watch_store: bool = False,
    ) -> None:
        settings.ensure_dirs()
        self.settings = settings
        self.events = EventBus()
        self._closed = False
        self._close_lock = threading.Lock()
        self._find = image_finder
        self._engines: dict[str, SegmentationEngine] = dict(engines)
        self._renderer = renderer
        self._sources = _SourceCache(lambda ref: source_resolver(ref, settings))
        self._qc_cache: LruCache[str, list[QcFinding]] = LruCache(QC_CACHE_SIZE, QC_CACHE_FINDINGS, len)
        self._mcp_lock = threading.Lock()
        self._mcp_calls: deque[McpCallRecord] = deque(maxlen=MCP_CALLS_KEPT)
        self._mcp_sessions: OrderedDict[str, McpClientInfo] = OrderedDict()
        self._demo_lock = threading.Lock()
        self._store = FsRunStore(settings.resolved_runs_dir, on_created=self._on_run_created)
        try:
            self._pipeline = Pipeline(
                settings,
                open_source=self._sources.lease,
                engines=self._engines,
                render_overlay=renderer.overlay,
                writer=self._store,
                environment=environment_record,
            )
            self._jobs = JobManager(
                records_dir=self._store.jobs_dir,
                runner=self._run_job,
                reserve_run_id=self._store.reserve_run_id,
                capacity=settings.queue_capacity,
                publish=self.events.publish,
                owner_id=self._store.instance_id,
                owner_alive=self._store.owner_alive,
                start=start_worker,
            )
        except BaseException:
            self._store.close()
            raise
        if watch_store:
            self._store.start_watcher()
        logger.info(
            "app ready: runs %s, data %s, engines %s, worker %s",
            self._store.root,
            settings.resolved_data_root,
            ", ".join(self._engines),
            start_worker,
        )

    # -- lifecycle ------------------------------------------------------------------

    def close(self) -> None:
        """Stop the watcher and the worker, close sources and release the store. Idempotent."""
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
        self._store.stop_watcher()
        self._jobs.close()
        self._sources.close_all()
        self.events.close()
        self._store.close()
        logger.info("app closed")

    def __enter__(self) -> App:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    # -- status and overview ----------------------------------------------------------

    def status(self) -> StatusInfo:
        device, gpu_name = self._device()
        with self._mcp_lock:
            mcp_clients = len(self._mcp_sessions)
        return StatusInfo(
            version=__version__,
            ready=not self._closed,
            device=device,
            gpu_name=gpu_name,
            engines=self._engine_descriptors(),
            queue=self._jobs.queue_status(),
            mcp_clients=mcp_clients,
            run_count=self._store.count(),
            store_bytes=self._store.total_bytes(),
            data_root=str(self.settings.resolved_data_root),
            runs_dir=str(self._store.root),
            offline=self.settings.offline,
            mcp_stdio_command=[
                sys.executable,
                "-m",
                "bioimage_agent",
                "mcp",
                "--server-url",
                self.settings.local_origin,
            ],
        )

    def overview(self) -> Overview:
        """Scope, capabilities, recent runs and the next valid call; compact JSON ≤ 4096 bytes."""
        runs = self._store.list()[:OVERVIEW_RECENT_RUNS]
        overview = Overview(
            product=PRODUCT_NAME,
            version=__version__,
            engines=self._engine_descriptors(),
            sources=self._source_forms(),
            allowed_hosts=list(self.settings.allowed_hosts),
            data_root=str(self.settings.resolved_data_root),
            recent_runs=runs,
            queue=self._jobs.queue_status(),
            next=self._next_call(runs),
        )
        while _compact_size(overview) > OVERVIEW_BUDGET_BYTES and overview.recent_runs:
            overview.recent_runs.pop()
        while _compact_size(overview) > OVERVIEW_BUDGET_BYTES and overview.allowed_hosts:
            overview.allowed_hosts.pop()
        return overview

    # -- images -------------------------------------------------------------------------

    def find_images(
        self, query: str | None = None, folder: str | None = None, limit: int = 25, cursor: str | None = None
    ) -> ImagePage:
        _check_limit(limit, MAX_FIND_LIMIT)
        offset, token = read_cursor(cursor)
        items, total = self._find(self.settings, query=query, folder=folder, offset=offset, limit=limit)
        # Snapshot token: the listing size; a changed folder invalidates outstanding cursors.
        digest = query_digest("images", query, folder, total)
        check_digest(token, digest)
        return ImagePage(items=items, next_cursor=next_cursor(offset, len(items), total, digest), total=total)

    def inspect_image(self, ref: str) -> ImageMetadata:
        with self._sources.lease(ref) as source:
            return source.metadata()

    def histogram(self, ref: str, plane: PlaneSelection, bins: int = 256) -> Histogram:
        if not MIN_HISTOGRAM_BINS <= bins <= MAX_HISTOGRAM_BINS:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"bins must be between {MIN_HISTOGRAM_BINS} and {MAX_HISTOGRAM_BINS}.",
                field="bins",
            )
        with self._sources.lease(ref) as source:
            meta = source.metadata()
            resolved = resolve_plane(meta, plane)
            check_plane_size(meta, resolved.level, self.settings)
            data = np.asarray(source.read_plane(resolved.t, resolved.c, resolved.z, resolved.level))
        values = data[np.isfinite(data)] if data.dtype.kind == "f" else data.ravel()
        if values.size == 0:
            edges = np.linspace(0.0, 1.0, bins + 1)
            counts = np.zeros(bins, dtype=np.int64)
            low = high = p1 = p99 = p998 = 0.0
        else:
            low, high = float(values.min()), float(values.max())
            counts, edges = np.histogram(values, bins=bins, range=(low, high if high > low else low + 1.0))
            p1, p99, p998 = (float(v) for v in np.percentile(values, [1.0, 99.0, 99.8]))
        return Histogram(
            ref=meta.ref,
            plane=resolved.selection(),
            bins=[float(e) for e in edges],
            counts=[int(c) for c in counts],
            min=low,
            max=high,
            p1=p1,
            p99=p99,
            p99_8=p998,
        )

    def image_tile(
        self, ref: str, *, t: int, z: int, scale: int, tx: int, ty: int, channels: list[ChannelRender]
    ) -> bytes:
        if not channels:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "At least one channel must be rendered.", field="channels")
        with self._sources.lease(ref) as source:
            return self._renderer.image_tile(source, t=t, z=z, scale=scale, tx=tx, ty=ty, channels=list(channels))

    # -- jobs -----------------------------------------------------------------------------

    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo:
        """Validate the request against the engine and image, then queue it (``BUSY`` when full).

        A request that does not name a device runs on ``settings.device`` (``BIA_DEVICE``);
        the device is resolved before the idempotency lookup and recorded in the manifest.
        """
        if "device" not in request.params.model_fields_set:
            params = request.params.model_copy(update={"device": self.settings.device})
            request = request.model_copy(update={"params": params})
        existing = self._jobs.find_existing(request)
        if existing is not None:
            return existing
        self._validate_request(request)
        return self._jobs.submit(request, client)

    def job(
        self, job_id: str, action: Literal["status", "wait", "cancel"] = "status", timeout_s: float = MAX_WAIT_S
    ) -> JobInfo:
        if action == "status":
            return self._jobs.get(job_id)
        if action == "wait":
            if not isinstance(timeout_s, int | float) or not math.isfinite(timeout_s) or timeout_s < 0:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "timeout_s must be a number of seconds ≥ 0.", field="timeout_s"
                )
            return self._jobs.wait(job_id, min(float(timeout_s), MAX_WAIT_S))
        if action == "cancel":
            return self._jobs.cancel(job_id)
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown action {action!r}.",
            field="action",
            recovery="Use status, wait or cancel.",
        )

    def list_jobs(self) -> list[JobInfo]:
        return self._jobs.list()

    # -- runs -----------------------------------------------------------------------------

    def list_runs(self, limit: int = 50, cursor: str | None = None, ref: str | None = None) -> RunPage:
        _check_limit(limit, MAX_RUNS_LIMIT)
        summaries = self._store.list(ref)
        snapshot = summaries[0].run_id if summaries else None
        digest = query_digest("runs", ref, snapshot)
        offset = decode_cursor(cursor, digest)
        page = summaries[offset : offset + limit]
        return RunPage(
            items=page, next_cursor=next_cursor(offset, len(page), len(summaries), digest), total=len(summaries)
        )

    def get_run(self, run_id: str) -> RunManifest:
        return self._store.get(run_id).model_copy(deep=True)

    def artifact_path(self, run_id: str, name: str) -> Path:
        return self._store.artifact_path(run_id, name)

    def measurements(
        self,
        run_id: str,
        filter: str | None = None,
        sort: str | None = None,
        descending: bool = False,
        columns: list[str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> MeasurementsPage:
        manifest = self._succeeded(run_id)
        units = manifest.input.pixel_size is not None
        flt = parse_filter(filter, units_available=units)
        sort_column = parse_sort(sort, units_available=units)
        selected = parse_columns(columns, units_available=units)
        _check_limit(limit, MAX_MEASUREMENTS_LIMIT)
        table = self._table(run_id)
        canonical = flt.canonical if flt is not None else None
        digest = query_digest("measurements", run_id, canonical, sort_column, bool(descending), selected)
        offset = decode_cursor(cursor, digest)
        matched = table[flt.mask(table)] if flt is not None else table
        ordered = sort_table(matched, sort_column, bool(descending))
        page = ordered.iloc[offset : offset + limit]
        return MeasurementsPage(
            run_id=run_id,
            total=len(table),
            matched=len(matched),
            filter=canonical,
            sort=sort_column,
            descending=bool(descending),
            units_available=units,
            summary=_summaries(matched, _summary_columns(units, flt, sort_column)),
            columns=selected,
            rows=_rows(page, selected),
            next_cursor=next_cursor(offset, len(page), len(matched), digest),
        )

    def object_detail(self, run_id: str, label: int) -> ObjectDetail:
        manifest = self._succeeded(run_id)
        table = self._table(run_id)
        match = table[table["label"] == label] if isinstance(label, int) and label >= 1 else table.iloc[0:0]
        if match.empty:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} has no object with label {label}.",
                field="label",
                recovery=f"Use a label between 1 and {len(table)}; label_at finds the label under a point.",
            )
        row = match.iloc[0]
        values = {col: _scalar(row[col]) for col in MEASUREMENT_COLUMNS if col in row.index}
        contour = _object_contour(self._store.labels(run_id), label, row, manifest.input.downsample)
        flags = qc.object_flags(self._qc(run_id, manifest)).get(label, [])
        return ObjectDetail(run_id=run_id, label=label, values=values, contour=contour, flags=list(flags))

    def label_at(self, run_id: str, x: float, y: float) -> int:
        """Label under the level-0 point ``(x, y)``; 0 for background or outside the image."""
        manifest = self._succeeded(run_id)
        for name, value in (("x", x), ("y", y)):
            if not isinstance(value, int | float) or not math.isfinite(value):
                raise BiaError(ErrorCode.INVALID_ARGUMENT, f"{name} must be a finite number.", field=name)
        labels = self._store.labels(run_id)
        downsample = manifest.input.downsample
        col, row = math.floor(x / downsample), math.floor(y / downsample)
        if 0 <= row < labels.shape[0] and 0 <= col < labels.shape[1]:
            return int(labels[row, col])
        return 0

    def qc_findings(self, run_id: str) -> list[QcFinding]:
        manifest = self._succeeded(run_id)
        return [finding.model_copy(deep=True) for finding in self._qc(run_id, manifest)]

    def label_tile(
        self, run_id: str, *, scale: int, tx: int, ty: int, mode: LabelTileMode, highlight: int | None = None
    ) -> bytes:
        manifest = self._succeeded(run_id)
        return self._renderer.label_tile(
            self._store.labels(run_id),
            downsample=manifest.input.downsample,
            scale=scale,
            tx=tx,
            ty=ty,
            mode=mode,
            highlight=highlight,
        )

    def overlay_png(self, run_id: str) -> bytes:
        self._succeeded(run_id)
        return self._store.artifact_path(run_id, OVERLAY_NAME).read_bytes()

    def reproduce(self, run_id: str, client: str | None = None) -> JobInfo:
        """Start a job with the run's original request (same ref, plane and parameters, no parent)."""
        manifest = self._store.get(run_id)
        request = SegmentRequest(
            ref=manifest.input.ref,
            plane=manifest.input.plane.model_copy(),
            params=manifest.params.model_copy(deep=True),
        )
        return self.start_segmentation(request, client)

    def reproduce_report(self, original_run: str, new_run: str) -> ReproduceReport:
        self._succeeded(original_run, field="original_run")
        self._succeeded(new_run, field="new_run")
        original = labels_io.labels_sha256(self._store.labels(original_run))
        new = labels_io.labels_sha256(self._store.labels(new_run))
        return ReproduceReport(
            original_run=original_run,
            new_run=new_run,
            original_labels_sha256=original,
            new_labels_sha256=new,
            identical=original == new,
        )

    def ensure_demo_data(self) -> list[str]:
        """Write fixture F2 to ``<data_root>/demo/f2_synthetic.ome.tif`` if absent; return its refs."""
        target = self.settings.resolved_data_root / DEMO_RELATIVE_PATH
        with self._demo_lock:
            if not target.is_file():
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    partial = target.with_name(f".f2_synthetic.{secrets.token_hex(4)}.ome.tif")
                    try:
                        fixtures.write_synthetic(partial)
                        replace_with_retry(partial, target)
                    finally:
                        partial.unlink(missing_ok=True)
                except OSError as exc:
                    if isinstance(exc, PermissionError) or exc.errno == errno.EROFS:
                        raise BiaError(
                            ErrorCode.INVALID_ARGUMENT,
                            f"The data root {self.settings.resolved_data_root} is not writable: {exc.strerror or exc}.",
                            field="data_root",
                            recovery=(
                                "Point BIA_DATA_ROOT at a writable directory, or give the user that runs bia "
                                "write permission on it (uid 10001 in the container image; mount /data read-write)."
                            ),
                        ) from exc
                    raise
                logger.info("demo image written to %s", target)
        return [DEMO_REF]

    # -- pinned models ------------------------------------------------------------------------

    def list_models(self) -> list[PinnedModelInfo]:
        """Published models pinned by the engines (ID, version, licence, file pins, cache state)."""
        return [info for _, info in self._pinned_models()]

    def pull_model(
        self, rdf_id: str, *, cancel: CancelToken | None = None, progress: ProgressFn | None = None
    ) -> ModelPullReport:
        """Download a pinned model's missing files, verify every SHA-256 and run its self-test.

        Runs in the calling thread; the engine serialises it with segmentations. A file
        or self-test mismatch raises ``MODEL_INVALID``; an unknown ID ``INVALID_ARGUMENT``.
        """
        for engine, info in self._pinned_models():
            if info.identity.rdf_id == rdf_id:
                return engine.pull_model(rdf_id, cancel or CancelToken(), progress or (lambda _fraction: None))
        known = ", ".join(info.identity.rdf_id for _, info in self._pinned_models()) or "none"
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Model {rdf_id!r} is not pinned in this release.",
            field="model",
            recovery=f"Use one of: {known} (bia models list).",
        )

    def _pinned_models(self) -> list[tuple[PinnedModelProvider, PinnedModelInfo]]:
        return [
            (engine, info)
            for engine in self._engines.values()
            if isinstance(engine, PinnedModelProvider)
            for info in engine.pinned_models()
        ]

    # -- MCP traffic ------------------------------------------------------------------------

    def record_mcp_call(self, record: McpCallRecord) -> None:
        with self._mcp_lock:
            self._mcp_calls.append(record)
        self.events.publish("mcp.call", record)

    def mcp_client_seen(self, session_id: str, client: str | None, transport: Literal["http", "stdio"]) -> None:
        """Register one request of an MCP session; the first sighting creates the session.

        ``calls`` counts the requests reported through this method. ``mcp.client``
        events (with ``connected: true``) are published for new sessions and
        client-name changes, not for every request.
        """
        now = datetime.now(UTC)
        evicted: list[McpClientInfo] = []
        with self._mcp_lock:
            info = self._mcp_sessions.get(session_id)
            if info is None:
                info = McpClientInfo(
                    session_id=session_id, client=client, transport=transport, connected_at=now, last_seen=now, calls=1
                )
                announce = True
            else:
                announce = client is not None and client != info.client
                info = info.model_copy(
                    update={"last_seen": now, "calls": info.calls + 1, "client": client or info.client}
                )
            self._mcp_sessions[session_id] = info
            self._mcp_sessions.move_to_end(session_id)
            while len(self._mcp_sessions) > MCP_SESSIONS_KEPT:
                evicted.append(self._mcp_sessions.popitem(last=False)[1])
        if announce:
            self.events.publish("mcp.client", _client_event(info, connected=True))
        for gone in evicted:
            self.events.publish("mcp.client", _client_event(gone, connected=False))

    def mcp_client_gone(self, session_id: str) -> None:
        with self._mcp_lock:
            info = self._mcp_sessions.pop(session_id, None)
        if info is not None:
            self.events.publish("mcp.client", _client_event(info, connected=False))

    def mcp_calls(self, limit: int = 100) -> list[McpCallRecord]:
        """The most recent MCP calls, newest first."""
        _check_limit(limit, MCP_CALLS_KEPT)
        with self._mcp_lock:
            calls = list(self._mcp_calls)
        return calls[::-1][:limit]

    def mcp_clients(self) -> list[McpClientInfo]:
        """Connected MCP sessions, most recently active first."""
        with self._mcp_lock:
            return list(reversed(self._mcp_sessions.values()))

    # -- internals ----------------------------------------------------------------------------

    def _run_job(self, context: JobContext) -> JobOutcome:
        manifest = self._pipeline.run(context)
        if manifest.status == "succeeded":
            return JobOutcome(succeeded=True, object_count=manifest.object_count)
        return JobOutcome(succeeded=False, error=manifest.error)

    def _on_run_created(self, summary: RunSummary) -> None:
        self.events.publish("run.created", summary)

    def _validate_request(self, request: SegmentRequest) -> None:
        engine_name = request.params.engine
        engine = self._engines.get(engine_name)
        if engine is None:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"The {engine_name} engine is not available in this server.",
                field="params.engine",
                recovery="Use one of: " + ", ".join(self._engines) + ".",
            )
        descriptor = _describe(engine_name, engine)
        if not descriptor.available:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                descriptor.reason or f"The {engine_name} engine is unavailable.",
                field="params.engine",
            )
        if request.parent_run is not None:
            self._run_or_error(request.parent_run, field="parent_run")
        with self._sources.lease(request.ref) as source:
            meta = source.metadata()
            resolved = resolve_plane(meta, request.plane)
            check_plane_size(meta, resolved.level, self.settings)

    def _run_or_error(self, run_id: str, *, field: str) -> RunManifest:
        try:
            return self._store.get(run_id)
        except BiaError as exc:
            if exc.code is ErrorCode.RUN_NOT_FOUND:
                raise BiaError(ErrorCode.RUN_NOT_FOUND, exc.message, field=field) from None
            raise

    def _succeeded(self, run_id: str, *, field: str = "run_id") -> RunManifest:
        manifest = self._run_or_error(run_id, field=field)
        if manifest.status != "succeeded":
            code = manifest.error.code.value if manifest.error else "unknown error"
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} failed ({code}); it has no labels or measurements.",
                field=field,
                recovery="Use a succeeded run; overview lists recent runs.",
            )
        return manifest

    def _table(self, run_id: str) -> pd.DataFrame:
        table = self._store.measurements(run_id)
        missing = [c for c in MEASUREMENT_COLUMNS if c not in table.columns]
        if missing:
            raise BiaError(ErrorCode.INTERNAL, f"measurements.csv of run {run_id} lacks columns: {', '.join(missing)}.")
        return table

    def _qc(self, run_id: str, manifest: RunManifest) -> list[QcFinding]:
        """QC findings computed on read (cached per process; runs are immutable)."""

        def compute() -> list[QcFinding]:
            return qc.qc_findings(
                self._store.labels(run_id),
                self._table(run_id),
                downsample=manifest.input.downsample,
                intensity=self._analysis_plane(manifest),
            )

        return self._qc_cache.get_or_load(run_id, compute)

    def _analysis_plane(self, manifest: RunManifest) -> np.ndarray | None:
        """The run's raw analysis plane, re-read from its source only if it still has the recorded SHA-256.

        Runs do not store the raw plane; without it the low-contrast QC rule is skipped.
        """
        record = manifest.input
        try:
            with self._sources.lease(record.ref) as source:
                plane = np.asarray(
                    source.read_plane(record.plane.t, record.plane.c, record.z_resolved, record.plane.level)
                )
        except BiaError as exc:
            logger.info("QC of %s without intensity: %s", manifest.run_id, exc.message)
            return None
        except Exception:
            logger.warning("QC of %s without intensity: reading the source failed", manifest.run_id, exc_info=True)
            return None
        if plane.shape != tuple(record.shape) or plane_sha256(plane) != record.array_sha256:
            logger.info("QC of %s without intensity: the source plane changed since the run", manifest.run_id)
            return None
        return plane

    def _engine_descriptors(self) -> list[EngineDescriptor]:
        return [_describe(name, engine) for name, engine in self._engines.items()]

    def _device(self) -> tuple[Literal["cpu", "cuda"], str | None]:
        if self.settings.device == "cpu":
            return "cpu", None
        torch = sys.modules.get("torch")  # never imported here: start-up and status stay fast
        if torch is None:
            return ("cuda" if self.settings.device == "cuda" else "cpu"), None
        try:
            if torch.cuda.is_available():
                return "cuda", str(torch.cuda.get_device_name(0))
        except Exception:
            logger.debug("CUDA query failed", exc_info=True)
        return "cpu", None

    def _source_forms(self) -> list[str]:
        remote = " (disabled: offline mode)" if self.settings.offline else ""
        return [
            f"idr:<image id>, e.g. {EXAMPLE_IDR_REF}{remote}",
            f"zarr:https://<allowed host>/<path>.zarr{remote}",
            f"file:<path inside data root>, e.g. {DEMO_REF}",
        ]

    def _next_call(self, runs: Sequence[RunSummary]) -> str:
        done = next((r for r in runs if r.status == "succeeded"), None)
        if done is not None:
            return f'measurements {{"run_id":"{done.run_id}","limit":10}}'
        if (self.settings.resolved_data_root / DEMO_RELATIVE_PATH).is_file():
            example: str | None = DEMO_REF
        else:
            example = None if self.settings.offline else EXAMPLE_IDR_REF
        if example is None:
            return 'find_images {"limit":10}'
        return f'inspect_image {{"ref":"{example}"}}, then segment {{"ref":"{example}"}}'


def build_app(
    settings: Settings | None = None,
    *,
    start_worker: bool = True,
    watch_store: bool = False,
    source_resolver: SourceResolver | None = None,
    image_finder: ImageFinder | None = None,
    engines: Mapping[str, SegmentationEngine] | None = None,
    renderer: Renderer | None = None,
) -> App:
    """Build the process's App. Collaborators default to the production modules."""
    settings = settings or Settings()
    if source_resolver is None or image_finder is None:
        from . import sources  # outer module, bound here at composition time

        source_resolver = source_resolver or sources.resolve_source
        image_finder = image_finder or sources.find_images
    if engines is None:
        from .engines import create_engines

        engines = create_engines(settings)
    return App(
        settings,
        source_resolver=source_resolver,
        image_finder=image_finder,
        engines=engines,
        renderer=renderer or default_renderer(),
        start_worker=start_worker,
        watch_store=watch_store,
    )


# --------------------------------------------------------------------------- helpers


def _compact_size(model: Overview) -> int:
    data = model.model_dump(mode="json", by_alias=True)
    return len(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _check_limit(limit: int, maximum: int) -> None:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= maximum:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"limit must be an integer between 1 and {maximum}.", field="limit")


def _describe(name: str, engine: SegmentationEngine) -> EngineDescriptor:
    try:
        return engine.describe()
    except Exception as exc:
        logger.warning("engine %s cannot describe itself", name, exc_info=True)
        return EngineDescriptor(
            name=name,  # type: ignore[arg-type]  # keys come from create_engines
            version="unknown",
            models=[],
            available=False,
            reason=f"{type(exc).__name__}: {exc}",
        )


def _client_event(info: McpClientInfo, *, connected: bool) -> dict[str, object]:
    return {**info.model_dump(mode="json", by_alias=True), "connected": connected}


def _scalar(value: object) -> float | int | None:
    if isinstance(value, bool | np.bool_):
        return int(value)
    if isinstance(value, int | np.integer):
        return int(value)
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _column_values(series: pd.Series) -> list[float | int | None]:
    if series.dtype.kind in "iub" and not series.isna().any():
        return [int(v) for v in series.to_numpy(dtype=np.int64)]
    numbers = pd.to_numeric(series, errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    return [float(v) if math.isfinite(v) else None for v in numbers]


def _rows(page: pd.DataFrame, columns: Sequence[str]) -> list[list[float | int | None]]:
    data = [_column_values(page[c]) for c in columns]
    return [list(row) for row in zip(*data, strict=True)] if data else []


def _summary_columns(units: bool, flt: MeasurementFilter | None, sort_column: str | None) -> list[str]:
    names = [c for c in _KEY_SUMMARY_COLUMNS if units or not c.endswith(("_um", "_um2"))]
    names += list(flt.columns) if flt is not None else []
    names += [sort_column] if sort_column is not None else []
    return list(dict.fromkeys(names))[:MAX_SUMMARY_COLUMNS]


def _summaries(table: pd.DataFrame, columns: Sequence[str]) -> list[ColumnSummary]:
    out: list[ColumnSummary] = []
    for column in columns:
        values = pd.to_numeric(table[column], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
        values = values[np.isfinite(values)]
        if values.size == 0:
            out.append(ColumnSummary(column=column))
            continue
        out.append(
            ColumnSummary(
                column=column,
                min=float(values.min()),
                max=float(values.max()),
                mean=float(values.mean()),
                median=float(np.median(values)),
            )
        )
    return out


def _object_contour(labels: np.ndarray, label: int, row: pd.Series, downsample: float) -> list[Point]:
    """Longest outer contour of one object in level-0 coordinates.

    The search window comes from the measured bounding box (padded, since the
    table may use inclusive or exclusive maxima) and falls back to the whole
    plane. ``find_contours`` runs on the 1-px zero-padded object mask; contour
    vertex ``(r, c)`` maps to level-0 ``((c + 0.5) × downsample, (r + 0.5) ×
    downsample)`` in analysis-pixel indices. Collinear vertices are dropped
    with a 0.5-pixel tolerance to keep responses small.
    """
    height, width = labels.shape
    y0, y1, x0, x1 = 0, height, 0, width
    hints = [_scalar(row.get(k)) for k in ("bbox_min_y_px", "bbox_max_y_px", "bbox_min_x_px", "bbox_max_x_px")]
    if all(h is not None for h in hints):
        min_y, max_y, min_x, max_x = (float(h) for h in hints)  # type: ignore[arg-type]
        y0, y1 = max(0, math.floor(min_y) - 2), min(height, math.ceil(max_y) + 3)
        x0, x1 = max(0, math.floor(min_x) - 2), min(width, math.ceil(max_x) + 3)
    mask = labels[y0:y1, x0:x1] == label
    if not mask.any() and (y0, y1, x0, x1) != (0, height, 0, width):
        y0, y1, x0, x1 = 0, height, 0, width
        mask = labels == label
    if not mask.any():
        return []
    rows, cols = np.nonzero(mask)
    r0, c0 = int(rows.min()), int(cols.min())
    mask = mask[r0 : int(rows.max()) + 1, c0 : int(cols.max()) + 1]
    y0, x0 = y0 + r0, x0 + c0
    from skimage.measure import approximate_polygon, find_contours  # loaded on first object detail

    contours = find_contours(np.pad(mask, 1).astype(np.float32), 0.5)
    if not contours:
        return []
    outline = approximate_polygon(max(contours, key=len), tolerance=0.5)
    return [
        Point(x=round((c - 1 + x0 + 0.5) * downsample, 3), y=round((r - 1 + y0 + 0.5) * downsample, 3))
        for r, c in outline
    ]
