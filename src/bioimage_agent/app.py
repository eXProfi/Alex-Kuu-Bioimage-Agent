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

import csv
import errno
import hashlib
import io
import json
import logging
import math
import os
import re
import secrets
import sys
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Protocol

import numpy as np
import pandas as pd

from . import __version__, active, classifier, edits, evaluation, fixtures, groundtruth, labels_io, qc
from .agent import Assistant, build_provider, build_transcript, configuration_hint, render_markdown
from .batches import BatchHooks, BatchManager, new_idempotency_key, summary_csv
from .deploy import detect_targets
from .domain.errors import BiaError, ErrorCode, label_file_too_large
from .domain.ports import (
    AgentProvider,
    CancelToken,
    DiameterEstimator,
    ImageSource,
    PinnedModelProvider,
    ProgressFn,
    RegistryBoundEngine,
    SegmentationEngine,
    ToolCaller,
    Tracker,
)
from .domain.types import (
    BASE_VERSION,
    BATCH_MAX_ITEMS,
    CLASSIFIER_ACCURACY_THRESHOLD,
    DIAMETER_MAX_PX,
    DIAMETER_MIN_PX,
    IOU_THRESHOLDS,
    MEASUREMENT_COLUMNS,
    PLATE_FORMATS,
    PRUNE_MAX_LISTED,
    SAVED_FILTER_NAME_MAX,
    SAVED_FILTERS_PER_RUN,
    TELEMETRY_WINDOWS_S,
    TRAINING_MIN_IMAGES,
    ActiveLearningPage,
    AnalyzeExperimentRequest,
    AreaBox,
    AssistantMessageRequest,
    AssistantStatus,
    AutoTrainRequest,
    BatchInfo,
    BatchRequest,
    BatchSummary,
    ChannelRender,
    CiStatus,
    ClassFractions,
    ClassifierApplyRequest,
    ClassifierApplyResult,
    ClassifierExample,
    ClassifierTrainRequest,
    ClassifierVersion,
    ColumnSummary,
    CompareObjects,
    CompareReport,
    ConfirmQuickDetection,
    Conversation,
    CreateExperimentRequest,
    CustomQuickSettings,
    DeployInfo,
    DetectedChannel,
    DetectedField,
    DetectionReport,
    DetectionWarning,
    DiameterEstimate,
    DiameterRequest,
    EditSummary,
    EngineDescriptor,
    EngineEvaluation,
    EvalMissing,
    EvalReport,
    EvalSummary,
    EvaluateRequest,
    Experiment,
    ExperimentAnalysis,
    ExperimentEdit,
    ExperimentSummary,
    FilterCheck,
    FilterClause,
    FrozenGate,
    GroundTruthInfo,
    Histogram,
    ImageDelta,
    ImageEvaluation,
    ImageFormat,
    ImageListItem,
    ImageMetadata,
    ImagePage,
    JobInfo,
    LabelTileMode,
    Lineage,
    LineageEdge,
    LocatedFolder,
    LocateFolderRequest,
    ManifestChange,
    McpCallDetail,
    McpCallRecord,
    McpClientInfo,
    McpExchange,
    McpTransport,
    MeasurementsPage,
    MeasurementSummary,
    MergeGroup,
    ModelExportInfo,
    ModelPullReport,
    ModelsPage,
    ModelStatusRequest,
    ModelVersion,
    ModelVersionSummary,
    ModelWeights,
    NapariLaunch,
    ObjectClasses,
    ObjectDetail,
    Overview,
    ParamRange,
    PinnedModelInfo,
    PlaneSelection,
    PlateFixtureInfo,
    PlateImportItem,
    PlateImportPreview,
    Point,
    PruneReport,
    PruneRequest,
    QcFinding,
    QueueStats,
    QuickAnalysisPlan,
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
    RunsDeleted,
    RunSummary,
    SavedFilter,
    SavedFilters,
    SegmentationParams,
    SegmentParamsInfo,
    SegmentRequest,
    SetImagesOp,
    SkippedFile,
    SplitGroup,
    StatsMetric,
    StatsResult,
    StatusInfo,
    StoreUsage,
    Telemetry,
    TestFamily,
    ThresholdMetrics,
    TrackingStatus,
    TrainingImage,
    TrainingJob,
    TrainingPlan,
    TrainingRequest,
    TrainingSet,
    Transcript,
    WatchFolderRequest,
    WatchFolderStatus,
    WellImage,
    WellTable,
)
from .environment import environment_record
from .events import EventBus
from .examples import QuickExamples
from .experiments import ExperimentAnalyzer, ExperimentHooks, focus_score
from .filters import (
    MAX_SCATTER_POINTS,
    MAX_SUMMARY_BINS,
    FilterTextError,
    MeasurementFilter,
    check_column,
    column_summary,
    csv_chunks,
    histogram_bins,
    parse_columns,
    parse_filter,
    parse_sort,
    scatter_sample,
    sort_table,
)
from .folder_watch import FolderWatch
from .github_ci import GitHubCi
from .groundtruth import f5, f6
from .jobs import MAX_WAIT_S, JobContext, JobManager, JobOutcome
from .launcher import ViewerLauncher
from .paging import check_digest, decode_cursor, next_cursor, query_digest, read_cursor
from .pipeline import (
    OverlayRenderer,
    Pipeline,
    analysis_pixel_size,
    check_plane_size,
    normalize_plane,
    plane_sha256,
    resolve_plane,
)
from .projects import ExperimentStore, assign_fields, normalize_well, parse_layout_csv, plate_wells, well_from_name
from .quick_presets import QUICK_PRESETS, estimate_quick_run, field_area, quick_preset
from .registry import PRODUCTION_MODEL, ModelRegistry, model_metrics, promotion_gate, sha256_file
from .settings import Settings
from .store import (
    DIRECTORY_ARTIFACTS,
    OVERLAY_NAME,
    EvalDraft,
    FsEvalStore,
    FsRunStore,
    FsSavedFilterStore,
    LruCache,
    new_eval_id,
    replace_with_retry,
    zip_directory,
)
from .telemetry import TelemetrySampler, gpu_driver_version
from .training import TrainingManager, new_training_id

logger = logging.getLogger(__name__)

PRODUCT_NAME = "Bioimage Agent Studio"
OVERVIEW_BUDGET_BYTES = 4096
OVERVIEW_RECENT_RUNS = 20
SOURCE_CACHE_SIZE = 8
QC_CACHE_SIZE = 16
QC_CACHE_FINDINGS = 200_000  # findings kept across cached runs
PLANE_CACHE_SIZE = 4  # raw analysis planes kept for QC thumbnails and the Studio plane image
PLANE_CACHE_BYTES = 256 * 1024 * 1024
QC_THUMBNAIL_SIDE = 96
COMPARE_CACHE_SIZE = 8  # run pairs whose matching is kept (runs are immutable)
COMPARE_CACHE_OBJECTS = 400_000
# The Studio label editor works on the analysis plane in the browser; larger planes are not editable.
MAX_EDIT_SIDE_PX = 4096
MCP_CALLS_KEPT = 1000
MCP_SESSIONS_KEPT = 256
MCP_EXCHANGES_KEPT = 200  # complete request/response bodies kept for the Tool call inspector
MAX_FIND_LIMIT = 200
MAX_RUNS_LIMIT = 500
MAX_MEASUREMENTS_LIMIT = 5000
MAX_SUMMARY_COLUMNS = 8
BATCHES_DIR = ".batches"  # batch records beside the job records in the run store
MIN_HISTOGRAM_BINS, MAX_HISTOGRAM_BINS = 2, 4096
DEMO_RELATIVE_PATH = Path("demo") / "f2_synthetic.ome.tif"
DEMO_REF = "file:demo/f2_synthetic.ome.tif"
EXAMPLE_IDR_REF = "idr:6001240"
_KEY_SUMMARY_COLUMNS = ("area_um2", "area_px", "circularity", "mean_intensity")
QUEUE_STATS_JOBS = 50  # finished jobs the queue gauge averages over
STORE_USAGE_TTL_S = 10.0  # the usage walk reads the whole store tree; reuse it this long

# task_0015: training, model registry, active learning and the object classifier.
CELLPOSE_PIN = "3.1.1.3"  # Cellpose version pinned for training; recorded in every ModelVersion
TRAINING_SEED = 0
TRAINING_VAL_FRACTION = 0.2
CLASSIFIERS_DIR = ".classifiers"  # classifier versions (skops file + JSON sidecar) in the run store
CLASSES_DIR = ".classes"  # per-run class columns written by apply_classifier
ACTIVE_MAX_CANDIDATES = 60  # newest uncorrected images ranked by active learning
ACTIVE_BASELINE_MAX_PIXELS = 2048 * 2048  # the baseline comparison runs on planes up to this size


@dataclass(frozen=True)
class MeasurementsExport:
    """A filtered measurement table being exported: file name, row count and CSV byte chunks."""

    file_name: str
    filter: str | None
    rows: int
    chunks: Iterator[bytes]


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


class PlaneRenderer(Protocol):
    """``render.render_plane``."""

    def __call__(self, plane: np.ndarray, *, low_pct: float = ..., high_pct: float = ...) -> bytes: ...


class CropRenderer(Protocol):
    """``render.render_crop``."""

    def __call__(
        self,
        plane: np.ndarray,
        labels: np.ndarray,
        box: tuple[int, int, int, int],
        outline: list[int],
        *,
        window: tuple[float, float],
        size: int = ...,
        margin: int = ...,
    ) -> bytes: ...


@dataclass(frozen=True)
class Renderer:
    """The PNG renderers the App uses (production: the ``render`` module)."""

    image_tile: ImageTileRenderer
    label_tile: LabelTileRenderer
    overlay: OverlayRenderer
    plane: PlaneRenderer
    crop: CropRenderer
    window: Callable[[np.ndarray, float, float], tuple[float, float]]


def default_renderer() -> Renderer:
    from . import render  # resolved at composition time: render is an outer module

    return Renderer(
        image_tile=render.render_image_tile,
        label_tile=render.render_label_tile,
        overlay=render.render_overlay,
        plane=render.render_plane,
        crop=render.render_crop,
        window=render.display_window,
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


@dataclass(frozen=True)
class RunView:
    """What a viewer shows for one run: the manifest, its raw analysis plane, labels and measurements.

    ``plane`` is ``None`` when the source no longer yields the recorded plane (unreachable or
    changed); ``plane_reason`` then says why. ``labels`` is a writable copy, so a viewer can edit
    it without touching the run store's cached array.
    """

    manifest: RunManifest
    plane: np.ndarray | None
    plane_reason: str | None
    labels: np.ndarray
    table: pd.DataFrame
    contrast: tuple[float, float] | None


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
        tracker: Tracker,
        ci: GitHubCi | None = None,
        environ: Mapping[str, str] | None = None,
        start_worker: bool = True,
        watch_store: bool = False,
        agent_provider: AgentProvider | None = None,
        agent_hint: str | None = None,
        sample_telemetry: bool = False,
    ) -> None:
        settings.ensure_dirs()
        self.settings = settings
        self.events = EventBus()
        self._closed = False
        self._close_lock = threading.Lock()
        self._watch_lock = threading.Lock()
        self._folder_watches: dict[str, FolderWatch] = {}
        self._find = image_finder
        self._engines: dict[str, SegmentationEngine] = dict(engines)
        self._renderer = renderer
        self._sources = _SourceCache(lambda ref: source_resolver(ref, settings))
        self._qc_cache: LruCache[str, list[QcFinding]] = LruCache(QC_CACHE_SIZE, QC_CACHE_FINDINGS, len)
        self._planes: LruCache[str, np.ndarray] = LruCache(PLANE_CACHE_SIZE, PLANE_CACHE_BYTES, lambda a: a.nbytes)
        self._compare_cache: LruCache[str, evaluation.Categories] = LruCache(
            COMPARE_CACHE_SIZE, COMPARE_CACHE_OBJECTS, lambda c: c.objects_a + c.objects_b
        )
        self._mcp_lock = threading.Lock()
        self._mcp_calls: deque[McpCallRecord] = deque(maxlen=MCP_CALLS_KEPT)
        self._mcp_sessions: OrderedDict[str, McpClientInfo] = OrderedDict()
        self._mcp_exchanges: OrderedDict[str, McpExchange] = OrderedDict()
        self.assistant = Assistant(agent_provider, hint=agent_hint)
        self._demo_lock = threading.Lock()
        self._ground_truth_lock = threading.Lock()
        self._import_lock = threading.Lock()  # one manual-edit import at a time: replays find the first child
        self._tracker = tracker
        self._ci = ci or GitHubCi(None, None, settings.github_workflow, offline=settings.offline)
        self._environ: dict[str, str] = dict(environ or {})
        self._usage_lock = threading.Lock()
        self._usage: tuple[float, StoreUsage] | None = None
        self._viewers = ViewerLauncher(settings)
        self._store = FsRunStore(
            settings.resolved_runs_dir, on_created=self._on_run_created, on_removed=self._on_runs_removed
        )
        self._evals = FsEvalStore(settings.resolved_runs_dir)
        self._filters = FsSavedFilterStore(settings.resolved_runs_dir)
        self._watching = watch_store
        self._agreement: LruCache[str, float] = LruCache(256, 256, lambda _v: 1)
        self._registry = ModelRegistry(self._store.root, base_factory=self._base_version)
        for engine in self._engines.values():
            if isinstance(engine, RegistryBoundEngine):
                engine.bind_models(self._registry.resolve)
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
            self._training = TrainingManager(
                self._registry.root / "training",
                publish=self.events.publish,
                owner_id=self._store.instance_id,
                owner_alive=self._store.owner_alive,
            )
            self._batches = BatchManager(
                records_dir=self._store.root / BATCHES_DIR,
                hooks=BatchHooks(
                    submit=self.start_segmentation,
                    wait=self._jobs.wait,
                    run=self._stored_run,
                    item_area=self._item_area,
                    focus_plane=self._best_focus_plane,
                ),
                capacity=settings.queue_capacity,
                publish=self.events.publish,
                owner_id=self._store.instance_id,
                owner_alive=self._store.owner_alive,
                start=start_worker,
            )
        except BaseException:
            self._store.close()
            raise
        self._telemetry = TelemetrySampler(
            queue=self._jobs.queue_status,
            store_bytes=self._store.total_bytes,
            interval_s=settings.telemetry_interval_s,
            history_s=max(TELEMETRY_WINDOWS_S),
        )
        if sample_telemetry:
            self._telemetry.start()
        self._experiments = ExperimentStore(settings.resolved_runs_dir)
        self._analyzer = ExperimentAnalyzer(
            self._experiments,
            ExperimentHooks(
                batch=self._batches.get,
                run=self._stored_run,
                labels=self._store.labels,
                table=self._table,
                read_plane=self._read_plane,
                version=__version__,
            ),
        )
        self._fixture_lock = threading.Lock()
        self._examples = QuickExamples(settings, self._fixture_lock)
        if watch_store:
            self._store.start_watcher()
            if settings.mlflow_uri:
                self._tracker.sync(self._tracking_backlog)  # runs finished by processes that did not flush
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
        with self._watch_lock:
            for watcher in self._folder_watches.values():
                watcher.stop()
        self._examples.close()  # a running example download stops at its next block
        self._telemetry.close()
        self._batches.stop()  # no new items; the running item's job is cancelled by the job manager
        self._training.close()  # a running worker stops at its next batch and keeps its checkpoint
        self._jobs.close()
        self._batches.close()
        self._tracker.close()  # flushes queued MLflow records of runs this process finished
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
            napari=self._viewers.status(),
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

    # -- deploy, telemetry and CI (task_0008) -----------------------------------------------

    def telemetry(self, window_s: int = 900) -> Telemetry:
        """Resource samples of the newest ``window_s`` seconds (300, 900 or 3600) and the queue gauge."""
        if window_s not in TELEMETRY_WINDOWS_S:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"window_s must be one of {', '.join(str(w) for w in TELEMETRY_WINDOWS_S)}.",
                field="window_s",
            )
        series = self._telemetry.series(window_s)
        if not series.t:  # not sampling in the background (CLI, tests): one sample now
            self._telemetry.sample_now()
            series = self._telemetry.series(window_s)
        gpu, reason = self._telemetry.gpu
        return Telemetry(
            interval_s=self._telemetry.interval_s,
            window_s=window_s,
            history_s=self._telemetry.history_s,
            cpu_count=self._telemetry.cpu_count,
            memory_total_bytes=self._telemetry.memory_total_bytes,
            gpu=gpu,
            gpu_reason=reason,
            series=series,
            queue=self.queue_stats(),
        )

    def queue_stats(self) -> QueueStats:
        """Live queue counts with the mean wait and run time of the last finished jobs."""
        status = self._jobs.queue_status()
        jobs = self._jobs.list()
        waits: list[float] = []
        runs: list[float] = []
        for job in jobs:
            if job.started_at is None or job.finished_at is None:
                continue
            waits.append((job.started_at - job.created_at).total_seconds())
            runs.append((job.finished_at - job.started_at).total_seconds())
            if len(runs) == QUEUE_STATS_JOBS:
                break
        avg_wait = max(0.0, sum(waits) / len(waits)) if waits else None
        avg_run = max(0.0, sum(runs) / len(runs)) if runs else None
        clear: float | None = None
        if avg_run is not None:
            left = 0.0
            running = next((j for j in jobs if j.state == "running" and j.started_at is not None), None)
            if running is not None and running.started_at is not None:
                left = max(0.0, avg_run - (datetime.now(UTC) - running.started_at).total_seconds())
            clear = left + status.queued * avg_run
        elif status.running == 0 and status.queued == 0:
            clear = 0.0
        return QueueStats(
            running=status.running,
            queued=status.queued,
            capacity=status.capacity,
            recent_jobs=len(runs),
            avg_wait_s=avg_wait,
            avg_run_s=avg_run,
            est_clear_s=clear,
        )

    def store_usage(self) -> StoreUsage:
        """Run store size by kind (cached for a few seconds; the walk reads the whole tree)."""
        with self._usage_lock:
            cached = self._usage
            if cached is not None and time.monotonic() - cached[0] < STORE_USAGE_TTL_S:
                return cached[1]
            usage = self._store.usage()
            self._usage = (time.monotonic(), usage)
            return usage

    def prune_runs(self, request: PruneRequest) -> PruneReport:
        """Delete runs older than ``older_than_days`` (dry run by default) inside the run store only.

        Runs that newer runs name as ``parent_run`` are kept unless ``force``; parents of
        queued or running jobs of any process on this store are always kept (the store's
        prune lock orders this against job submissions). With ``run_ids`` only those
        runs (a confirmed preview) can be deleted. Every deletion is logged.
        """
        cutoff = datetime.now(UTC) - timedelta(days=request.older_than_days)
        only = frozenset(request.run_ids) if request.run_ids is not None else None
        with self._store.prune_lock:
            result = self._store.prune(
                cutoff,
                dry_run=request.dry_run,
                force=request.force,
                protected=self._jobs.active_parents(),
                only=only,
            )
        delete, kept, done, errors = result.delete, result.kept_parents, result.done, result.errors
        if not request.dry_run:
            with self._usage_lock:
                self._usage = None
            # WARNING: an irreversible action; one-shot CLI commands log at WARNING and keep it too.
            logger.warning(
                "prune: %d run(s) deleted, %d kept as parents, %d kept for active jobs, %d error(s)",
                len(done),
                len(kept),
                len(result.kept_active),
                len(errors),
                extra={"older_than_days": request.older_than_days, "force": request.force, "errors": errors},
            )
        done_set = set(done)
        freed = sum(c.bytes for c in delete if request.dry_run or c.run_id in done_set)
        return PruneReport(
            dry_run=request.dry_run,
            force=request.force,
            older_than_days=request.older_than_days,
            cutoff=cutoff,
            runs_dir=str(self._store.root),
            candidates=len(delete) + len(kept),
            deleted=done,
            would_delete=delete[:PRUNE_MAX_LISTED],
            would_delete_count=len(delete),
            kept_parents=kept[:PRUNE_MAX_LISTED],
            kept_active=result.kept_active[:PRUNE_MAX_LISTED],
            bytes_freed=freed,
            errors=errors,
        )

    def deploy_info(self) -> DeployInfo:
        """Compute targets and where this process runs (Docker, Kubernetes, SLURM or the local machine)."""
        gpu, _ = self._telemetry.gpu
        return detect_targets(
            self._environ,
            exists=os.path.exists,
            read_text=_read_small_text,
            image_variant=self.settings.image_variant,
            gpu_name=gpu.name if gpu is not None else None,
        )

    def ci_status(self, refresh: bool = False) -> CiStatus:
        """Latest GitHub Actions run of the CI workflow, or why it is not read."""
        return self._ci.status(refresh=refresh)

    # -- images -------------------------------------------------------------------------

    def find_images(
        self, query: str | None = None, folder: str | None = None, limit: int = 25, cursor: str | None = None
    ) -> ImagePage:
        _check_limit(limit, MAX_FIND_LIMIT)
        offset, token = read_cursor(cursor)
        try:
            items, total = self._find(self.settings, query=query, folder=folder, offset=offset, limit=limit)
        except BiaError:
            if token is None or offset == 0:
                raise
            # An edited cursor offset can make the listing itself fail (IDR answers HTTP 500 to a huge
            # offset): check the cursor tag against the listing from its start before blaming the source.
            _, total = self._find(self.settings, query=query, folder=folder, offset=0, limit=1)
            check_digest(offset, token, query_digest("images", query, folder, total))
            raise
        # Snapshot token: the listing size; a changed folder invalidates outstanding cursors.
        digest = query_digest("images", query, folder, total)
        check_digest(offset, token, digest)
        return ImagePage(items=items, next_cursor=next_cursor(offset, len(items), total, digest), total=total)

    def quick_presets(self) -> list[QuickPreset]:
        """The versioned analysis presets (``bia.preset/1``) shared by Home and ``bia quick``."""
        return list(QUICK_PRESETS)

    def quick_estimate(self, fields: int, area_px: int) -> RunEstimate:
        """Compute time of a quick analysis of ``fields`` fields of ``area_px`` pixels, as ``bia quick --dry-run``."""
        return estimate_quick_run(self.settings, fields, area_px, quick_params(self.settings))

    def browse_quick_folders(self, folder: str) -> QuickFolderPage:
        """Sub-folders of ``folder`` inside the data root, for the Home folder browser."""
        from .sources import quick_folder_page

        current, parent, children = quick_folder_page(self.settings, folder)
        return QuickFolderPage(folder=current, parent=parent, children=children)

    def locate_quick_folder(self, request: LocateFolderRequest) -> LocatedFolder:
        """The data-root folder whose name and file listing equal a folder dropped in the browser."""
        from .sources.locate import locate_folder

        return locate_folder(self.settings, request.name, request.files)

    def quick_examples(self) -> list[QuickExample]:
        """The Home example projects: data folder, download size, licence, readiness and preparation."""
        return self._examples.list()

    def prepare_quick_example(self, example_id: str) -> QuickExample:
        """Write the synthetic example now, or start the background download of the BBBC013 plate."""
        return self._examples.prepare(example_id)

    def cancel_quick_example(self, example_id: str) -> QuickExample:
        return self._examples.cancel(example_id)

    def scan_folder(self, folder: str) -> DetectionReport:
        """Preview local microscopy metadata without saving a project."""
        return scan_folder(self.settings, folder)

    def preview_quick_detection(self, folder: str) -> tuple[DetectionReport, str]:
        report = self.scan_folder(folder)
        return report, detection_digest(report)

    def watch_folder(
        self, experiment_id: str, request: WatchFolderRequest | None = None, *, stop: bool = False
    ) -> WatchFolderStatus:
        doc = self.get_experiment(experiment_id)
        with self._watch_lock:
            existing = self._folder_watches.get(experiment_id)
            if request is not None:
                if self._closed:
                    raise BiaError(ErrorCode.BUSY, "The application is closing.")
                if existing and existing.status.active:
                    raise BiaError(ErrorCode.INVALID_ARGUMENT, "Stop the current folder watch before changing it.")
                watcher = FolderWatch(
                    self.settings,
                    request.folder,
                    request.settle_seconds,
                    lambda items: self._advance_folder_watch(experiment_id, items),
                )
                self._folder_watches[experiment_id] = watcher
                watcher.start()
                return watcher.status.model_copy(update={"experiment_revision": doc.revision})
            if existing is None:
                return WatchFolderStatus()
            if stop:
                existing.stop()
                doc = self.get_experiment(experiment_id)
            return existing.status.model_copy(update={"experiment_revision": doc.revision})

    def _advance_folder_watch(self, experiment_id: str, ready: list[ImageListItem]) -> dict[str, str] | None:
        from .sources import resolve_source

        if not ready:
            return {}
        doc = self.get_experiment(experiment_id)
        previous = self.batch(doc.analysis.batch_id) if doc.analysis.batch_id else None
        if previous is not None and previous.state in {"queued", "running"}:
            return None
        existing = {image.ref for image in doc.images}
        occupied = {(image.well, image.field) for image in doc.images}
        wells = set(plate_wells(doc.plate_format))
        additions: list[WellImage] = []
        skipped: dict[str, str] = {}
        for item in ready:
            if item.ref in existing:
                continue
            try:
                source = resolve_source(item.ref, self.settings)
                try:
                    metadata = source.metadata()
                finally:
                    source.close()
            except BiaError as exc:
                skipped[item.ref] = exc.message
                continue
            mapped = well_from_name(item.name, doc.plate_format)
            well = normalize_well(metadata.well) if metadata.well else (mapped[0] if mapped else None)
            if well is None or well not in wells:
                skipped[item.ref] = "No well within the experiment plate format was found."
                continue
            selected = (doc.analysis.nuclear_channel, doc.analysis.marker_channel, doc.analysis.second_marker_channel)
            if any(channel is not None and channel >= metadata.size_c for channel in selected):
                skipped[item.ref] = "A channel selected in the experiment is missing."
                continue
            field = mapped[1] if mapped else 1
            if (well, field) in occupied or field > 999:
                field = next((index for index in range(1, 1000) if (well, index) not in occupied), 0)
            if not field or len(doc.images) + len(additions) >= BATCH_MAX_ITEMS:
                skipped[item.ref] = "The experiment has reached its field limit."
                continue
            occupied.add((well, field))
            additions.append(
                WellImage(ref=item.ref, well=well, field=field, source="metadata" if metadata.well else "filename")
            )
        if additions:
            self.analyze_experiment(
                experiment_id,
                AnalyzeExperimentRequest(
                    expected_revision=doc.revision,
                    z=doc.analysis.z,
                    best_focus=doc.analysis.best_focus,
                    params=doc.analysis.params,
                ),
                client="watch",
                reuse=previous,
                additions=additions,
            )
        return skipped

    def confirm_quick_detection(self, request: ConfirmQuickDetection, client: str | None = None) -> Experiment:
        report = self.scan_folder(request.folder)
        if detection_digest(report) != request.preview_digest:
            raise BiaError(
                ErrorCode.REVISION_CONFLICT,
                "The folder detection has changed since preview.",
                recovery="Scan the folder again and review the detection before confirming.",
            )
        if not report.fields:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "No readable microscopy fields found.", field="folder")
        plate_format = request.plate_format or report.plate_format
        if plate_format is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, "Select a plate format for the mapped fields.", field="plate_format"
            )
        recipe = quick_preset(request.preset, request.custom)
        marker = request.marker_channel if recipe.requires_marker else None
        if recipe.requires_marker and (marker is None or marker == request.nuclear_channel):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Select a distinct marker channel.", field="marker_channel")
        selected_channels = {request.nuclear_channel}
        if marker is not None:
            selected_channels.add(marker)
        second = request.second_marker_channel
        if recipe.metric == "colocalization":
            if second is None or second in selected_channels:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "Select a distinct second marker.", field="second_marker_channel"
                )
            selected_channels.add(second)
        elif second is not None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, "A second marker requires colocalization.", field="second_marker_channel"
            )
        sources = {detected.ref: detected.well_source for detected in report.fields}
        if request.well_overrides.keys() - sources.keys():
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "A well override refers to an image outside the preview.")
        mappings = []
        for detected in report.fields:
            override = request.well_overrides.get(detected.ref)
            well = override or detected.well
            if well is None:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, f"{detected.name}: assign a well before analysis.", field="folder"
                )
            if not selected_channels.issubset(c.index for c in detected.channels):
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"{detected.name}: a selected channel is unavailable.",
                    field="preset",
                )
            mappings.append(
                PlateImportItem(
                    well=well,
                    ref=detected.ref,
                    name=detected.name,
                    field=None if override and override != detected.well else detected.field,
                )
            )
        assign_fields(mappings)
        images = [
            WellImage(
                well=item.well,
                ref=item.ref,
                field=item.field or 1,
                source="manual" if item.ref in request.well_overrides else sources[item.ref] or "manual",
            )
            for item in mappings
            if item.well is not None
        ]
        analysis = _quick_analysis(
            self.settings, report, recipe, request.nuclear_channel, marker, request.custom, second=second
        )
        if request.diameter_px is not None:
            analysis.params = analysis.params.model_copy(update={"diameter_px": request.diameter_px})
        if request.z is not None:
            if isinstance(request.z, int) and any(request.z >= field.size_z for field in report.fields):
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "The selected Z must exist in every preview field.", field="z"
                )
            analysis.best_focus = False
            analysis.z = None if request.z == "middle" else request.z
        doc = self._experiments.create(
            CreateExperimentRequest(name=request.name, plate_format=plate_format),
            client,
            images=SetImagesOp(op="set_images", images=images),
            analysis=analysis,
        )
        self._experiment_event(doc)
        return doc

    def start_quick_trial(self, experiment_id: str, request: QuickTrialRequest, client: str | None = None) -> BatchInfo:
        doc = self.get_experiment(experiment_id)
        if doc.revision != request.expected_revision:
            raise BiaError(ErrorCode.REVISION_CONFLICT, "The experiment changed before the trial was started.")
        analysis = doc.analysis
        needs_marker = analysis.preset is None or analysis.preset.requires_marker
        if needs_marker and (analysis.marker_channel is None or analysis.marker_channel == analysis.nuclear_channel):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Confirm distinct nuclei and marker channels before the trial.")
        excluded = {entry.well for entry in doc.exclusions}
        conditions = {assignment.well: assignment.condition for assignment in doc.wells}
        available = [image for image in doc.images if image.well not in excluded]
        selected: list[WellImage] = []
        seen_conditions: set[str] = set()
        for image in available:
            condition = conditions.get(image.well)
            if condition is not None and condition not in seen_conditions:
                selected.append(image)
                seen_conditions.add(condition)
                if len(selected) == 3:
                    break
        for distinct_wells in (True, False):
            for image in available:
                if len(selected) == 3:
                    break
                if image not in selected and (not distinct_wells or all(item.well != image.well for item in selected)):
                    selected.append(image)
        if len(selected) != 3:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "The trial requires three non-excluded fields.")
        return self.start_batch(
            BatchRequest(
                refs=[image.ref for image in selected],
                plane=PlaneSelection(c=analysis.nuclear_channel, z=analysis.z),
                best_focus=analysis.best_focus,
                params=analysis.params,
                idempotency_key=f"quick-trial-v1:{doc.experiment_id}:{doc.revision}",
            ),
            client,
        )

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
        if request.parent_run is None:
            return self._jobs.submit(request, client)
        # Under the prune lock: the parent is checked on disk and the job record is written before
        # any prune (of any process) can select the parent, and a running prune finishes first.
        with self._store.prune_lock:
            self._store.refresh()
            self._run_or_error(request.parent_run, field="parent_run")
            return self._jobs.submit(request, client)

    def segment_params(self) -> SegmentParamsInfo:
        """Defaults and allowed ranges of the segmentation parameters, read from the domain model."""
        from .engines.cellpose import TILE_SIZE  # a constant of the engine module; no Cellpose import

        schema = SegmentationParams.model_json_schema()["properties"]
        ranges: dict[str, ParamRange] = {}
        for name, prop in schema.items():
            numeric = next((p for p in prop.get("anyOf", [prop]) if p.get("type") in ("number", "integer")), None)
            if numeric is None:
                continue
            low = numeric.get("minimum", numeric.get("exclusiveMinimum"))
            high = numeric.get("maximum", numeric.get("exclusiveMaximum"))
            ranges[name] = ParamRange(
                min=low,
                max=high,
                exclusive_min="exclusiveMinimum" in numeric,
                exclusive_max="exclusiveMaximum" in numeric,
            )
        return SegmentParamsInfo(
            defaults=SegmentationParams(device=self.settings.device),
            ranges=ranges,
            tile_size_px=TILE_SIZE,
            max_edit_side_px=MAX_EDIT_SIDE_PX,
        )

    def estimate_diameter(self, request: DiameterRequest) -> DiameterEstimate:
        """Expected object diameter of one plane (Estimate diameter, before a run).

        With Cellpose available: its nuclei size model on the central crop, exactly as a run
        with ``diameter_px`` null estimates it. Otherwise the median equivalent diameter of the
        Otsu foreground components of the normalised plane (components ≥ 15 px).
        """
        started = time.perf_counter()
        with self._sources.lease(request.ref) as source:
            meta = source.metadata()
            resolved = resolve_plane(meta, request.plane)
            check_plane_size(meta, resolved.level, self.settings)
            raw = np.asarray(source.read_plane(resolved.t, resolved.c, resolved.z, resolved.level))
        if raw.ndim != 2 or raw.size == 0 or raw.dtype.kind not in "biuf":
            raise BiaError(ErrorCode.SOURCE_INVALID, "The source returned no 2-D numeric plane.", field="ref")
        image, _, _, _ = normalize_plane(raw, request.norm_low, request.norm_high)
        engine = self._engines.get("cellpose")
        objects: int | None = None
        if engine is not None and isinstance(engine, DiameterEstimator) and _describe("cellpose", engine).available:
            diameter, region = engine.estimate_diameter(image, CancelToken())
            method: Literal["cellpose-size-model", "otsu-components"] = "cellpose-size-model"
        else:
            diameter, objects = _otsu_component_diameter(image)
            region = (0, 0, int(raw.shape[0]), int(raw.shape[1]))
            method = "otsu-components"
        if not math.isfinite(diameter) or diameter <= 0:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "No objects were found to estimate a diameter from.",
                field="plane",
                recovery="Choose the nuclear channel and a plane with objects, or enter the diameter by hand.",
            )
        pixel = analysis_pixel_size(meta, resolved.level)
        return DiameterEstimate(
            ref=meta.ref,
            plane=request.plane,
            z_resolved=resolved.z,
            shape=(int(raw.shape[0]), int(raw.shape[1])),
            diameter_px=round(diameter, 3),
            diameter_um=round(diameter * pixel.x, 4) if pixel is not None else None,
            suggested_px=min(max(round(diameter, 1), DIAMETER_MIN_PX), DIAMETER_MAX_PX),
            method=method,
            region=region,
            objects=objects,
            seconds=round(time.perf_counter() - started, 3),
        )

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

    # -- batches (task_0007) --------------------------------------------------------------

    def start_batch(
        self, request: BatchRequest, client: str | None = None, *, reuse: BatchInfo | None = None
    ) -> BatchInfo:
        """Create a batch, or with a known idempotency key return or resume it (``bia.batch/1``).

        The selection (``refs``, or ``find_images`` with ``query``/``folder``) is
        expanded once, at creation. Items are validated and run one at a time by
        the batch coordinator, so an unreadable image fails only its own item.
        A request without a key gets a generated one (returned in the result).
        """
        if "device" not in request.params.model_fields_set:
            params = request.params.model_copy(update={"device": self.settings.device})
            request = request.model_copy(update={"params": params})
        if request.idempotency_key is None:
            request = request.model_copy(update={"idempotency_key": new_idempotency_key()})

        def expand() -> list[tuple[str, str]]:
            self._check_engine(request.params.engine)
            return self._expand_batch(request)

        # Atomic per run store across processes: one batch per key, resumed by one process at a time.
        return self._batches.submit(request, expand, client, reuse=reuse)

    def batch(
        self,
        batch_id: str,
        action: Literal["status", "wait", "cancel"] = "status",
        timeout_s: float = MAX_WAIT_S,
        limit: int = BATCH_MAX_ITEMS,
        cursor: str | None = None,
    ) -> BatchInfo:
        """Status, wait (≤ 30 s) or cancel at the next item boundary; ``items`` is one page from ``cursor``."""
        _check_limit(limit, BATCH_MAX_ITEMS)
        if action == "status":
            info = self._batches.get(batch_id)
        elif action == "wait":
            if not isinstance(timeout_s, int | float) or not math.isfinite(timeout_s) or timeout_s < 0:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT, "timeout_s must be a number of seconds ≥ 0.", field="timeout_s"
                )
            info = self._batches.wait(batch_id, min(float(timeout_s), MAX_WAIT_S))
        elif action == "cancel":
            info = self._batches.cancel(batch_id)
        else:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unknown action {action!r}.",
                field="action",
                recovery="Use status, wait or cancel.",
            )
        digest = query_digest("batch", info.batch_id, len(info.items))
        offset = decode_cursor(cursor, digest)
        page = info.items[offset : offset + limit]
        return info.model_copy(
            update={"items": page, "next_cursor": next_cursor(offset, len(page), len(info.items), digest)}
        )

    def list_batches(self, limit: int = 50) -> list[BatchSummary]:
        _check_limit(limit, MAX_RUNS_LIMIT)
        return self._batches.list(limit)

    def batch_summary_csv(self, batch_id: str) -> str:
        """The batch summary CSV (one row per item with status and error code)."""
        return summary_csv(self._batches.get(batch_id))

    def _expand_batch(self, request: BatchRequest) -> list[tuple[str, str]]:
        if request.refs is not None:
            refs = [ref.strip() for ref in request.refs]
            if any(not ref for ref in refs):
                raise BiaError(ErrorCode.INVALID_ARGUMENT, "refs contains an empty reference.", field="refs")
            if len(set(refs)) != len(refs):
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    "refs lists the same image more than once.",
                    field="refs",
                    recovery="List every image once.",
                )
            return [(ref, ref.rstrip("/").rsplit("/", 1)[-1].split(":", 1)[-1] or ref) for ref in refs]
        items, total = self._find(
            self.settings, query=request.query, folder=request.folder, offset=0, limit=BATCH_MAX_ITEMS + 1
        )
        images = [(item.ref, item.name) for item in items if item.kind == "image"]
        if len(images) > BATCH_MAX_ITEMS or total > BATCH_MAX_ITEMS:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The selection holds {total} entries; a batch takes at most {BATCH_MAX_ITEMS} images.",
                field="query" if request.query is not None else "folder",
                recovery="Narrow the selection (a sub-folder, a name filter or one IDR dataset) or pass refs.",
            )
        return images

    def _stored_run(self, run_id: str) -> RunManifest | None:
        try:
            return self._store.get(run_id)
        except BiaError:
            return None

    def _best_focus_plane(self, ref: str, plane: PlaneSelection) -> PlaneSelection:
        with self._sources.lease(ref) as source:
            metadata = source.metadata()
            resolved = resolve_plane(metadata, plane)
            check_plane_size(metadata, resolved.level, self.settings)
            depth = resolved.level_info.size_z
            if depth == 1:
                return resolved.selection()
            chosen: int | Literal["max"] = "max"
            best = 0.0
            middle = depth // 2
            for z in range(depth):
                image = source.read_plane(resolved.t, resolved.c, z, resolved.level)
                sharpness = focus_score(image)
                if not math.isfinite(sharpness) or sharpness <= 0:
                    continue
                closer = isinstance(chosen, int) and abs(z - middle) < abs(chosen - middle)
                if sharpness > best or (sharpness == best and closer):
                    best, chosen = sharpness, z
        return plane.model_copy(update={"z": chosen})

    def _item_area(self, run_id: str) -> AreaBox | None:
        """Five-number summary of object areas in µm² (px when the run has no pixel size)."""
        table = self._store.measurements(run_id)
        for column, unit in (("area_um2", "µm²"), ("area_px", "px")):
            if column not in table.columns:
                continue
            values = pd.to_numeric(table[column], errors="coerce").dropna().to_numpy(dtype=float)
            if values.size == 0:
                continue
            low, q1, median, q3, high = np.percentile(values, [0, 25, 50, 75, 100])
            return AreaBox(
                unit=unit,  # type: ignore[arg-type]
                min=round(float(low), 4),
                q1=round(float(q1), 4),
                median=round(float(median), 4),
                q3=round(float(q3), 4),
                max=round(float(high), 4),
            )
        return None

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
        offset: int | None = None,
    ) -> MeasurementsPage:
        """One page of the filtered, sorted table. ``offset`` (REST only) starts the page at a row
        index instead of a cursor, for a virtualised table that jumps to any position."""
        manifest = self._succeeded(run_id)
        units = manifest.input.pixel_size is not None
        flt = parse_filter(filter, units_available=units)
        sort_column = parse_sort(sort, units_available=units)
        selected = parse_columns(columns, units_available=units)
        _check_limit(limit, MAX_MEASUREMENTS_LIMIT)
        if offset is not None and (offset < 0 or cursor):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "offset must be ≥ 0 and cannot be combined with cursor.",
                field="offset",
            )
        table = self._table(run_id)
        canonical = flt.canonical if flt is not None else None
        digest = query_digest("measurements", run_id, canonical, sort_column, bool(descending), selected)
        start = offset if offset is not None else decode_cursor(cursor, digest)
        matched = table[flt.mask(table)] if flt is not None else table
        ordered = sort_table(matched, sort_column, bool(descending))
        page = ordered.iloc[start : start + limit]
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
            next_cursor=next_cursor(start, len(page), len(matched), digest),
            classes=self._object_classes(run_id, [int(v) for v in page["label"]]),
        )

    def check_filter(self, run_id: str, filter: str | None) -> FilterCheck:
        """Validate ``bia.filter/1`` text against a run: canonical text, clauses and matched count,
        or the error with the span of the offending clause (never raises for bad filter text)."""
        manifest = self._succeeded(run_id)
        table = self._table(run_id)
        try:
            flt = parse_filter(filter, units_available=manifest.input.pixel_size is not None)
        except FilterTextError as error:
            return FilterCheck(run_id=run_id, ok=False, total=len(table), error=error.payload(), span=error.span)
        if flt is None:
            return FilterCheck(run_id=run_id, ok=True, total=len(table), matched=len(table))
        return FilterCheck(
            run_id=run_id,
            ok=True,
            filter=flt.canonical,
            clauses=[FilterClause(column=c.column, op=c.op, value=c.value) for c in flt.clauses],  # type: ignore[arg-type]
            total=len(table),
            matched=int(flt.mask(table).sum()),
        )

    def measurement_summary(
        self,
        run_id: str,
        filter: str | None = None,
        histogram: str | None = None,
        x: str | None = None,
        y: str = "mean_intensity",
        bins: int = 40,
        sample: int = 2000,
    ) -> MeasurementSummary:
        """Chart data of the filtered table: histogram of one column (all vs. matching objects),
        a seeded random sample of matching (x, y) points and statistics of the charted columns.
        ``histogram`` and ``x`` default to the area column in the run's units."""
        manifest = self._succeeded(run_id)
        units = manifest.input.pixel_size is not None
        area = "area_um2" if units else "area_px"
        flt = parse_filter(filter, units_available=units)
        hist_column = check_column(histogram or area, field="histogram", units_available=units)
        x_column = check_column(x or area, field="x", units_available=units)
        y_column = check_column(y, field="y", units_available=units)
        if not 1 <= bins <= MAX_SUMMARY_BINS:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"bins must be between 1 and {MAX_SUMMARY_BINS}.", field="bins")
        if not 1 <= sample <= MAX_SCATTER_POINTS:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, f"sample must be between 1 and {MAX_SCATTER_POINTS}.", field="sample"
            )
        table = self._table(run_id)
        keep = flt.mask(table) if flt is not None else np.ones(len(table), dtype=bool)
        matched = table[keep]
        stat_columns = dict.fromkeys([hist_column, x_column, y_column, "touches_border"])
        return MeasurementSummary(
            run_id=run_id,
            total=len(table),
            matched=len(matched),
            filter=flt.canonical if flt is not None else None,
            units_available=units,
            stats=[column_summary(matched, c) for c in stat_columns],
            histogram=histogram_bins(table, keep, hist_column, bins),
            scatter=scatter_sample(matched, x_column, y_column, sample),
        )

    def export_measurements(
        self,
        run_id: str,
        filter: str | None = None,
        sort: str | None = None,
        descending: bool = False,
        columns: list[str] | None = None,
    ) -> MeasurementsExport:
        """The filtered table as CSV chunks. Arguments are validated before the first chunk, so a
        transport can still report an error. Without ``columns`` every column is written in
        contract order, so the export is itself a ``bia.measurements/1`` file (a subset of rows)."""
        manifest = self._succeeded(run_id)
        units = manifest.input.pixel_size is not None
        flt = parse_filter(filter, units_available=units)
        sort_column = parse_sort(sort, units_available=units)
        selected = list(MEASUREMENT_COLUMNS) if columns is None else parse_columns(columns, units_available=units)
        table = self._table(run_id)
        matched = table[flt.mask(table)] if flt is not None else table
        ordered = sort_table(matched, sort_column, bool(descending))
        suffix = "_filtered" if flt is not None else ""
        return MeasurementsExport(
            file_name=f"{run_id}_measurements{suffix}.csv",
            filter=flt.canonical if flt is not None else None,
            rows=len(ordered),
            chunks=csv_chunks(ordered, selected),
        )

    def saved_filters(self, run_id: str) -> SavedFilters:
        self._succeeded(run_id)
        return self._filters.get(run_id)

    def save_filter(self, run_id: str, name: str, filter: str) -> SavedFilters:
        """Create or replace the named filter of a run; the stored text is the canonical form."""
        manifest = self._succeeded(run_id)
        clean = _saved_filter_name(name)
        flt = parse_filter(filter, units_available=manifest.input.pixel_size is not None)
        if flt is None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "A saved filter cannot be empty.", field="filter")
        canonical = flt.canonical
        now = datetime.now(UTC)

        def change(items: list[SavedFilter]) -> list[SavedFilter]:
            for i, item in enumerate(items):
                if item.name == clean:
                    items[i] = item.model_copy(update={"filter": canonical, "updated_at": now})
                    return items
            if len(items) >= SAVED_FILTERS_PER_RUN:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"A run keeps at most {SAVED_FILTERS_PER_RUN} saved filters.",
                    field="name",
                    recovery="Delete a saved filter first.",
                )
            return [*items, SavedFilter(name=clean, filter=canonical, created_at=now, updated_at=now)]

        return self._filters.update(run_id, change)

    def delete_filter(self, run_id: str, name: str) -> SavedFilters:
        """Remove the named filter of a run; removing a name that is not saved changes nothing."""
        self._succeeded(run_id)
        clean = _saved_filter_name(name)
        return self._filters.update(run_id, lambda items: [i for i in items if i.name != clean])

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

    def qc_thumbnail(self, run_id: str, index: int) -> bytes:
        """PNG crop of QC finding ``index`` (its position in :meth:`qc_findings`) with its labels outlined."""
        manifest = self._succeeded(run_id)
        findings = self._qc(run_id, manifest)
        if not isinstance(index, int) or not 0 <= index < len(findings):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} has {len(findings)} QC findings; index {index} does not exist.",
                field="index",
            )
        finding = findings[index]
        plane = self._cached_plane(manifest)
        factor = manifest.input.downsample
        x0, y0, x1, y1 = finding.bbox
        box = (math.floor(x0 / factor), math.floor(y0 / factor), math.ceil(x1 / factor), math.ceil(y1 / factor))
        params = manifest.params
        window = self._renderer.window(plane, params.norm_low, params.norm_high)
        return self._renderer.crop(
            plane, self._store.labels(run_id), box, list(finding.labels), window=window, size=QC_THUMBNAIL_SIDE
        )

    def plane_png(self, run_id: str) -> bytes:
        """The run's raw analysis plane as an 8-bit grey PNG (its normalisation percentiles as window)."""
        manifest = self._succeeded(run_id)
        params = manifest.params
        return self._renderer.plane(self._cached_plane(manifest), low_pct=params.norm_low, high_pct=params.norm_high)

    def labels_npy(self, run_id: str) -> bytes:
        """The run's label image as a ``.npy`` file (stored dtype, ``uint16`` or ``uint32``, little-endian)."""
        self._succeeded(run_id)
        labels = labels_io.to_storage_dtype(self._store.labels(run_id))
        buffer = io.BytesIO()
        np.save(buffer, np.ascontiguousarray(labels, dtype=labels.dtype.newbyteorder("<")), allow_pickle=False)
        return buffer.getvalue()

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
        if manifest.edit_source == "manual-edit":
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} holds imported (manually edited) labels; there is no segmentation to recompute.",
                field="run_id",
                recovery=f"Reproduce its parent run {manifest.parent_run}; the edit is the file recorded in "
                "manifest.edit (file_sha256).",
            )
        params = manifest.params.model_copy(deep=True)
        if (
            manifest.engine is not None
            and manifest.engine.model_version is not None
            and params.model == PRODUCTION_MODEL
        ):
            # The run recorded the registry version it used; a reproduction must not follow a later promotion.
            params = params.model_copy(update={"model": f"{PRODUCTION_MODEL}@{manifest.engine.model_version}"})
        request = SegmentRequest(ref=manifest.input.ref, plane=manifest.input.plane.model_copy(), params=params)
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

    # -- manual edits and napari -------------------------------------------------------------

    def import_labels(
        self,
        run_id: str,
        data: bytes,
        file_name: str,
        client: str | None = None,
        edit_counts: EditSummary | None = None,
    ) -> RunManifest:
        """Store an edited label image of run ``run_id`` as a re-measured ``manual-edit`` child run.

        ``data`` is the file content (OME-TIFF, TIFF, PNG or ``.npy``, chosen by ``file_name``); its
        shape must equal the run's analysis plane (checked from the file header before decoding).
        The parent's raw plane is re-read from its source and must still have the recorded SHA-256.
        The parent run is not modified. Importing labels whose content equals an existing
        ``manual-edit`` child of the same parent returns that child instead of creating another,
        so a retried upload is safe. ``edit_counts`` is the editor's operation summary (Studio), stored
        as ``manifest.edits``.
        """
        parent = self._succeeded(run_id)
        limit = self.settings.max_labels_upload_bytes
        if len(data) > limit:
            raise label_file_too_large(len(data), limit)
        labels, file_format = labels_io.read_label_file(data, file_name, expected_shape=tuple(parent.input.shape))
        labels_sha256 = labels_io.labels_sha256(labels_io.to_storage_dtype(labels))
        with self._import_lock:
            existing = self._manual_edit_child(run_id, labels_sha256)
            if existing is not None:
                return existing
            started = time.perf_counter()
            plane = self._read_analysis_plane(parent)
            fetch_seconds = time.perf_counter() - started
            imported = edits.ImportedFile(
                name=labels_io.base_name(file_name) or "labels",
                format=file_format,
                bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
            )
            manifest = edits.write_manual_edit(
                writer=self._store,
                run_id=self._store.reserve_run_id(),
                parent=parent,
                parent_labels=self._store.labels(run_id),
                labels=labels,
                plane=plane,
                imported=imported,
                client=client,
                render_overlay=self._renderer.overlay,
                environment=environment_record,
                fetch_seconds=fetch_seconds,
                edits=edit_counts,
            )
        if self.settings.mlflow_uri:
            self._tracker.log_run(manifest, self._store.run_dir(manifest.run_id))
        return manifest.model_copy(deep=True)

    def _manual_edit_child(self, parent_run: str, labels_sha256: str) -> RunManifest | None:
        """The oldest succeeded ``manual-edit`` child of ``parent_run`` whose labels have this content hash."""
        for summary in sorted(self._store.list(), key=lambda s: (s.created_at, s.run_id)):
            if (summary.parent_run, summary.edit_source, summary.status) != (parent_run, "manual-edit", "succeeded"):
                continue
            child = self._store.get(summary.run_id)
            if child.edit is not None and child.edit.labels_sha256 == labels_sha256:
                return child.model_copy(deep=True)
        return None

    def view_data(self, run_id: str) -> RunView:
        """Data for a viewer of run ``run_id`` (``bia view``): plane, labels, measurements and display range."""
        manifest = self._succeeded(run_id)
        plane: np.ndarray | None
        try:
            plane = self._read_analysis_plane(manifest)
            reason = None
        except BiaError as exc:
            plane, reason = None, exc.message
        return RunView(
            manifest=manifest.model_copy(deep=True),
            plane=plane,
            plane_reason=reason,
            labels=np.array(self._store.labels(run_id), copy=True),
            table=self._table(run_id).copy(),
            contrast=_display_range(manifest, plane),
        )

    def open_in_napari(self, run_id: str) -> NapariLaunch:
        """Launch napari on the server machine with run ``run_id`` (control C11); loopback servers only."""
        self._succeeded(run_id)
        return self._viewers.launch(run_id)

    def artifact_archive(self, run_id: str, name: str) -> bytes:
        """A directory artifact (``labels.ome.zarr``) as ZIP bytes; ``INVALID_ARGUMENT`` for file artifacts."""
        path = self._store.artifact_path(run_id, name)
        if name not in DIRECTORY_ARTIFACTS or not path.is_dir():
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"{name} is a file artifact, not a directory.", field="name")
        return zip_directory(path)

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

    # -- experiments and statistics (task_0014) ----------------------------------------------

    def list_experiments(self) -> list[ExperimentSummary]:
        return self._experiments.list()

    def create_experiment(self, request: CreateExperimentRequest, client: str | None = None) -> Experiment:
        doc = self._experiments.create(request, client)
        self._experiment_event(doc)
        return doc

    def get_experiment(self, experiment_id: str, revision: int | None = None) -> Experiment:
        """The current document, or an earlier ``revision``."""
        if revision is None:
            return self._experiments.get(experiment_id)
        return self._experiments.revision(experiment_id, revision)

    def edit_experiment(self, experiment_id: str, edit: ExperimentEdit, client: str | None = None) -> Experiment:
        """Apply ops atomically on ``edit.expected_revision``; another current revision → ``REVISION_CONFLICT``."""
        doc = self._experiments.edit(experiment_id, edit, client)
        self._experiment_event(doc)
        return doc

    def experiment_layout_csv(self, experiment_id: str) -> str:
        from .projects import export_layout_csv

        return export_layout_csv(self._experiments.get(experiment_id))

    def preview_plate_import(self, experiment_id: str, folder: str, pattern: str | None = None) -> PlateImportPreview:
        """Propose the well of every image in ``folder`` (vendor metadata first, then the file name).

        Nothing is stored: confirm with a ``set_images`` edit. Vendor files are
        opened to read their metadata; a file whose reader cannot run (for
        example ``READER_UNAVAILABLE`` without Java) is listed with the reason
        and the other files are still mapped.
        """
        doc = self._experiments.get(experiment_id)
        if pattern is not None:
            well_from_name("probe", doc.plate_format, pattern)  # validates the pattern
        found, total = self._find(self.settings, query=None, folder=folder, offset=0, limit=BATCH_MAX_ITEMS + 1)
        images = [item for item in found if item.kind == "image"]
        if total > BATCH_MAX_ITEMS:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The folder holds {total} images; an experiment maps at most {BATCH_MAX_ITEMS}.",
                field="folder",
                recovery="Choose the folder of one plate.",
            )
        items: list[PlateImportItem] = []
        metadata_formats: set[str] = set()
        for entry in images:
            item = PlateImportItem(ref=entry.ref, name=entry.name, format=entry.format)
            if entry.format in {"czi", "nd2", "lif", "oir", "vsi"}:
                try:
                    metadata = self.inspect_image(entry.ref)
                except BiaError as exc:
                    item.reason = f"{exc.code.value}: {exc.message}"
                    items.append(item)
                    continue
                if metadata.well:
                    item.well, item.source = metadata.well, "metadata"
                    metadata_formats.add(entry.format)
            if item.well is None:
                mapped = well_from_name(entry.name, doc.plate_format, pattern)
                if mapped is not None:
                    item.well, item.field, item.source = mapped[0], mapped[1], "filename"
                else:
                    item.reason = "No well in the vendor metadata or the file name."
            items.append(item)
        assign_fields(items)
        formats: dict[str, int] = {}
        for item in items:
            formats[item.format or "other"] = formats.get(item.format or "other", 0) + 1
        vendor = {
            "czi": "Zeiss CZI",
            "nd2": "Nikon ND2",
            "lif": "Leica LIF",
            "oir": "Olympus OIR",
            "vsi": "Olympus VSI",
        }
        mapped_count = sum(1 for item in items if item.well)
        return PlateImportPreview(
            folder=folder,
            pattern=pattern,
            items=sorted(items, key=lambda i: (i.well or "~", i.field or 0, i.name)),
            mapped=mapped_count,
            unmapped=len(items) - mapped_count,
            formats=formats,
            metadata_source=", ".join(vendor[f] for f in sorted(metadata_formats)) or None,
        )

    def analyze_experiment(
        self,
        experiment_id: str,
        request: AnalyzeExperimentRequest,
        client: str | None = None,
        *,
        reuse: BatchInfo | None = None,
        additions: list[WellImage] | None = None,
    ) -> BatchInfo:
        """Segment every mapped image as one batch (task_0007) and record it in the experiment."""
        expected_revision = request.expected_revision
        doc = self._experiments.get(experiment_id)
        if doc.revision != expected_revision:
            raise BiaError(
                ErrorCode.REVISION_CONFLICT,
                f"Experiment {experiment_id} is at revision {doc.revision}, not {expected_revision}.",
                field="expected_revision",
                recovery=f"Reload the experiment (revision {doc.revision}) and repeat.",
            )
        images = sorted([*doc.images, *(additions or [])], key=lambda image: (image.well, image.field, image.ref))
        if not images:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "The experiment has no mapped images.",
                field="images",
                recovery="Import the plate folder and confirm the well mapping first.",
            )
        nuclear = doc.analysis.nuclear_channel if request.nuclear_channel is None else request.nuclear_channel
        marker = doc.analysis.marker_channel if request.marker_channel is None else request.marker_channel
        refs = [image.ref for image in images]
        original_images = doc.images
        first = self.inspect_image(refs[0])
        secondary = doc.analysis.second_marker_channel
        if secondary is not None and (secondary in {nuclear, marker} or secondary >= first.size_c):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Invalid second marker channel.", field="second_marker_channel")
        for name, channel in (("nuclear_channel", nuclear), ("marker_channel", marker)):
            if channel is not None and channel >= first.size_c:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"{name} {channel} does not exist; the images have {first.size_c} channel(s).",
                    field=name,
                )
        if marker is not None and marker == nuclear:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "The marker channel must differ from the nuclear channel.",
                field="marker_channel",
            )
        params = request.params
        if "device" not in params.model_fields_set:
            params = params.model_copy(update={"device": self.settings.device})
        best_focus = request.best_focus
        if best_focus is None:
            best_focus = doc.analysis.best_focus and request.z is None
        if best_focus and request.z is not None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Best focus requires an unspecified Z plane.", field="z")
        plane = PlaneSelection(c=nuclear, z=request.z)
        identity: list[object] = [refs, plane.model_dump(mode="json"), params.model_dump(mode="json")]
        if best_focus:
            identity.append("best-focus")
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
        batch = self.start_batch(
            BatchRequest(
                refs=refs,
                plane=plane,
                best_focus=best_focus,
                params=params,
                idempotency_key=f"{experiment_id}-{digest}",
            ),
            client,
            reuse=reuse,
        )

        selection_fields = {"nuclear_channel", "marker_channel", "second_marker_channel", "z", "best_focus", "params"}
        original_selection = doc.analysis.model_dump(include=selection_fields)

        def record(document: Experiment, _history: object) -> None:
            # The batch depends only on refs, plane and parameters: an edit made while it was being
            # started (conditions, exclusions, …) does not invalidate it, changed images do.
            if document.images != original_images:
                raise BiaError(
                    ErrorCode.REVISION_CONFLICT,
                    f"The mapped images of {experiment_id} changed while the analysis started "
                    f"(revision {document.revision}).",
                    field="expected_revision",
                    recovery=f"Reload the experiment (revision {document.revision}) and start the analysis again.",
                )
            if document.analysis.model_dump(include=selection_fields) != original_selection:
                raise BiaError(
                    ErrorCode.REVISION_CONFLICT,
                    f"The analysis settings of {experiment_id} changed while the batch was starting.",
                    field="expected_revision",
                    recovery="Reload the experiment and start analysis with the current settings.",
                )
            if additions:
                document.images = images
            document.analysis = document.analysis.model_copy(
                update={
                    "nuclear_channel": nuclear,
                    "marker_channel": marker,
                    "z": request.z,
                    "best_focus": best_focus,
                    "params": params,
                    "batch_id": batch.batch_id,
                }
            )

        try:
            doc = self._experiments.update(experiment_id, None, record, client)
        except BiaError as exc:
            if exc.code is ErrorCode.REVISION_CONFLICT and batch.batch_id != (
                self._experiments.get(experiment_id).analysis.batch_id
            ):
                self.batch(batch.batch_id, "cancel")
            raise
        self._experiment_event(doc)
        return batch

    def experiment_wells(self, experiment_id: str) -> WellTable:
        """The per-well table (all readouts) of the current revision."""
        return self._analyzer.well_table(self._experiments.get(experiment_id))

    def experiment_stats(
        self,
        experiment_id: str,
        metric: StatsMetric | None = None,
        test_family: TestFamily = "kruskal_dunn",
    ) -> StatsResult:
        """``bia.stats/1`` of the current revision (cached per revision, batch state, metric and test)."""
        if test_family not in ("kruskal_dunn", "welch_games_howell"):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unknown test family {test_family!r}.",
                field="test_family",
                recovery="Use kruskal_dunn or welch_games_howell.",
            )
        return self._analyzer.stats(self._experiments.get(experiment_id), metric, test_family)

    def experiment_file(self, experiment_id: str, key: str, name: str) -> Path:
        """A figure (SVG, PNG) or export (CSV, Methods text) of a computed result."""
        return self._analyzer.file_path(experiment_id, key, name)

    def plate_fixture(self) -> PlateFixtureInfo:
        return f5.f5_info(self.settings)

    def fetch_plate_fixture(self, progress: Callable[[str], None] | None = None) -> PlateFixtureInfo:
        """Download fixture F5 (BBBC013 plate, layout CSV, vendor samples); every file is SHA-256 checked."""
        with self._fixture_lock:
            return f5.fetch_f5(self.settings, progress)

    def fetch_focus_fixture(self, progress: Callable[[str], None] | None = None) -> GroundTruthInfo:
        """Download fixture F6 (five BBBC006 Hoechst z-stacks for the best-focus check); SHA-256 checked."""
        with self._fixture_lock:
            return f6.fetch_f6(self.settings, progress)

    def _experiment_event(self, doc: Experiment) -> None:
        self.events.publish(
            "experiment.updated",
            {"experiment_id": doc.experiment_id, "revision": doc.revision, "client": doc.client},
        )

    def _read_plane(self, ref: str, t: int, c: int, z: int | Literal["max"], level: int) -> np.ndarray:
        with self._sources.lease(ref) as source:
            return np.asarray(source.read_plane(t, c, z, level))

    # -- provenance and comparison ------------------------------------------------------------

    def run_history(self, limit: int = 200) -> list[RunHistoryItem]:
        """Stored runs and cancelled jobs (which store no run), newest first."""
        _check_limit(limit, MAX_RUNS_LIMIT)
        rows: list[RunHistoryItem] = []
        names: dict[str, str] = {}  # ref -> display name recorded by a stored run of that image
        for summary in self._store.list():
            names.setdefault(summary.ref, summary.image_name)
            manifest = self._store.get(summary.run_id)
            rows.append(
                RunHistoryItem(
                    run_id=summary.run_id,
                    status=summary.status,
                    created_at=summary.created_at,
                    ref=summary.ref,
                    image_name=summary.image_name,
                    engine=summary.engine,
                    model_id=summary.model_id,
                    params=manifest.params.model_copy(),
                    device=manifest.engine.device if manifest.engine else None,
                    object_count=summary.object_count,
                    duration_s=summary.duration_s,
                    parent_run=summary.parent_run,
                    edit_source=summary.edit_source,
                    client=summary.client,
                    error_code=summary.error_code,
                )
            )
        for job in self._jobs.list():
            if job.state != "cancelled" or self._store.exists(job.run_id):
                continue
            end = job.finished_at or job.created_at
            rows.append(
                RunHistoryItem(
                    run_id=job.run_id,
                    status="cancelled",
                    created_at=job.created_at,
                    ref=job.ref,
                    image_name=names.get(job.ref) or job.ref.rsplit("/", 1)[-1].split(":", 1)[-1],
                    engine=job.engine,
                    duration_s=max(0.0, (end - (job.started_at or job.created_at)).total_seconds()),
                    parent_run=job.parent_run,
                    client=job.client,
                    error_code=ErrorCode.CANCELLED.value,
                )
            )
        rows.sort(key=lambda r: (r.created_at, r.run_id), reverse=True)
        return rows[:limit]

    def lineage(self, run_id: str) -> Lineage:
        """The family of ``run_id``: its ancestors up to runs without a stored parent and all their descendants."""
        self._run_or_error(run_id, field="run_id")
        by_id = {s.run_id: s for s in self._store.list()}
        children: dict[str, list[str]] = {}
        for summary in by_id.values():
            if summary.parent_run:
                children.setdefault(summary.parent_run, []).append(summary.run_id)
        root, seen = run_id, {run_id}
        while (parent := by_id[root].parent_run) in by_id and parent not in seen:
            seen.add(parent)
            root = parent
        family: list[str] = []
        queue = [root]
        while queue and len(family) < MAX_LINEAGE_NODES:
            current = queue.pop(0)
            if current in family:
                continue
            family.append(current)
            queue.extend(sorted(children.get(current, []), key=lambda r: (by_id[r].created_at, r)))
        if run_id not in family:
            family.append(run_id)
        members = set(family)
        edges = [
            LineageEdge(
                parent=by_id[child].parent_run or "",
                child=child,
                edit_source=by_id[child].edit_source,
                change=self._change_label(by_id[child].parent_run or "", child),
            )
            for child in family
            if by_id[child].parent_run in members
        ]
        roots = [r for r in family if by_id[r].parent_run not in members]
        return Lineage(run_id=run_id, roots=roots, nodes=[by_id[r] for r in family], edges=edges)

    def compare_runs(self, run_a: str, run_b: str) -> CompareReport:
        """Object counts, area distributions (Wasserstein distance), matched objects and the manifest diff."""
        if run_a == run_b:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "run_b must differ from run_a.",
                field="run_b",
                recovery="Pass the parent or another run to compare with.",
            )
        a = self._run_or_error(run_a, field="run_a")
        b = self._run_or_error(run_b, field="run_b")
        if a.parent_run == run_b:
            relation = "b-parent-of-a"
        elif b.parent_run == run_a:
            relation = "a-parent-of-b"
        else:
            family = {n.run_id for n in self.lineage(run_a).nodes}
            relation = "same-family" if run_b in family else "unrelated"
        same_input = a.input.array_sha256 == b.input.array_sha256 and a.input.shape == b.input.shape
        diff, unchanged = _manifest_diff(a, b)
        report = CompareReport(
            run_a=run_a,
            run_b=run_b,
            relation=relation,
            same_input=same_input,
            object_count_a=a.object_count,
            object_count_b=b.object_count,
            object_count_delta=(
                b.object_count - a.object_count if a.object_count is not None and b.object_count is not None else None
            ),
            manifest_diff=diff[:MAX_DIFF_ENTRIES],
            unchanged_keys=unchanged,
            diff_truncated=len(diff) > MAX_DIFF_ENTRIES,
        )
        if a.status != "succeeded" or b.status != "succeeded":
            return report
        units = a.input.pixel_size is not None and b.input.pixel_size is not None
        column = "area_um2" if units else "area_px"
        report.area = evaluation.area_comparison(
            self._table(run_a)[column].to_numpy(), self._table(run_b)[column].to_numpy(), "µm²" if units else "px"
        )
        labels_a, labels_b = self._store.labels(run_a), self._store.labels(run_b)
        report.labels_identical = labels_io.labels_sha256(labels_a) == labels_io.labels_sha256(labels_b)
        if same_input:
            report.matching = evaluation.stats_of(self._categories(run_a, run_b))
        return report

    def compare_objects(self, run_a: str, run_b: str) -> CompareObjects:
        """Per-object Difference categories of two succeeded runs of the same plane (IoU 0.5).

        The counts of its lists are exactly ``compare_runs(run_a, run_b).matching``.
        """
        a = self._succeeded(run_a, field="run_a")
        b = self._succeeded(run_b, field="run_b")
        if a.input.array_sha256 != b.input.array_sha256 or a.input.shape != b.input.shape:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Runs {run_a} and {run_b} analysed different planes; objects can only be matched on one plane.",
                field="run_b",
                recovery="Compare a run with its parent or another run of the same image and plane.",
            )
        cat = self._categories(run_a, run_b)
        return CompareObjects(
            run_a=run_a,
            run_b=run_b,
            iou_threshold=cat.threshold,
            matched=[(x, y) for x, y, _ in cat.matched],
            split=[SplitGroup(a=x, b=ys) for x, ys in cat.split],
            merged=[MergeGroup(b=y, a=xs) for y, xs in cat.merged],
            added=cat.added,
            removed=cat.removed,
        )

    def _categories(self, run_a: str, run_b: str) -> evaluation.Categories:
        if run_a == run_b:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "run_b must differ from run_a.", field="run_b")
        key = f"{run_a}|{run_b}"
        return self._compare_cache.get_or_load(
            key, lambda: evaluation.categorize(self._store.labels(run_a), self._store.labels(run_b))
        )

    # -- evaluation against ground truth --------------------------------------------------------

    def ground_truth_sets(self) -> list[GroundTruthInfo]:
        return [groundtruth.info(groundtruth.load_set(i), self.settings) for i in groundtruth.GROUND_TRUTH_SETS]

    def fetch_ground_truth(self, set_id: str, progress: Callable[[str], None] | None = None) -> GroundTruthInfo:
        """Download the pinned images and masks of a set into the data root and verify every SHA-256."""
        with self._ground_truth_lock:
            return groundtruth.fetch(groundtruth.load_set(set_id), self.settings, progress)

    def evaluate(self, request: EvaluateRequest, client: str | None = None) -> EvalReport:
        """Score runs against a ground-truth set and store the ``bia.eval/1`` report, CSV and error overlays.

        Without ``request.runs`` the newest succeeded level-0 run without a parent and with the
        engine's default parameters (the device aside) is taken per image and engine, so one
        engine is never scored with a mix of settings. Explicit runs must share their
        parameters per engine. With ``BIA_MLFLOW_URI`` set the result is logged to MLflow.
        """
        gt = groundtruth.load_set(request.ground_truth)
        state = groundtruth.info(gt, self.settings)
        if not state.ready:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Ground truth {gt.id} is not attached: {state.present} of {state.images} images present.",
                field="ground_truth",
                recovery=f"Run {state.fetch_command}.",
            )
        selected = self._select_eval_runs(gt, request)
        engines = [e for e in ENGINE_ORDER if any(engine == e for engine, _ in selected)]
        eval_id = new_eval_id()
        draft = self._evals.begin(eval_id)
        try:
            report = self._score(gt, selected, engines, eval_id, draft, client)
            if self.settings.mlflow_uri:
                report.tracking = self._tracker.log_evaluation(report, draft.directory)
            return self._evals.commit(draft, report)
        except BaseException:
            self._evals.discard(draft)
            raise

    def list_evaluations(self) -> list[EvalSummary]:
        return [
            EvalSummary(
                eval_id=r.eval_id,
                created_at=r.created_at,
                ground_truth=r.ground_truth,
                engines={e.engine: e.f1_at_50 for e in r.engines},
                images=len({i.image for i in r.images}),
                gate_passed=r.gate.passed,
            )
            for r in self._evals.list()
        ]

    def get_evaluation(self, eval_id: str) -> EvalReport:
        return self._evals.get(eval_id).model_copy(deep=True)

    def evaluation_artifact_path(self, eval_id: str, name: str) -> Path:
        return self._evals.artifact_path(eval_id, name)

    def tracking_status(self, limit: int = 20) -> TrackingStatus:
        """MLflow configuration and the most recent tracked runs (reads the tracking store)."""
        _check_limit(limit, MAX_TRACKING_RUNS)
        return self._tracker.status(limit)

    def missing_segmentations(self, request: EvaluateRequest) -> list[SegmentRequest]:
        """Segment requests for the set's images that lack an automatically selectable run per engine.

        Engines default to every available engine of this App, in the order baseline, cellpose, bioimageio.
        """
        gt = groundtruth.load_set(request.ground_truth)
        available = [d.name for d in self._engine_descriptors() if d.available]
        engines = [e for e in ENGINE_ORDER if e in (request.engines or available)]
        selected = self._select_eval_runs(gt, request.model_copy(update={"runs": None}), require=False)
        return [
            SegmentRequest(ref=gt.ref(item), params=SegmentationParams(engine=engine))  # type: ignore[arg-type]
            for engine in engines
            for item in gt.items
            if (engine, item.name) not in selected
        ]

    def _select_eval_runs(
        self, gt: groundtruth.GroundTruthSet, request: EvaluateRequest, *, require: bool = True
    ) -> dict[tuple[str, str], RunManifest]:
        by_ref = {gt.ref(item): item for item in gt.items}
        selected: dict[tuple[str, str], RunManifest] = {}
        if request.runs:
            for run_id in request.runs:
                manifest = self._succeeded(run_id, field="runs")
                item = by_ref.get(manifest.input.ref)
                if item is None or manifest.input.downsample != 1:
                    raise BiaError(
                        ErrorCode.INVALID_ARGUMENT,
                        f"Run {run_id} did not analyse a level-0 image of {gt.id} ({manifest.input.ref}).",
                        field="runs",
                        recovery=f"Segment one of the {gt.id} images at level 0: " + gt.ref(gt.items[0]) + ".",
                    )
                key = (manifest.params.engine, item.name)
                if key in selected:
                    raise BiaError(
                        ErrorCode.INVALID_ARGUMENT,
                        f"Runs {selected[key].run_id} and {run_id} both segment {item.name} with {key[0]}.",
                        field="runs",
                        recovery="Pass one run per image and engine.",
                    )
                selected[key] = manifest
            _check_same_params(selected.values())
            return selected
        wanted = set(request.engines or ENGINE_ORDER)
        defaults = {e: _result_params(SegmentationParams(engine=e)) for e in wanted}  # type: ignore[arg-type]
        for summary in self._store.list():  # newest first: the first hit per image and engine wins
            item = by_ref.get(summary.ref)
            if item is None or summary.status != "succeeded" or summary.parent_run or summary.engine not in wanted:
                continue
            key = (summary.engine, item.name)
            if key in selected:
                continue
            manifest = self._store.get(summary.run_id)
            if manifest.input.downsample == 1 and _result_params(manifest.params) == defaults[summary.engine]:
                selected[key] = manifest
        if not selected and require:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"No succeeded level-0 runs with default parameters of {gt.id} images"
                + (f" with {', '.join(sorted(wanted))}." if request.engines else "."),
                field="runs",
                recovery=f"Segment the images first: bia eval --gt {gt.id} --segment-missing --engine baseline.",
            )
        return selected

    def _score(
        self,
        gt: groundtruth.GroundTruthSet,
        selected: dict[tuple[str, str], RunManifest],
        engines: list[str],
        eval_id: str,
        draft: EvalDraft,
        client: str | None,
    ) -> EvalReport:
        images: list[ImageEvaluation] = []
        per_image: list[tuple[ImageEvaluation, Sequence[evaluation.Counts]]] = []
        missing: list[EvalMissing] = []
        totals: dict[str, list[evaluation.Counts]] = {}
        objects: dict[str, tuple[int, int]] = {}
        for item in gt.items:
            _, mask_path = groundtruth.verify_item(gt, item, self.settings)
            truth = groundtruth.read_mask(mask_path)
            for engine in engines:
                manifest = selected.get((engine, item.name))
                if manifest is None:
                    missing.append(EvalMissing(image=item.name, engine=engine, reason="no succeeded level-0 run"))
                    continue
                labels = self._store.labels(manifest.run_id)
                if labels.shape != truth.shape:
                    missing.append(
                        EvalMissing(
                            image=item.name,
                            engine=engine,
                            reason=f"labels {labels.shape} differ from the mask {truth.shape}",
                        )
                    )
                    continue
                score = evaluation.score_image(truth, labels)
                overlay = f"overlay_{manifest.run_id}.png"
                draft.write(
                    overlay,
                    evaluation.error_overlay(
                        self._analysis_plane(manifest), truth, labels, score.matched_gt, score.matched_pred
                    ),
                )
                first = score.counts[0]
                point = evaluation.metrics(IOU_THRESHOLDS[0], first)
                result = ImageEvaluation(
                    image=item.name,
                    ref=gt.ref(item),
                    engine=engine,
                    run_id=manifest.run_id,
                    gt_objects=score.gt_objects,
                    pred_objects=score.pred_objects,
                    tp=first.tp,
                    fp=first.fp,
                    fn=first.fn,
                    f1_at_50=point.f1,
                    ap_at_50=point.ap,
                    mean_matched_iou=evaluation.mean_iou(first),
                    overlay=overlay,
                )
                images.append(result)
                per_image.append((result, score.counts))
                previous = totals.get(engine)
                totals[engine] = (
                    list(score.counts)
                    if previous is None
                    else [p + c for p, c in zip(previous, score.counts, strict=True)]
                )
                gt_n, pred_n = objects.get(engine, (0, 0))
                objects[engine] = (gt_n + score.gt_objects, pred_n + score.pred_objects)
        results = [
            _engine_result(engine, totals[engine], objects[engine], [i for i in images if i.engine == engine], selected)
            for engine in engines
            if engine in totals
        ]
        gate = _frozen_gate(results, len(gt.items))
        report = EvalReport(
            eval_id=eval_id,
            created_at=datetime.now(UTC),
            client=client,
            ground_truth=gt.id,
            ground_truth_name=gt.name,
            licence=gt.licence,
            matching=evaluation.MATCHING_RULES,
            thresholds=list(IOU_THRESHOLDS),
            engines=results,
            images=images,
            missing=missing,
            gate=gate,
        )
        draft.write("report.csv", _eval_csv(report, per_image).encode("utf-8"))
        report.artifacts = draft.artifacts
        return report

    def _change_label(self, parent: str, child: str) -> str:
        try:
            a, b = self._store.get(parent), self._store.get(child)
        except BiaError:
            return ""
        if b.edit_source == "manual-edit":
            if b.edits is not None and b.edits.describe():
                return f"manual-edit {b.edits.describe()}"
            if b.edit is None:
                return "manual-edit"
            e = b.edit
            return f"manual-edit +{e.added_count} −{e.removed_count} ~{e.changed_count}"

        def shown(manifest: RunManifest, key: str, value: Any) -> Any:
            # An automatic parameter (null) is shown with the value the engine used, e.g. diameter 17→25.
            if value is None and key.startswith("params.") and manifest.engine is not None:
                return manifest.engine.effective_params.get(key.removeprefix("params."), value)
            return value

        changes = [
            f"{key.removeprefix('params.').removeprefix('engine.')} "
            f"{_short(shown(a, key, old))}→{_short(shown(b, key, new))}"
            for key, old, new in ((c.key, c.a, c.b) for c in _manifest_diff(a, b)[0])
            if key.startswith("params.") or key == "engine.model_id"
        ]
        if not changes:
            return b.edit_source or ""
        return ", ".join(changes[:2]) + (" …" if len(changes) > 2 else "")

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

    # -- training, model registry, active learning (task_0015) ----------------------------------

    def training_set(self, project: str | None = None) -> TrainingSet:
        """Corrections saved in the Segmentation tab (newest ``manual-edit`` run per image and plane),
        split by image with the fixed seed: an image's place in the order depends only on its key."""
        prefix = _project_prefix(project)
        newest: dict[str, RunSummary] = {}
        for summary in self._store.list():
            if summary.edit_source != "manual-edit" or summary.status != "succeeded":
                continue
            if prefix is not None and not summary.ref.casefold().startswith(prefix):
                continue
            key = _image_key(summary.ref, summary.plane)
            current = newest.get(key)
            if current is None or (summary.created_at, summary.run_id) > (current.created_at, current.run_id):
                newest[key] = summary
        keys = sorted(newest, key=lambda k: hashlib.sha256(f"{TRAINING_SEED}:{k}".encode()).hexdigest())
        val_count = max(1, round(len(keys) * TRAINING_VAL_FRACTION)) if len(keys) >= TRAINING_MIN_IMAGES else 0
        val_keys = set(keys[:val_count])
        images: list[TrainingImage] = []
        for key in sorted(newest):
            manifest = self._store.get(newest[key].run_id)
            edit = manifest.edit
            if edit is None or manifest.parent_run is None:
                continue
            images.append(
                TrainingImage(
                    key=key,
                    ref=manifest.input.ref,
                    image_name=manifest.input.name,
                    plane=manifest.input.plane,
                    correction_run=manifest.run_id,
                    source_run=manifest.parent_run,
                    labels_sha256=edit.labels_sha256,
                    objects=manifest.object_count or 0,
                    edits=edit.added_count + edit.removed_count + edit.changed_count,
                    diameter_px=self._source_diameter(manifest.parent_run),
                    split="val" if key in val_keys else "train",
                )
            )
        digest = hashlib.sha256(
            json.dumps([[i.key, i.labels_sha256, i.split] for i in images], separators=(",", ":")).encode()
        ).hexdigest()
        ready = len(images) >= TRAINING_MIN_IMAGES
        return TrainingSet(
            project=project,
            seed=TRAINING_SEED,
            val_fraction=TRAINING_VAL_FRACTION,
            images=images,
            train_count=sum(1 for i in images if i.split == "train"),
            val_count=sum(1 for i in images if i.split == "val"),
            objects=sum(i.objects for i in images),
            hash=digest,
            ready=ready,
            reason=None
            if ready
            else f"{len(images)} corrected image(s); Teach the model needs at least {TRAINING_MIN_IMAGES}. "
            "Correct images in the Segmentation tab and save them as child runs.",
        )

    def plan_training(self, request: TrainingRequest) -> TrainingPlan:
        """The split, base model and job plan of ``start_training`` without starting it (``bia train --dry-run``)."""
        training_set = self.training_set(request.project)
        base = self._registry.get(self._registry.state().production)
        hp = request.hyperparameters
        return TrainingPlan(
            training_set=training_set,
            base_version=base.version,
            base_model=_describe_version(base),
            cellpose_version=CELLPOSE_PIN,
            hyperparameters=hp,
            device=request.device,
            worker_python=self._training_python(),
            steps=[
                f"Export {len(training_set.images)} corrected images (normalised planes and labels) to the job folder",
                f"Fine-tune {base.version} for {hp.epochs} epochs on {training_set.train_count} train images "
                f"(AdamW, learning rate {hp.learning_rate:g}, weight decay {hp.weight_decay:g}, batch "
                f"{hp.batch_size}) in a worker process, device {request.device}",
                f"Predict the {training_set.val_count} validation images with the candidate and with {base.version}",
                "Score F1 at IoU 0.50-0.95 per image against the corrected labels and apply the frozen promotion gate",
                "Register the result as a candidate in the model registry (a stopped run: a stopped candidate)",
            ],
        )

    def start_training(self, request: TrainingRequest, client: str | None = None) -> TrainingJob:
        """Teach the model (control C21): fine-tune the production model on the TrainingSet in a worker process."""
        plan = self.plan_training(request)
        training_set = plan.training_set
        if not training_set.ready:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                training_set.reason or "The training set is not ready.",
                field="project",
                recovery="Correct more images in the Segmentation tab (Save as child run), then teach the model.",
            )
        engine = self._engines.get("cellpose")
        if not isinstance(engine, RegistryBoundEngine):
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, "The Cellpose engine is not available in this server.")
        resolved = self._registry.resolve(f"{PRODUCTION_MODEL}@{plan.base_version}")
        base_weights = resolved.path if resolved.path is not None else engine.base_weights()
        job = TrainingJob(
            training_id=new_training_id(),
            state="starting",
            created_at=datetime.now(UTC),
            client=client,
            project=request.project,
            base_version=plan.base_version,
            hyperparameters=plan.hyperparameters,
            training_set_hash=training_set.hash,
            train_images=training_set.train_count,
            val_images=training_set.val_count,
            worker_python=plan.worker_python,
        )
        directory = self._training.create(job)

        def prepare() -> None:
            try:
                spec = self._export_training_data(training_set, directory, base_weights, plan.base_version, request)
                self._training.launch(
                    job.training_id,
                    spec,
                    plan.worker_python,
                    lambda done, folder, finished: self._register_candidate(plan, done, folder, finished),
                )
            except BiaError as exc:
                self._training.abandon(job.training_id, exc.message, exc.code)
            except Exception as exc:
                logger.exception("preparing training job %s failed", job.training_id)
                self._training.abandon(job.training_id, f"{type(exc).__name__}: {exc}")

        threading.Thread(target=prepare, name=f"prepare-{job.training_id}", daemon=True).start()
        return self._training.get(job.training_id)

    def training(self, training_id: str) -> TrainingJob:
        return self._training.get(training_id)

    def list_training(self, limit: int = 20) -> list[TrainingJob]:
        _check_limit(limit, 200)
        return self._training.list(limit)

    def training_control(self, training_id: str, action: Literal["pause", "resume", "stop"]) -> TrainingJob:
        """Pause, resume or stop a running training job (stop keeps a checkpoint: a stopped candidate)."""
        return self._training.control(training_id, action)

    def wait_training(self, training_id: str, timeout_s: float = MAX_WAIT_S) -> TrainingJob:
        return self._training.wait(training_id, min(max(float(timeout_s), 0.0), MAX_WAIT_S))

    def models(self) -> ModelsPage:
        """Registry revision, production version, version summaries and the newest training job."""
        state = self._registry.state()
        runs: dict[str, int] = {}
        for summary in self._store.list():
            if summary.engine == "cellpose" and summary.status == "succeeded" and summary.edit_source != "manual-edit":
                version = summary.model_version or BASE_VERSION
                runs[version] = runs.get(version, 0) + 1
        versions = [
            ModelVersionSummary(
                version=v.version,
                status=v.status,
                base_version=v.base_version,
                base_model=v.base_model,
                cellpose_version=v.cellpose_version,
                created_at=v.created_at,
                training_set_hash=v.training_set.hash if v.training_set else None,
                images=len(v.training_set.images) if v.training_set else 0,
                f1_at_50=v.candidate_metrics.f1_at_50 if v.candidate_metrics else None,
                gate_passed=v.gate.passed if v.gate else None,
                runs=runs.get(v.version, 0),
                exported=v.export is not None,
            )
            for v in self._registry.versions()
        ]
        newest = self._training.active() or next(iter(self._training.list(1)), None)
        training = (
            newest.model_copy(update={"log": newest.log[-3:], "history": newest.history[-1:]}) if newest else None
        )
        return ModelsPage(
            revision=state.revision,
            production=state.production,
            auto_train_after=state.auto_train_after,
            versions=versions,
            training=training,
        )

    def model_version(self, version: str) -> ModelVersion:
        return self._registry.get(version)

    def registry_state(self) -> RegistryState:
        return self._registry.state()

    def set_model_status(self, request: ModelStatusRequest, client: str | None = None) -> RegistryState:
        """Promote, reject or roll back (control C22) on the registry revision the caller saw.

        Promotion requires the frozen gate; promotion and rollback change the model of new runs only."""
        state = self._registry.set_status(request.action, request.version, request.expected_revision, client)
        logger.info(
            "registry %s %s by %s: production %s (revision %d)",
            request.action,
            request.version,
            client,
            state.production,
            state.revision,
        )
        self._publish_registry(state)
        return state

    def set_auto_train(self, request: AutoTrainRequest, client: str | None = None) -> RegistryState:
        state = self._registry.set_auto_train(request.after, request.expected_revision, client)
        self._publish_registry(state)
        return state

    def export_model(self, version: str) -> ModelExportInfo:
        """Export a trained version as a bioimage.io package, validated by ``bioimageio.spec`` and self-tested
        by the bioimageio engine on its test tensors."""
        from .engines.bioimageio import BioimageioEngine  # leaf modules, bound at use as in build_app
        from .engines.cellpose_export import PackageMetadata, export_package

        record = self._registry.get(version)
        if version == BASE_VERSION or record.training_set is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "The base model is the published Cellpose nuclei model; only trained versions are exported.",
                field="version",
            )
        engine = self._engines.get("bioimageio")
        tester = engine if isinstance(engine, BioimageioEngine) else BioimageioEngine(self.settings)
        meta = PackageMetadata(
            version=record.version,
            name=f"Cellpose nuclei fine-tuned {record.version}",
            description=f"Cellpose {record.cellpose_version} nuclei network fine-tuned from {record.base_version} on "
            f"{record.training_set.train_count} corrected images (Bioimage Agent Studio model registry).",
            base_model=record.base_model,
            cellpose_version=record.cellpose_version,
            training_set_hash=record.training_set.hash,
            training_data=", ".join(sorted({i.ref.rsplit("/", 1)[0] for i in record.training_set.images})),
            diam_labels=record.diam_labels,
        )
        package = export_package(
            self._registry.weights_path(version),
            self._export_test_image(record),
            meta,
            self._registry.package_dir(version),
        )
        self_test = tester.test_package(package.path)
        info = ModelExportInfo(
            file=str(package.path),
            bytes=package.bytes,
            sha256=package.sha256,
            format_version=package.format_version,
            validation=package.validation,
            self_test=self_test,
            created_at=datetime.now(UTC),
        )
        self._registry.record_export(version, lambda v: v.model_copy(update={"export": info}))
        self._publish_registry(self._registry.state())
        return info

    def model_package_path(self, version: str) -> Path:
        record = self._registry.get(version)
        if record.export is None or not Path(record.export.file).is_file():
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Version {version} has not been exported.",
                field="version",
                recovery="Export it first (Export bioimage.io package).",
            )
        return Path(record.export.file)

    def active_learning(self, limit: int = 12, project: str | None = None) -> ActiveLearningPage:
        """Uncorrected segmentation runs ranked by uncertainty with reasons (Active learning panel)."""
        _check_limit(limit, 50)
        prefix = _project_prefix(project)
        summaries = self._store.list()
        corrected = {_image_key(s.ref, s.plane) for s in summaries if s.edit_source == "manual-edit"}
        newest: dict[str, RunSummary] = {}
        for summary in summaries:
            if summary.engine != "cellpose" or summary.status != "succeeded" or summary.edit_source == "manual-edit":
                continue
            if prefix is not None and not summary.ref.casefold().startswith(prefix):
                continue
            key = _image_key(summary.ref, summary.plane)
            if key in corrected:
                continue
            current = newest.get(key)
            if current is None or (summary.created_at, summary.run_id) > (current.created_at, current.run_id):
                newest[key] = summary
        chosen = sorted(newest.values(), key=lambda s: (s.created_at, s.run_id), reverse=True)[:ACTIVE_MAX_CANDIDATES]
        candidates = [self._active_candidate(s.run_id) for s in chosen]
        return ActiveLearningPage(items=active.rank(candidates, limit), considered=len(candidates), rule=active.RULE)

    # -- object classifier (task_0015) -------------------------------------------------------------

    def train_classifier(self, request: ClassifierTrainRequest, client: str | None = None) -> ClassifierVersion:
        """Train an object classifier from clicked examples (control C23); stored in the skops format."""
        classes = list(request.classes)
        if len(set(classes)) != len(classes):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Class names must be unique.", field="classes")
        features = [
            name if name in classifier.DESCRIPTORS else check_column(name, field="features", units_available=False)
            for name in (request.features or classifier.DEFAULT_FEATURES)
        ]
        ordered = _unique_examples(request.examples, classes, field="examples")
        counts = {name: sum(1 for e in ordered if e.class_name == name) for name in classes}
        classifier.check_examples(classes, counts)
        held: list[ClassifierExample] = []
        if request.held_out_examples is not None:
            held = _unique_examples(request.held_out_examples, classes, field="held_out_examples")
            shared = sorted({e.run_id for e in ordered} & {e.run_id for e in held})
            if shared:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    "Held-out examples must come from runs without training examples; "
                    f"shared: {', '.join(shared[:5])}.",
                    field="held_out_examples",
                    recovery="Split the examples by image: keep every object of a run on one side.",
                )
        x = np.concatenate(
            [self._example_features(ordered, features, field="examples")]
            + ([self._example_features(held, features, field="held_out_examples")] if held else [])
        )
        y = np.asarray([classes.index(e.class_name) for e in [*ordered, *held]], dtype=int)
        mask = np.arange(len(y)) >= len(ordered) if held else None
        result = classifier.fit(x, y, classes, features, held_out=mask)
        classifier_id = f"clf_{secrets.token_hex(6)}"
        directory = self._store.root / CLASSIFIERS_DIR / classifier_id
        directory.mkdir(parents=True)
        size, digest = classifier.save(result.model, directory / "model.skops")
        sklearn_version, skops_version = classifier.versions()
        version = ClassifierVersion(
            classifier_id=classifier_id,
            name=request.name,
            created_at=datetime.now(UTC),
            client=client,
            classes=classes,
            features=features,
            examples=ordered,
            examples_per_class=counts,
            held_out=result.held_out,
            held_out_examples=held or None,
            confusion=result.confusion,
            accuracy=result.accuracy,
            threshold=CLASSIFIER_ACCURACY_THRESHOLD,
            passed=result.accuracy >= CLASSIFIER_ACCURACY_THRESHOLD,
            feature_importance=result.importance,
            seed=classifier.SEED,
            file=ModelWeights(file="model.skops", bytes=size, sha256=digest),
            sklearn_version=sklearn_version,
            skops_version=skops_version,
        )
        # JSON sidecar of classes, features, examples and metrics beside the skops file.
        (directory / "classifier.json").write_text(version.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
        return version

    def classifiers(self) -> list[ClassifierVersion]:
        found: list[ClassifierVersion] = []
        for path in (self._store.root / CLASSIFIERS_DIR).glob("clf_*/classifier.json"):
            try:
                found.append(ClassifierVersion.model_validate_json(path.read_bytes()))
            except (OSError, ValueError):
                logger.warning("classifier record %s is unreadable; skipped", path)
        return sorted(found, key=lambda c: c.created_at, reverse=True)

    def classifier_version(self, classifier_id: str) -> ClassifierVersion:
        if not re.fullmatch(r"clf_[0-9a-f]{12}", classifier_id):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown classifier {classifier_id!r}.", field="classifier_id")
        path = self._store.root / CLASSIFIERS_DIR / classifier_id / "classifier.json"
        try:
            return ClassifierVersion.model_validate_json(path.read_bytes())
        except (OSError, ValueError):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, f"Unknown classifier {classifier_id!r}.", field="classifier_id"
            ) from None

    def apply_classifier(self, request: ClassifierApplyRequest, client: str | None = None) -> ClassifierApplyResult:
        """Classify every object of the runs; the class column appears in their measurements."""
        version = self.classifier_version(request.classifier_id)
        model = classifier.load(
            self._store.root / CLASSIFIERS_DIR / version.classifier_id / "model.skops", version.file.sha256
        )
        results: list[ClassFractions] = []
        for run_id in dict.fromkeys(request.run_ids):
            manifest = self._succeeded(run_id, field="run_ids")
            table = self._table(run_id)
            predicted: list[int] = []
            if len(table):
                features = self._classifier_features(manifest, table, version.features)
                predicted = [int(v) for v in classifier.predict(model, features)]
            record = {
                "classifier_id": version.classifier_id,
                "name": version.name,
                "class_names": version.classes,
                "labels": [int(v) for v in table["label"]],
                "classes": predicted,
                "applied_at": datetime.now(UTC).isoformat(),
                "client": client,
            }
            folder = self._store.root / CLASSES_DIR / run_id
            folder.mkdir(parents=True, exist_ok=True)
            partial = folder / f".{version.classifier_id}.{secrets.token_hex(4)}.partial"
            partial.write_text(json.dumps(record), encoding="utf-8")
            replace_with_retry(partial, folder / f"{version.classifier_id}.json")
            results.append(_fractions(run_id, version.classifier_id, version.classes, predicted))
        return ClassifierApplyResult(classifier_id=version.classifier_id, runs=results)

    def _example_features(
        self, examples: Sequence[ClassifierExample], features: Sequence[str], *, field: str
    ) -> np.ndarray:
        """Feature rows of ``examples`` (grouped by run, as :func:`_unique_examples` orders them)."""
        rows: list[np.ndarray] = []
        for run_id in dict.fromkeys(e.run_id for e in examples):
            manifest = self._succeeded(run_id, field=field)
            table = self._table(run_id)
            labels = [e.label for e in examples if e.run_id == run_id]
            known = set(table["label"].tolist())
            missing = [label for label in labels if label not in known]
            if missing:
                raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Run {run_id} has no objects {missing[:5]}.", field=field)
            rows.append(self._classifier_features(manifest, table, features, rows=labels))
        return np.concatenate(rows)

    def _classifier_features(
        self, manifest: RunManifest, table: pd.DataFrame, features: Sequence[str], rows: Sequence[int] | None = None
    ) -> np.ndarray:
        """Classifier feature rows of a run; image descriptors re-read the run's analysed plane (SHA-256 checked)."""
        if not classifier.needs_image(features):
            return classifier.feature_matrix(table, features, rows=rows)
        try:
            plane = self._cached_plane(manifest)
        except BiaError as exc:
            needed = ", ".join(name for name in features if name in classifier.IMAGE_DESCRIPTORS)
            raise BiaError(
                exc.code,
                f"Classifier features {needed} need the analysed image of run {manifest.run_id}: {exc.message}",
                field="examples" if rows is not None else "run_ids",
                recovery="Restore the original image, or train a classifier on measurement columns only "
                "(features without " + needed + ").",
            ) from exc
        return classifier.feature_matrix(
            table, features, rows=rows, labels=self._store.labels(manifest.run_id), plane=plane
        )

    def class_fractions(self, run_ids: Sequence[str]) -> list[ClassFractions]:
        """Per-run class counts and fractions of the newest classifier applied to each run (Experiment tab)."""
        found: list[ClassFractions] = []
        for run_id in dict.fromkeys(run_ids):
            self._succeeded(run_id, field="run_ids")
            record = self._classification(run_id)
            if record is not None:
                found.append(_fractions(run_id, record["classifier_id"], record["class_names"], record["classes"]))
        return found

    def _classification(self, run_id: str) -> dict[str, Any] | None:
        """The newest classifier result stored for a run (``<runs>/.classes/<run_id>/<classifier>.json``)."""
        newest: tuple[str, dict[str, Any]] | None = None
        for path in (self._store.root / CLASSES_DIR / run_id).glob("clf_*.json"):
            try:
                data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            stamp = str(data.get("applied_at", ""))
            if newest is None or stamp > newest[0]:
                newest = (stamp, data)
        return newest[1] if newest is not None else None

    def _object_classes(self, run_id: str, labels: Sequence[int]) -> ObjectClasses | None:
        record = self._classification(run_id)
        if record is None:
            return None
        mapping = dict(zip(record["labels"], record["classes"], strict=True))
        return ObjectClasses(
            classifier_id=record["classifier_id"],
            name=record["name"],
            class_names=record["class_names"],
            values=[mapping.get(int(label)) for label in labels],
        )

    # -- training internals --------------------------------------------------------------------

    def _training_python(self) -> str:
        return str(self.settings.training_python) if self.settings.training_python else sys.executable

    def _base_version(self) -> ModelVersion:
        from .engines.cellpose import NUCLEI_DIAM_MEAN, NUCLEI_WEIGHTS  # constants only; no Cellpose import

        return ModelVersion(
            version=BASE_VERSION,
            status="production",
            created_at=datetime(2020, 12, 1, tzinfo=UTC),
            base_model=f"Cellpose {CELLPOSE_PIN} nuclei (pretrained)",
            cellpose_version=CELLPOSE_PIN,
            diam_mean=NUCLEI_DIAM_MEAN,
            weights=ModelWeights(file=NUCLEI_WEIGHTS.name, bytes=NUCLEI_WEIGHTS.size, sha256=NUCLEI_WEIGHTS.sha256),
        )

    def _publish_registry(self, state: RegistryState) -> None:
        self.events.publish("registry.changed", state.model_dump(mode="json", by_alias=True, exclude={"history"}))

    def _source_diameter(self, run_id: str) -> float | None:
        """Diameter a Cellpose source run used (the scale its corrected image is evaluated at)."""
        try:
            parent = self._store.get(run_id)
        except BiaError:
            return None
        if parent.engine is None or parent.engine.name != "cellpose":
            return None
        value = parent.engine.effective_params.get("diameter_px")
        return float(value) if isinstance(value, int | float) else None

    def _export_training_data(
        self,
        training_set: TrainingSet,
        directory: Path,
        base_weights: Path,
        base_version: str,
        request: TrainingRequest,
    ) -> dict[str, Any]:
        data = directory / "data"
        production = self._registry.get(base_version)
        items: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}
        for index, image in enumerate(training_set.images):
            manifest = self._store.get(image.correction_run)
            plane = self._read_analysis_plane(manifest)
            normalised, _, _, _ = normalize_plane(plane, manifest.params.norm_low, manifest.params.norm_high)
            stem = f"{image.split}_{index}"
            np.save(data / f"{stem}.image.npy", np.asarray(normalised, dtype=np.float32), allow_pickle=False)
            labels = np.asarray(self._store.labels(image.correction_run), dtype=np.int32)
            np.save(data / f"{stem}.labels.npy", labels, allow_pickle=False)
            items[image.split].append(
                {
                    "key": image.key,
                    "image": str(data / f"{stem}.image.npy"),
                    "labels": str(data / f"{stem}.labels.npy"),
                    "diameter": image.diameter_px,
                }
            )
        defaults = SegmentationParams()
        return {
            "base_weights": str(base_weights),
            "cellpose_version": CELLPOSE_PIN,
            "device": request.device,
            "seed": TRAINING_SEED,
            "diam_mean": self._base_version().diam_mean,
            # A trained production version segments at its diam_labels; the base model estimates the
            # diameter per image (the item's diameter, from its source run).
            "production_diameter": production.diam_labels if production.version != BASE_VERSION else None,
            "hyperparameters": request.hyperparameters.model_dump(),
            "eval": {
                "flow_threshold": defaults.flow_threshold,
                "cellprob_threshold": defaults.cellprob_threshold,
                "min_size_px": defaults.min_size_px,
            },
            "train": items["train"],
            "val": items["val"],
        }

    def _register_candidate(
        self, plan: TrainingPlan, job: TrainingJob, directory: Path, finished: dict[str, Any]
    ) -> ModelVersion:
        """Score the worker's validation predictions and register the candidate (training reader thread)."""
        spec = json.loads((directory / "spec.json").read_text(encoding="utf-8"))
        by_key = {i.key: i for i in plan.training_set.images}
        scores: dict[str, list[evaluation.ImageScore]] = {"production": [], "candidate": []}
        splits = {"production": 0, "candidate": 0}
        merges = {"production": 0, "candidate": 0}
        per_image: list[ImageDelta] = []
        for index, item in enumerate(spec["val"]):
            truth = np.load(item["labels"], allow_pickle=False)
            image = by_key[item["key"]]
            f1: dict[str, float | None] = {}
            for name in ("production", "candidate"):
                predicted = np.load(directory / "pred" / f"{index}.{name}.npy", allow_pickle=False)
                score = evaluation.score_image(truth, predicted)
                scores[name].append(score)
                f1[name] = evaluation.metrics(IOU_THRESHOLDS[0], score.counts[0]).f1
                categories = evaluation.categorize(truth, predicted)
                splits[name] += len(categories.split)
                merges[name] += len(categories.merged)
            candidate_f1, production_f1 = f1["candidate"], f1["production"]
            per_image.append(
                ImageDelta(
                    key=image.key,
                    image_name=image.image_name,
                    ref=image.ref,
                    correction_run=image.correction_run,
                    f1_production=production_f1,
                    f1_candidate=candidate_f1,
                    delta=round(candidate_f1 - production_f1, 6)
                    if candidate_f1 is not None and production_f1 is not None
                    else None,
                )
            )
        production_metrics = model_metrics(scores["production"], splits["production"], merges["production"])
        candidate_metrics = model_metrics(scores["candidate"], splits["candidate"], merges["candidate"])
        gate = promotion_gate(production_metrics, candidate_metrics, per_image)
        stopped = finished.get("status") == "stopped"
        weights = directory / "weights.pt"

        def build(version: str) -> ModelVersion:
            return ModelVersion(
                version=version,
                status="stopped" if stopped else "candidate",
                created_at=datetime.now(UTC),
                base_version=plan.base_version,
                base_model=plan.base_model,
                cellpose_version=CELLPOSE_PIN,
                torch_version=finished.get("torch"),
                device=job.device,
                training_id=job.training_id,
                training_set=plan.training_set,
                hyperparameters=plan.hyperparameters,
                epochs_done=int(finished.get("epochs_done", job.epoch)),
                train_losses=[e.train_loss for e in job.history],
                val_losses=[e.val_loss for e in job.history],
                diam_mean=float(spec["diam_mean"]),
                diam_labels=float(finished["diam_labels"]) if finished.get("diam_labels") else None,
                weights=ModelWeights(file="weights.pt", bytes=weights.stat().st_size, sha256=sha256_file(weights)),
                production_metrics=production_metrics,
                candidate_metrics=candidate_metrics,
                per_image=per_image,
                gate=gate,
                seconds=float(finished.get("seconds", 0.0)),
            )

        record = self._registry.register(build, weights, job.client)
        self._publish_registry(self._registry.state())
        return record

    def _export_test_image(self, record: ModelVersion) -> np.ndarray:
        assert record.training_set is not None
        image = next((i for i in record.training_set.images if i.split == "val"), record.training_set.images[0])
        manifest = self._store.get(image.correction_run)
        normalised, _, _, _ = normalize_plane(
            self._read_analysis_plane(manifest), manifest.params.norm_low, manifest.params.norm_high
        )
        return normalised

    def _active_candidate(self, run_id: str) -> active.Candidate:
        manifest = self._store.get(run_id)
        engine = manifest.engine
        signals = (engine.effective_params.get("uncertainty") if engine else None) or {}
        table = self._table(run_id)
        findings = self._qc(run_id, manifest)
        flagged = sum(len(f.labels) for f in findings if f.flag in ("over_split_candidate", "under_merge_candidate"))
        return active.Candidate(
            run_id=run_id,
            ref=manifest.input.ref,
            image_name=manifest.input.name,
            model_version=engine.model_version if engine else None,
            mean_cellprob=signals.get("mean_cellprob"),
            mean_flow_error=signals.get("mean_flow_error"),
            baseline_f1=self._baseline_agreement(manifest),
            areas=[float(v) for v in table["area_px"]],
            qc_split_merge=flagged,
        )

    def _baseline_agreement(self, manifest: RunManifest) -> float | None:
        """F1 at IoU 0.5 between the run's labels and the baseline engine on the same plane (cached per run)."""
        engine = self._engines.get("baseline")
        if engine is None or manifest.input.shape[0] * manifest.input.shape[1] > ACTIVE_BASELINE_MAX_PIXELS:
            return None

        def compute() -> float:
            plane = self._cached_plane(manifest)
            normalised, _, _, _ = normalize_plane(plane, manifest.params.norm_low, manifest.params.norm_high)
            params = SegmentationParams(engine="baseline", min_size_px=manifest.params.min_size_px)
            output = engine.segment(normalised, params, CancelToken(), lambda _fraction: None)
            stats = evaluation.match_stats(self._store.labels(manifest.run_id), np.asarray(output.labels))
            return float(stats.f1 or 0.0)

        try:
            return self._agreement.get_or_load(manifest.run_id, compute)
        except BiaError as exc:
            logger.info("baseline agreement of %s skipped: %s", manifest.run_id, exc.message)
            return None

    def _auto_train(self) -> None:
        """Start training when auto-train is on and enough new corrections arrived (server process only)."""
        try:
            state = self._registry.state()
            if state.auto_train_after is None or self._training.active() is not None:
                return
            seen: set[str] = set()
            for job in self._training.list(200):
                if job.version is None:
                    continue
                record = self._registry.get(job.version)
                if record.training_set is not None:
                    seen.update(i.correction_run for i in record.training_set.images)
                    break
            training_set = self.training_set()
            new = [i for i in training_set.images if i.correction_run not in seen]
            if training_set.ready and len(new) >= state.auto_train_after:
                logger.info("auto-train: %d new corrections (threshold %d)", len(new), state.auto_train_after)
                self.start_training(TrainingRequest(), client="auto-train")
        except BiaError as exc:
            logger.info("auto-train skipped: %s", exc.message)

    # -- MCP traffic ------------------------------------------------------------------------

    def record_mcp_call(self, record: McpCallRecord, exchange: McpExchange | None = None) -> None:
        with self._mcp_lock:
            self._mcp_calls.append(record)
            if exchange is not None:
                self._mcp_exchanges[record.call_id] = exchange
                while len(self._mcp_exchanges) > MCP_EXCHANGES_KEPT:
                    self._mcp_exchanges.popitem(last=False)
        self.events.publish("mcp.call", record)

    def mcp_call_detail(self, call_id: str) -> McpCallDetail:
        """One recorded call with its request and response bodies while they are kept (Tool call inspector)."""
        with self._mcp_lock:
            record = next((c for c in reversed(self._mcp_calls) if c.call_id == call_id), None)
            exchange = self._mcp_exchanges.get(call_id)
        if record is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Call {call_id!r} is not in the MCP traffic log.",
                field="call_id",
                recovery=f"Choose one of the last {MCP_CALLS_KEPT} calls from GET /api/mcp/calls.",
            )
        return McpCallDetail(call=record, exchange=exchange)

    def mcp_client_seen(self, session_id: str, client: str | None, transport: McpTransport) -> None:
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

    # -- built-in assistant (task_0009) ----------------------------------------------------

    async def attach_assistant_tools(self, caller: ToolCaller) -> None:
        """Give the assistant its MCP session (opened by the HTTP interface on the product MCP server)."""
        await self.assistant.attach(caller)

    def detach_assistant_tools(self) -> None:
        """Forget the assistant's MCP session (the server is stopping)."""
        self.assistant.detach()

    async def run_assistant_turn(self, conversation_id: str, turn_id: str) -> None:
        """Answer a registered question (tool calls through the MCP session); never raises."""
        await self.assistant.run_turn(conversation_id, turn_id)

    def assistant_status(self) -> AssistantStatus:
        return self.assistant.status()

    def create_conversation(self) -> Conversation:
        return self.assistant.create()

    def conversation(self, conversation_id: str) -> Conversation:
        return self.assistant.get(conversation_id)

    def ask(self, conversation_id: str, request: AssistantMessageRequest) -> tuple[Conversation, str]:
        """Register a question; the caller runs ``run_assistant_turn(conversation_id, turn_id)`` on its event loop."""
        return self.assistant.begin_turn(conversation_id, request)

    def transcript(self, conversation_id: str) -> Transcript:
        conversation = self.assistant.get(conversation_id)
        provider = self.assistant.provider
        return build_transcript(
            conversation,
            product=PRODUCT_NAME,
            version=__version__,
            endpoint=provider.endpoint if provider is not None else "",
            local=provider.local if provider is not None else False,
        )

    def transcript_markdown(self, conversation_id: str) -> str:
        return render_markdown(self.transcript(conversation_id))

    # -- internals ----------------------------------------------------------------------------

    def _tracking_backlog(self) -> list[tuple[RunManifest, Path]]:
        """The newest stored runs with their folders, for MLflow reconciliation (runs on the tracker thread)."""
        backlog: list[tuple[RunManifest, Path]] = []
        for summary in self._store.list()[:MAX_TRACKING_SYNC]:
            try:
                backlog.append((self._store.get(summary.run_id), self._store.run_dir(summary.run_id)))
            except BiaError:
                continue  # removed meanwhile
        return backlog

    def _run_job(self, context: JobContext) -> JobOutcome:
        manifest = self._pipeline.run(context)
        if self.settings.mlflow_uri:
            self._tracker.log_run(manifest, self._store.run_dir(manifest.run_id))  # queued; never fails the run
        if manifest.status == "succeeded":
            return JobOutcome(succeeded=True, object_count=manifest.object_count)
        return JobOutcome(succeeded=False, error=manifest.error)

    def _on_run_created(self, summary: RunSummary) -> None:
        self.events.publish("run.created", summary)
        if self._watching and summary.edit_source == "manual-edit" and summary.status == "succeeded":
            threading.Thread(target=self._auto_train, name="auto-train", daemon=True).start()

    def _on_runs_removed(self, run_ids: list[str]) -> None:
        with self._usage_lock:
            self._usage = None
        self.events.publish("run.deleted", RunsDeleted(run_ids=run_ids))

    def _validate_request(self, request: SegmentRequest) -> None:
        self._check_engine(request.params.engine)
        if request.params.engine == "cellpose" and isinstance(self._engines.get("cellpose"), RegistryBoundEngine):
            self._registry.resolve(request.params.model)  # unknown versions fail before queueing
        if request.parent_run is not None:
            self._run_or_error(request.parent_run, field="parent_run")
        with self._sources.lease(request.ref) as source:
            meta = source.metadata()
            resolved = resolve_plane(meta, request.plane)
            check_plane_size(meta, resolved.level, self.settings)

    def _check_engine(self, engine_name: str) -> None:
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
        """The run's raw analysis plane, or ``None`` when :meth:`_read_analysis_plane` fails.

        Runs do not store the raw plane; without it the low-contrast QC rule is skipped.
        """
        try:
            return self._cached_plane(manifest)
        except BiaError as exc:
            logger.info("QC of %s without intensity: %s", manifest.run_id, exc.message)
            return None

    def _cached_plane(self, manifest: RunManifest) -> np.ndarray:
        """:meth:`_read_analysis_plane`, cached by plane SHA-256 (callers must not modify it)."""
        return self._planes.get_or_load(manifest.input.array_sha256, lambda: self._read_analysis_plane(manifest))

    def _read_analysis_plane(self, manifest: RunManifest) -> np.ndarray:
        """The run's raw analysis plane, re-read from its source only if it still has the recorded SHA-256."""
        record = manifest.input
        try:
            with self._sources.lease(record.ref) as source:
                plane = np.asarray(
                    source.read_plane(record.plane.t, record.plane.c, record.z_resolved, record.plane.level)
                )
        except BiaError:
            raise
        except Exception as exc:
            logger.warning("reading the plane of %s failed", manifest.run_id, exc_info=True)
            raise BiaError(
                ErrorCode.SOURCE_INVALID,
                f"Reading the analysed plane of {record.ref} failed: {type(exc).__name__}: {exc}",
                field="ref",
            ) from exc
        if plane.shape != tuple(record.shape) or plane_sha256(plane) != record.array_sha256:
            raise BiaError(
                ErrorCode.SOURCE_INVALID,
                f"The analysed plane of {record.ref} changed since run {manifest.run_id} (SHA-256 differs).",
                field="ref",
                recovery="Restore the original image; measurements need the plane the run analysed.",
            )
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


_NUCLEI_CHANNEL = re.compile(r"\b(?:dapi|hoechst\d*|h2b|draq\d*|dna|nucle(?:i|ar|us))\b", re.IGNORECASE)
_MARKER_CHANNEL = re.compile(r"\b(?:ki[ -]?67|fkhr|marker)\b", re.IGNORECASE)
_CYTOPLASM_CHANNEL = re.compile(r"\b(?:cytoplasm(?:ic)?|phalloidin|actin|tubulin)\b", re.IGNORECASE)
_FLUORESCENT_LABEL = re.compile(r"\b(?:e?gfp|fitc|af[ -]?\d+|alexa[ -]?(?:fluor[ -]?)?\d+)\b", re.IGNORECASE)


def _detected_channels(metadata: ImageMetadata) -> list[DetectedChannel]:
    channels = []
    for channel in metadata.channels:
        name = channel.name
        if _NUCLEI_CHANNEL.search(name):
            role, confidence, reason = "nuclei", "high", "Channel name identifies a nuclear stain or target."
        elif _CYTOPLASM_CHANNEL.search(name):
            role, confidence, reason = "cytoplasm", "high", "Channel name identifies a cytoplasmic stain or target."
        elif _MARKER_CHANNEL.search(name):
            role, confidence, reason = "marker", "high", "Channel name identifies a marker target."
        elif _FLUORESCENT_LABEL.search(name):
            role, confidence, reason = "marker", "low", "Fluorophore is named but its target needs confirmation."
        else:
            role, confidence, reason = "unknown", "low", "Channel metadata does not identify a role."
        channels.append(
            DetectedChannel(index=channel.index, name=name, role=role, confidence=confidence, reason=reason)
        )
    return channels


def scan_folder(settings: Settings, folder: str) -> DetectionReport:
    """Read metadata through the production source readers without opening an App store."""
    from .sources import resolve_source, scan_local_images

    def inspect_local(ref: str) -> ImageMetadata:
        source = resolve_source(ref, settings)
        try:
            return source.metadata()
        finally:
            source.close()

    relative, listed, skipped = scan_local_images(settings, folder)
    fields: list[DetectedField] = []
    mappings: list[PlateImportItem] = []
    formats: dict[ImageFormat, int] = {}
    for entry in listed:
        path = entry.ref.removeprefix("file:")
        if entry.format in {"oir", "vsi"}:
            # The existing reader may start Java and resolve Maven artifacts.
            skipped.append(
                SkippedFile(path=path, reason="This format needs Bio-Formats, which the folder preview does not start.")
            )
            continue
        try:
            metadata = inspect_local(entry.ref)
        except BiaError as exc:
            skipped.append(SkippedFile(path=path, reason=f"{exc.code.value}: {exc.message}"))
            continue
        well = normalize_well(metadata.well) if metadata.well else None
        mapping = PlateImportItem(ref=entry.ref, name=entry.name, format=metadata.format)
        if well:
            mapping.well, mapping.source = well, "metadata"
        elif inferred := well_from_name(entry.name, max(PLATE_FORMATS)):
            mapping.well, mapping.field, mapping.source = inferred[0], inferred[1], "filename"
        mappings.append(mapping)
        fields.append(
            DetectedField(
                ref=entry.ref,
                name=entry.name,
                format=metadata.format,
                channels=_detected_channels(metadata),
                pixel_size=metadata.pixel_size,
                size_z=metadata.size_z,
                size_y=metadata.size_y,
                size_x=metadata.size_x,
            )
        )
        formats[metadata.format] = formats.get(metadata.format, 0) + 1

    assign_fields(mappings)
    for detected, mapping in zip(fields, mappings, strict=True):
        detected.well, detected.field, detected.well_source = mapping.well, mapping.field, mapping.source
    wells = {field.well for field in fields if field.well}
    plate_format = next((size for size in PLATE_FORMATS if wells == set(plate_wells(size))), None)
    warnings: list[DetectionWarning] = []
    if not fields:
        warnings.append(DetectionWarning(code="empty", message="No readable microscopy fields found."))
    if wells and plate_format is None:
        warnings.append(
            DetectionWarning(code="incomplete_plate", message="Mapped wells do not identify a complete standard plate.")
        )
    if fields and any(field.well is None for field in fields):
        warnings.append(
            DetectionWarning(code="unmapped_wells", message="Some fields have no well in their metadata or file name.")
        )
    if any(field.pixel_size is None for field in fields):
        warnings.append(
            DetectionWarning(
                code="unknown_pixel_size",
                message="Pixel size is missing from some source metadata. Measurements on those fields use pixels.",
            )
        )
    if any(channel.confidence == "low" for field in fields for channel in field.channels):
        warnings.append(DetectionWarning(code="confirm_channels", message="Some channel roles need confirmation."))
    if any(field.size_z > 1 for field in fields):
        warnings.append(
            DetectionWarning(
                code="multiple_z", message="Multiple Z planes were found. Best focus has not been measured."
            )
        )

    return DetectionReport(
        folder=relative,
        formats=dict(sorted(formats.items())),
        plate_format=plate_format,
        fields=fields,
        skipped=sorted(skipped, key=lambda item: (item.path.casefold(), item.path)),
        warnings=warnings,
    )


def check_layout_csv(csv_text: str, plate_format: int) -> None:
    """Validate a well-to-condition layout CSV before any state is written (raises BiaError)."""
    parse_layout_csv(csv_text, plate_format)


def detection_digest(report: DetectionReport) -> str:
    return hashlib.sha256(report.model_dump_json(by_alias=True).encode()).hexdigest()


def quick_params(settings: Settings, diameter_px: float | None = None) -> SegmentationParams:
    """Segmentation parameters of a quick analysis (the engine defaults on the configured device)."""
    return SegmentationParams(device=settings.device, diameter_px=diameter_px)


def _quick_analysis(
    settings: Settings,
    report: DetectionReport,
    recipe: QuickPreset,
    nuclear: int,
    marker: int | None,
    custom: CustomQuickSettings | None = None,
    *,
    second: int | None = None,
) -> ExperimentAnalysis:
    best_focus = any(field.size_z > 1 for field in report.fields)
    return ExperimentAnalysis(
        nuclear_channel=nuclear,
        marker_channel=marker,
        second_marker_channel=second,
        z=None if best_focus else 0,
        best_focus=best_focus,
        preset=recipe,
        params=quick_params(settings, custom.diameter_px if custom else None),
        ring_px=custom.ring_px if custom else 5,
        positive_threshold=custom.positive_threshold if custom else None,
    )


def plan_quick_analysis(
    settings: Settings, folder: str, preset: str, custom: CustomQuickSettings | None = None
) -> QuickAnalysisPlan:
    """Produce existing Batch and Experiment payloads for a read-only quick plan."""
    recipe = quick_preset(preset, custom)
    report = scan_folder(settings, folder)
    if not report.fields:
        reason = f" First skipped input: {report.skipped[0].reason}" if report.skipped else ""
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"No readable microscopy images were found in the selected folder.{reason}",
            field="folder",
            recovery="Select a data-root folder containing supported microscopy images.",
        )

    channel_maps: set[tuple[int, int | None, int | None]] = set()
    marker_count = 2 if recipe.metric == "colocalization" else int(recipe.requires_marker)
    for detected in report.fields:
        nuclei = [
            channel.index for channel in detected.channels if channel.role == "nuclei" and channel.confidence == "high"
        ]
        markers = [
            channel.index for channel in detected.channels if channel.role == "marker" and channel.confidence == "high"
        ]
        if len(nuclei) != 1 or (marker_count and (len(markers) != marker_count or nuclei[0] in markers)):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"{detected.name}: {recipe.id} needs unambiguous channel roles.",
                field="preset",
                recovery="Check the channel names in source metadata. The marker must name its biological target.",
            )
        markers.sort()
        channel_maps.add((nuclei[0], markers[0] if marker_count else None, markers[1] if marker_count == 2 else None))
    if len(channel_maps) != 1:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "Channel indices differ between fields.",
            field="preset",
            recovery="Choose a folder with the same nuclei and marker channel order in every image.",
        )
    nuclear, marker, second = channel_maps.pop()
    analysis = _quick_analysis(settings, report, recipe, nuclear, marker, custom, second=second)
    return QuickAnalysisPlan(
        detection=report,
        preset=recipe.id,
        preset_version=recipe.version,
        metric=recipe.metric,
        batch=BatchRequest(
            refs=[field.ref for field in report.fields],
            plane=PlaneSelection(c=nuclear, z=analysis.z),
            best_focus=analysis.best_focus,
            params=analysis.params,
        ),
        analysis=analysis,
        estimate=estimate_quick_run(settings, len(report.fields), field_area(report.fields), analysis.params),
    )


def build_app(
    settings: Settings | None = None,
    *,
    start_worker: bool = True,
    watch_store: bool = False,
    source_resolver: SourceResolver | None = None,
    image_finder: ImageFinder | None = None,
    engines: Mapping[str, SegmentationEngine] | None = None,
    renderer: Renderer | None = None,
    tracker: Tracker | None = None,
    agent_provider: AgentProvider | None = None,
    ci: GitHubCi | None = None,
    environ: Mapping[str, str] | None = None,
    sample_telemetry: bool | None = None,
) -> App:
    """Build the process's App. Collaborators default to the production modules.

    The server (``watch_store``) also samples resource telemetry in the background
    unless ``sample_telemetry`` says otherwise; ``environ`` (default: this process's
    environment) tells the Deploy & CI tab where the process runs.
    """
    settings = settings or Settings()
    agent_hint = None
    if agent_provider is None:
        agent_hint = configuration_hint(settings)
        agent_provider = build_provider(settings)
    if ci is None:
        token = settings.github_token.get_secret_value() if settings.github_token is not None else None
        ci = GitHubCi(settings.github_repo, token, settings.github_workflow, offline=settings.offline)
    if source_resolver is None or image_finder is None:
        from . import sources  # outer module, bound here at composition time

        source_resolver = source_resolver or sources.resolve_source
        image_finder = image_finder or sources.find_images
    if engines is None:
        from .engines import create_engines

        engines = create_engines(settings, gpu_driver=gpu_driver_version)
    if tracker is None:
        from .tracking import create_tracker  # outer module: MLflow is an optional extra

        tracker = create_tracker(settings)
    return App(
        settings,
        source_resolver=source_resolver,
        image_finder=image_finder,
        engines=engines,
        renderer=renderer or default_renderer(),
        tracker=tracker,
        ci=ci,
        environ=os.environ if environ is None else environ,
        start_worker=start_worker,
        watch_store=watch_store,
        agent_provider=agent_provider,
        agent_hint=agent_hint,
        sample_telemetry=watch_store if sample_telemetry is None else sample_telemetry,
    )


ENGINE_ORDER: tuple[str, ...] = ("baseline", "cellpose", "bioimageio")
GATE_RULE = (
    "Frozen before the first F3 run: cellpose F1 at IoU 0.5 must exceed the baseline F1 at IoU 0.5 "
    "on the same images (floor = baseline)."
)
MAX_LINEAGE_NODES = 200
MAX_DIFF_ENTRIES = 40
MAX_TRACKING_RUNS = 200
MAX_TRACKING_SYNC = 1000  # newest stored runs reconciled with MLflow at server start
_DIFF_EXCLUDED = ("schema", "run_id", "client", "created_at", "finished_at", "timings", "artifacts")
_DIFF_VALUE_CHARS = 120


def _read_small_text(path: str) -> str | None:
    """Contents of a small marker file (at most 4 KiB), or None when it cannot be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read(4096)
    except OSError:
        return None


def _project_prefix(project: str | None) -> str | None:
    """Case-folded ``file:<project>/`` for a data-root folder (projects arrive with task_0013); ``None`` = all
    images. Matching ignores case, as the data-root file systems of the product (Windows, macOS) do."""
    if project is None or not project.strip():
        return None
    folder = project.strip().replace("\\", "/").strip("/")
    if not folder or ".." in folder.split("/"):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Invalid project folder {project!r}.", field="project")
    return f"file:{folder}/".casefold()


def _image_key(ref: str, plane: PlaneSelection) -> str:
    return f"{ref}#t{plane.t}c{plane.c}z{plane.z if plane.z is not None else 'mid'}l{plane.level}"


def _describe_version(version: ModelVersion) -> str:
    if version.version == BASE_VERSION:
        return version.base_model
    return f"{version.version}: fine-tuned from {version.base_version} ({version.base_model})"


def _unique_examples(
    examples: Sequence[ClassifierExample], classes: Sequence[str], *, field: str
) -> list[ClassifierExample]:
    """Examples with listed classes, one per object (the last click wins), grouped by run in run-ID order."""
    unique: dict[tuple[str, int], ClassifierExample] = {}
    for example in examples:
        if example.class_name not in classes:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, f"Example class {example.class_name!r} is not listed.", field=field
            )
        unique[(example.run_id, example.label)] = example
    run_ids = sorted({e.run_id for e in unique.values()})
    return [e for run_id in run_ids for e in unique.values() if e.run_id == run_id]


def _fractions(run_id: str, classifier_id: str, class_names: Sequence[str], classes: Sequence[int]) -> ClassFractions:
    counts = [sum(1 for c in classes if c == index) for index in range(len(class_names))]
    total = len(classes)
    return ClassFractions(
        run_id=run_id,
        classifier_id=classifier_id,
        class_names=list(class_names),
        counts=counts,
        fractions=[round(n / total, 6) if total else 0.0 for n in counts],
        total=total,
    )


def _result_params(params: SegmentationParams) -> dict[str, Any]:
    """The parameters that define a segmentation result (the compute device does not)."""
    return params.model_dump(mode="json", exclude={"device"})


def _check_same_params(manifests: Iterable[RunManifest]) -> None:
    """One evaluation scores each engine with one parameter set."""
    first: dict[str, RunManifest] = {}
    for manifest in manifests:
        other = first.setdefault(manifest.params.engine, manifest)
        a, b = _result_params(other.params), _result_params(manifest.params)
        if a != b:
            changed = ", ".join(k for k in a if a[k] != b[k])
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Runs {other.run_id} and {manifest.run_id} segment with different {manifest.params.engine} "
                f"parameters ({changed}).",
                field="runs",
                recovery="Pass runs made with the same parameters per engine (bia compare shows the difference).",
            )


def _flatten(value: object, prefix: str, out: dict[str, object]) -> None:
    if isinstance(value, dict) and value:
        for key, item in value.items():
            _flatten(item, f"{prefix}.{key}" if prefix else str(key), out)
    else:
        out[prefix] = value


def _manifest_diff(a: RunManifest, b: RunManifest) -> tuple[list[ManifestChange], int]:
    """Changed dotted keys between two manifests (identity and caller, timing and artifact hashes excluded)."""
    flat_a: dict[str, object] = {}
    flat_b: dict[str, object] = {}
    _flatten(a.model_dump(mode="json", by_alias=True, exclude=set(_DIFF_EXCLUDED)), "", flat_a)
    _flatten(b.model_dump(mode="json", by_alias=True, exclude=set(_DIFF_EXCLUDED)), "", flat_b)
    keys = sorted(set(flat_a) | set(flat_b), key=_diff_order)
    changes = [
        ManifestChange(key=k, a=_clip(flat_a.get(k)), b=_clip(flat_b.get(k)))
        for k in keys
        if flat_a.get(k) != flat_b.get(k)
    ]
    return changes, len(keys) - len(changes)


def _diff_order(key: str) -> tuple[int, str]:
    for rank, prefix in enumerate(("params.", "engine.", "input.", "parent_run", "edit_source", "object_count")):
        if key.startswith(prefix):
            return rank, key
    return 9, key


def _clip(value: object) -> object:
    if isinstance(value, str) and len(value) > _DIFF_VALUE_CHARS:
        return value[: _DIFF_VALUE_CHARS - 1] + "…"
    if isinstance(value, list | dict):
        text = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        return value if len(text) <= _DIFF_VALUE_CHARS else text[: _DIFF_VALUE_CHARS - 1] + "…"
    return value


def _short(value: object) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return "—" if value is None else str(value)


def _engine_result(
    engine: str,
    counts: list[evaluation.Counts],
    objects: tuple[int, int],
    images: list[ImageEvaluation],
    selected: Mapping[tuple[str, str], RunManifest],
) -> EngineEvaluation:
    points = [evaluation.metrics(t, c) for t, c in zip(IOU_THRESHOLDS, counts, strict=True)]
    first = next(m for (e, _), m in selected.items() if e == engine)
    at_75 = points[IOU_THRESHOLDS.index(0.75)]
    return EngineEvaluation(
        engine=engine,  # type: ignore[arg-type]  # from ENGINE_ORDER
        model_id=first.engine.model_id if first.engine else first.params.model,
        params=first.params.model_copy(),
        images=len(images),
        runs=[i.run_id for i in images],
        gt_objects=objects[0],
        pred_objects=objects[1],
        thresholds=points,
        f1_at_50=points[0].f1,
        ap_at_50=points[0].ap,
        ap_at_75=at_75.ap,
        precision_at_50=points[0].precision,
        recall_at_50=points[0].recall,
        mean_matched_iou=evaluation.mean_iou(counts[0]),
    )


def _frozen_gate(results: Sequence[EngineEvaluation], image_count: int) -> FrozenGate:
    by_engine = {r.engine: r for r in results}
    floor, candidate = by_engine.get("baseline"), by_engine.get("cellpose")
    complete = floor is not None and candidate is not None and floor.images == candidate.images == image_count
    passed = None
    if complete and floor.f1_at_50 is not None and candidate.f1_at_50 is not None:  # type: ignore[union-attr]
        passed = candidate.f1_at_50 > floor.f1_at_50  # type: ignore[union-attr]
    return FrozenGate(
        rule=GATE_RULE,
        floor_engine="baseline",
        candidate_engine="cellpose",
        floor_f1=floor.f1_at_50 if floor else None,
        candidate_f1=candidate.f1_at_50 if candidate else None,
        passed=passed,
    )


def _eval_csv(report: EvalReport, per_image: Sequence[tuple[ImageEvaluation, Sequence[evaluation.Counts]]]) -> str:
    """Tidy long table: one row per engine or image result and IoU threshold."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    models = {e.engine: e.model_id for e in report.engines}
    for result in report.engines:
        for point in result.thresholds:
            writer.writerow(_csv_row("engine", result.engine, result.model_id, "", "", point))
    for image, counts in per_image:
        for threshold, count in zip(report.thresholds, counts, strict=True):
            point = evaluation.metrics(threshold, count)
            writer.writerow(_csv_row("image", image.engine, models.get(image.engine), image.image, image.run_id, point))
    return buffer.getvalue()


_CSV_COLUMNS = (
    "scope",
    "engine",
    "model_id",
    "image",
    "run_id",
    "iou_threshold",
    "tp",
    "fp",
    "fn",
    "precision",
    "recall",
    "f1",
    "ap",
)


def _csv_row(
    scope: str, engine: str, model_id: str | None, image: str, run_id: str, point: ThresholdMetrics
) -> list[object]:
    return [
        scope,
        engine,
        model_id or "",
        image,
        run_id,
        f"{point.iou:.2f}",
        point.tp,
        point.fp,
        point.fn,
        *("" if v is None else f"{v:.6f}" for v in (point.precision, point.recall, point.f1, point.ap)),
    ]


# --------------------------------------------------------------------------- helpers


def _display_range(manifest: RunManifest, plane: np.ndarray | None) -> tuple[float, float] | None:
    """The run's normalisation range (its display contrast), or the same percentiles of ``plane``."""
    normalization = manifest.engine.effective_params.get("normalization") if manifest.engine else None
    if isinstance(normalization, dict):
        low, high = normalization.get("low_value"), normalization.get("high_value")
        if isinstance(low, int | float) and isinstance(high, int | float) and high > low:
            return float(low), float(high)
    if plane is None:
        return None
    finite = plane[np.isfinite(plane)] if plane.dtype.kind == "f" else plane
    if finite.size == 0:
        return None
    low, high = (float(v) for v in np.percentile(finite, [manifest.params.norm_low, manifest.params.norm_high]))
    return (low, high) if high > low else (low, low + 1.0)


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
    return [column_summary(table, column) for column in columns]


def _saved_filter_name(name: str) -> str:
    """Trimmed name with inner white space collapsed; it must fit one URL path segment of the REST routes."""
    clean = " ".join(name.split())
    if not 1 <= len(clean) <= SAVED_FILTER_NAME_MAX or any(not ch.isprintable() for ch in clean):
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"A filter name has 1 to {SAVED_FILTER_NAME_MAX} printable characters.",
            field="name",
        )
    if "/" in clean or "\\" in clean or clean in {".", ".."}:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "A filter name cannot contain '/' or '\\' or be '.' or '..'.",
            field="name",
            recovery="Choose another name, e.g. 'Large solid'.",
        )
    return clean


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


def _otsu_component_diameter(image: np.ndarray) -> tuple[float, int]:
    """Median equivalent diameter (px) of the Otsu foreground components of a normalised plane, and their count."""
    from scipy import ndimage  # loaded on the first estimate without Cellpose
    from skimage.filters import threshold_otsu

    clipped = np.clip(np.nan_to_num(image, nan=0.0), 0.0, 1.0)
    if not float(clipped.max()) > float(clipped.min()):
        return math.nan, 0
    foreground = ndimage.binary_fill_holes(clipped > float(threshold_otsu(clipped)))
    components, count = ndimage.label(foreground)
    if count == 0:
        return math.nan, 0
    areas = np.bincount(components.ravel())[1:]
    areas = areas[areas >= 15]
    if areas.size == 0:
        return math.nan, 0
    return float(np.median(2.0 * np.sqrt(areas / math.pi))), int(areas.size)
