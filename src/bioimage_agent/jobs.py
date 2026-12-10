"""Job manager: one compute worker thread, a bounded queue, cancellation and idempotency.

At most one job runs and at most ``capacity`` jobs wait. A full queue raises
``BUSY`` with ``retry_after_s``. Cancelling a queued job is immediate; a
running job sees its :class:`CancelToken` at the next stage boundary. Every
state change is persisted atomically to ``<records_dir>/<job_id>.json``; at
start-up, unfinished records whose owner process is gone become ``cancelled``
with the message "server restart".

Events (through the ``publish`` callback): ``job.created`` on submit,
``job.updated`` on start, stage changes, every finished stage (its timing),
cancel requests, queue movement, progress and tile progress (at most every
``progress_interval_s``; the first and the last tile report of a grid always),
``job.finished`` on every terminal state. While a tile grid is in progress the
tile reports carry the progress, so each event pairs the tile count with the
progress reported for it.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from .domain.errors import BiaError, ErrorCode, ErrorPayload
from .domain.ports import CancelToken
from .domain.types import (
    STAGES,
    EventType,
    JobInfo,
    JobState,
    QueueStatus,
    SegmentRequest,
    Stage,
    StageTiming,
    TileProgress,
)

logger = logging.getLogger(__name__)

JOB_ID_RE = re.compile(r"^job_[0-9a-f]{12}$")
MAX_WAIT_S = 30.0
PROGRESS_INTERVAL_S = 0.1
HISTORY_LIMIT = 200
DEFAULT_JOB_SECONDS = 10.0
RESTART_MESSAGE = "server restart"
STALE_TMP_S = 60.0
CANCEL_MESSAGE = "Cancelled by request."
RECORD_VERSION = 1

TERMINAL_STATES: frozenset[JobState] = frozenset({"succeeded", "failed", "cancelled"})

# Share of overall progress per stage; segmentation dominates the cost.
STAGE_WEIGHTS: dict[Stage, float] = {
    "fetch": 0.10,
    "normalize": 0.05,
    "segment": 0.60,
    "postprocess": 0.05,
    "measure": 0.15,
    "write": 0.05,
}
_STAGE_START: dict[Stage, float] = {}
_acc = 0.0
for _stage in STAGES:
    _STAGE_START[_stage] = _acc
    _acc += STAGE_WEIGHTS[_stage]
del _acc, _stage


def new_job_id() -> str:
    return f"job_{secrets.token_hex(6)}"


def canonical_request(request: SegmentRequest) -> str:
    """Canonical JSON of the request arguments that an idempotency key is bound to."""
    data = request.model_dump(mode="json", by_alias=True, exclude={"idempotency_key"})
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class JobOutcome:
    """What a runner reports for a job that was not cancelled."""

    succeeded: bool
    object_count: int | None = None
    error: ErrorPayload | None = None


@dataclass(eq=False)
class _Job:
    job_id: str
    run_id: str
    request: SegmentRequest
    client: str | None
    created_at: datetime
    owner: str
    state: JobState = "queued"
    stage: Stage | None = None
    progress: float = 0.0
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested: bool = False
    object_count: int | None = None
    error: ErrorPayload | None = None
    token: CancelToken = field(default_factory=CancelToken)
    last_publish: float = 0.0
    timings: list[StageTiming] = field(default_factory=list)
    tiles: TileProgress | None = None


class JobContext:
    """The running job as seen by the runner (compute worker thread)."""

    def __init__(self, manager: JobManager, job: _Job) -> None:
        self._manager = manager
        self._job = job

    @property
    def job_id(self) -> str:
        return self._job.job_id

    @property
    def run_id(self) -> str:
        return self._job.run_id

    @property
    def request(self) -> SegmentRequest:
        return self._job.request

    @property
    def client(self) -> str | None:
        return self._job.client

    @property
    def created_at(self) -> datetime:
        return self._job.created_at

    @property
    def cancel(self) -> CancelToken:
        return self._job.token

    def report(self, stage: Stage, fraction: float = 0.0) -> None:
        """Report entry into ``stage`` or progress ``fraction`` within it."""
        self._manager._report(self._job, stage, fraction)

    def record_timing(self, timing: StageTiming) -> None:
        """A stage finished (published at once; the run manifest records the same timing)."""
        self._manager._record_timing(self._job, timing)

    def report_tiles(self, tiles: TileProgress) -> None:
        self._manager._report_tiles(self._job, tiles)


Runner = Callable[[JobContext], JobOutcome]
Publisher = Callable[[EventType, JobInfo], object]


class JobManager:
    """Thread-safe owner of every job of this process."""

    def __init__(
        self,
        *,
        records_dir: Path,
        runner: Runner,
        reserve_run_id: Callable[[], str],
        capacity: int,
        publish: Publisher | None = None,
        owner_id: str = "",
        owner_alive: Callable[[str], bool] | None = None,
        history_limit: int = HISTORY_LIMIT,
        progress_interval_s: float = PROGRESS_INTERVAL_S,
        start: bool = True,
    ) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self._records_dir = Path(records_dir)
        self._records_dir.mkdir(parents=True, exist_ok=True)
        self._runner = runner
        self._reserve_run_id = reserve_run_id
        self._capacity = capacity
        self._publish_cb = publish
        self._owner_id = owner_id
        self._owner_alive = owner_alive or (lambda _owner: False)
        self._history_limit = history_limit
        self._progress_interval_s = progress_interval_s
        self._cond = threading.Condition(threading.RLock())
        self._jobs: dict[str, _Job] = {}
        self._queue: deque[_Job] = deque()
        self._running: _Job | None = None
        self._idempotency: dict[str, tuple[str, str]] = {}
        self._durations: deque[float] = deque(maxlen=10)
        self._stopping = False
        self._thread: threading.Thread | None = None
        self._recover()
        if start:
            self.start()

    # -- lifecycle ----------------------------------------------------------------

    def start(self) -> None:
        with self._cond:
            if self._thread is not None or self._stopping:
                return
            self._thread = threading.Thread(target=self._work, name="bia-compute-worker", daemon=True)
            self._thread.start()

    def close(self, timeout_s: float = 10.0) -> None:
        """Cancel queued jobs, ask the running job to stop, and join the worker."""
        with self._cond:
            if self._stopping:
                thread = None
            else:
                self._stopping = True
                while self._queue:
                    job = self._queue.popleft()
                    job.cancel_requested = True
                    self._finish(job, "cancelled", error=_cancelled(RESTART_MESSAGE))
                if self._running is not None:
                    self._running.cancel_requested = True
                    self._running.token.cancel()
                self._cond.notify_all()
                thread = self._thread
        if thread is not None:
            thread.join(timeout_s)
            if thread.is_alive():
                logger.warning("compute worker still busy after %.1f s; its job record stays unfinished", timeout_s)

    # -- commands -----------------------------------------------------------------

    def find_existing(self, request: SegmentRequest) -> JobInfo | None:
        """The job already created with this idempotency key and arguments, if any.

        Raises ``INVALID_ARGUMENT`` (field ``idempotency_key``) when the key was
        used with different arguments.
        """
        key = request.idempotency_key
        if key is None:
            return None
        with self._cond:
            return self._idempotent_job(key, canonical_request(request))

    def submit(self, request: SegmentRequest, client: str | None = None) -> JobInfo:
        canonical = canonical_request(request)
        with self._cond:
            if request.idempotency_key is not None:
                existing = self._idempotent_job(request.idempotency_key, canonical)
                if existing is not None:
                    return existing
            if self._stopping:
                raise BiaError(
                    ErrorCode.BUSY,
                    "The server is shutting down.",
                    retry_after_s=5.0,
                    recovery="Retry once the server has restarted.",
                )
            if len(self._queue) >= self._capacity:
                retry = self._retry_after()
                raise BiaError(
                    ErrorCode.BUSY,
                    f"The job queue is full ({len(self._queue)} queued, 1 running).",
                    retry_after_s=retry,
                    recovery=f"Retry after about {retry:g} s, or cancel a queued job.",
                )
            job = _Job(
                job_id=self._new_unique_job_id(),
                run_id=self._reserve_run_id(),
                request=request,
                client=client,
                created_at=datetime.now(UTC),
                owner=self._owner_id,
            )
            self._jobs[job.job_id] = job
            self._queue.append(job)
            if request.idempotency_key is not None:
                self._idempotency[request.idempotency_key] = (canonical, job.job_id)
            self._persist(job)
            info = self._publish("job.created", job)
            self._cond.notify_all()
            logger.info("job %s queued for %s (run %s, client %s)", job.job_id, request.ref, job.run_id, client)
            return info

    def cancel(self, job_id: str) -> JobInfo:
        with self._cond:
            job = self._require(job_id)
            if job.state in TERMINAL_STATES:
                return self._info(job)
            if job.state == "queued":
                self._queue.remove(job)
                job.cancel_requested = True
                info = self._finish(job, "cancelled", error=_cancelled(CANCEL_MESSAGE))
                self._publish_queue_positions()
                return info
            if not job.cancel_requested:
                job.cancel_requested = True
                job.token.cancel()
                self._persist(job)
                return self._publish("job.updated", job)
            return self._info(job)

    def get(self, job_id: str) -> JobInfo:
        with self._cond:
            return self._info(self._require(job_id))

    def wait(self, job_id: str, timeout_s: float = MAX_WAIT_S) -> JobInfo:
        """Block until the job is terminal or ``min(timeout_s, 30)`` seconds pass."""
        timeout = min(max(float(timeout_s), 0.0), MAX_WAIT_S)
        with self._cond:
            job = self._require(job_id)
            self._cond.wait_for(lambda: job.state in TERMINAL_STATES, timeout)
            return self._info(job)

    def list(self) -> list[JobInfo]:
        """Every known job, newest first."""
        with self._cond:
            jobs = sorted(self._jobs.values(), key=lambda j: (j.created_at, j.job_id), reverse=True)
            return [self._info(j) for j in jobs]

    def active_parents(self) -> frozenset[str]:
        """``parent_run`` of every queued or running job of any live process on this store.

        Read from the job records on disk, so jobs of another process (the server
        seen from a CLI prune, or the reverse) count too; unfinished records of
        dead owners do not (they become cancelled at the next recovery).
        """
        parents: set[str] = set()
        for path in self._records_dir.glob("job_*.json"):
            try:
                raw = json.loads(_read_text_with_retry(path))
                job, request = raw["job"], raw["request"]
                state, parent, owner = job["state"], request.get("parent_run"), str(raw.get("owner", ""))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue  # vanished or being replaced; recovery deals with unreadable records
            if state in TERMINAL_STATES or not isinstance(parent, str):
                continue
            if not owner or owner == self._owner_id or self._owner_alive(owner):
                parents.add(parent)
        with self._cond:  # this process's jobs, even if a record write failed
            parents.update(
                j.request.parent_run
                for j in self._jobs.values()
                if j.state not in TERMINAL_STATES and j.request.parent_run
            )
        return frozenset(parents)

    def queue_status(self) -> QueueStatus:
        with self._cond:
            return QueueStatus(
                running=1 if self._running is not None else 0, queued=len(self._queue), capacity=self._capacity
            )

    # -- worker ---------------------------------------------------------------------

    def _work(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._stopping:
                    self._cond.wait()
                if self._stopping:
                    return
                job = self._queue.popleft()
                job.state = "running"
                job.started_at = datetime.now(UTC)
                job.stage = None
                job.progress = 0.0
                self._running = job
                self._persist(job)
                self._publish("job.updated", job)
                self._publish_queue_positions()
            self._execute(job)

    def _execute(self, job: _Job) -> None:
        started = time.monotonic()
        state: JobState
        error: ErrorPayload | None = None
        object_count: int | None = None
        try:
            outcome = self._runner(JobContext(self, job))
        except BiaError as exc:
            if exc.code is ErrorCode.CANCELLED:
                state = "cancelled"
                message = RESTART_MESSAGE if self._stopping else CANCEL_MESSAGE if job.cancel_requested else exc.message
                error = _cancelled(message)
            else:
                state, error = "failed", exc.payload()
        except Exception as exc:
            logger.exception("job %s crashed", job.job_id)
            state = "failed"
            error = BiaError(ErrorCode.INTERNAL, f"Unexpected error: {type(exc).__name__}: {exc}").payload()
        else:
            object_count = outcome.object_count
            if outcome.succeeded:
                state = "succeeded"
            else:
                state = "failed"
                error = outcome.error or BiaError(ErrorCode.INTERNAL, "The job failed without an error.").payload()
        with self._cond:
            self._durations.append(time.monotonic() - started)
            self._running = None
            self._finish(job, state, error=error, object_count=object_count)

    # -- internals --------------------------------------------------------------------

    def _report(self, job: _Job, stage: Stage, fraction: float) -> None:
        with self._cond:
            if job.state != "running":
                return
            fraction = min(max(float(fraction), 0.0), 1.0)
            overall = _STAGE_START[stage] + STAGE_WEIGHTS[stage] * fraction
            stage_changed = stage != job.stage
            job.stage = stage
            job.progress = min(1.0, max(job.progress, overall))
            if stage_changed:
                self._publish("job.updated", job)
                return
            if job.tiles is not None and job.tiles.done < job.tiles.total:
                return  # the next tile report publishes this progress with its tile count
            if time.monotonic() - job.last_publish >= self._progress_interval_s:
                self._publish("job.updated", job)

    def _record_timing(self, job: _Job, timing: StageTiming) -> None:
        with self._cond:
            if job.state != "running":
                return
            job.timings.append(timing.model_copy())
            self._publish("job.updated", job)

    def _report_tiles(self, job: _Job, tiles: TileProgress) -> None:
        with self._cond:
            if job.state != "running":
                return
            previous = job.tiles
            first = tiles.done == 0 or previous is None or (previous.rows, previous.cols) != (tiles.rows, tiles.cols)
            job.tiles = tiles.model_copy()
            last = tiles.done >= tiles.total
            if first or last or time.monotonic() - job.last_publish >= self._progress_interval_s:
                self._publish("job.updated", job)

    def _finish(
        self,
        job: _Job,
        state: JobState,
        *,
        error: ErrorPayload | None = None,
        object_count: int | None = None,
    ) -> JobInfo:
        job.state = state
        job.finished_at = datetime.now(UTC)
        job.error = error
        job.object_count = object_count
        if state == "succeeded":
            job.progress = 1.0
        self._persist(job)
        info = self._publish("job.finished", job)
        self._cond.notify_all()
        self._evict()
        logger.info("job %s %s%s", job.job_id, state, f" ({error.code.value}: {error.message})" if error else "")
        return info

    def _publish(self, event_type: EventType, job: _Job) -> JobInfo:
        info = self._info(job)
        job.last_publish = time.monotonic()
        if self._publish_cb is not None:
            try:
                self._publish_cb(event_type, info)
            except Exception:
                logger.exception("publishing %s for %s failed", event_type, job.job_id)
        return info

    def _publish_queue_positions(self) -> None:
        for queued in self._queue:
            self._publish("job.updated", queued)

    def _info(self, job: _Job) -> JobInfo:
        if job.state == "queued":
            position: int | None = self._queue.index(job) + 1 if job in self._queue else None
        elif job.state == "running":
            position = 0
        else:
            position = None
        request = job.request
        return JobInfo(
            job_id=job.job_id,
            state=job.state,
            stage=job.stage,
            progress=round(job.progress, 4),
            run_id=job.run_id,
            ref=request.ref,
            plane=request.plane,
            engine=request.params.engine,
            parent_run=request.parent_run,
            client=job.client,
            idempotency_key=request.idempotency_key,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            queue_position=position,
            cancel_requested=job.cancel_requested,
            object_count=job.object_count,
            error=job.error,
            timings=[t.model_copy() for t in job.timings],
            tiles=job.tiles.model_copy() if job.tiles is not None else None,
        )

    def _require(self, job_id: str) -> _Job:
        job = self._jobs.get(job_id) if isinstance(job_id, str) and JOB_ID_RE.match(job_id) else None
        if job is None:
            raise BiaError(ErrorCode.JOB_NOT_FOUND, f"Job {job_id!s:.80} does not exist.", field="job_id")
        return job

    def _idempotent_job(self, key: str, canonical: str) -> JobInfo | None:
        known = self._idempotency.get(key)
        if known is None:
            return None
        known_canonical, job_id = known
        if known_canonical != canonical:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "This idempotency_key was already used with different arguments.",
                field="idempotency_key",
                recovery="Use a new idempotency_key for a different request.",
            )
        job = self._jobs.get(job_id)
        return self._info(job) if job is not None else None

    def _new_unique_job_id(self) -> str:
        while True:
            job_id = new_job_id()
            if job_id not in self._jobs and not (self._records_dir / f"{job_id}.json").exists():
                return job_id

    def _retry_after(self) -> float:
        average = sum(self._durations) / len(self._durations) if self._durations else DEFAULT_JOB_SECONDS
        remaining = average
        if self._running is not None and self._running.started_at is not None:
            elapsed = (datetime.now(UTC) - self._running.started_at).total_seconds()
            remaining = average - elapsed
        return round(max(1.0, remaining), 1)

    def _evict(self) -> None:
        finished = [j for j in self._jobs.values() if j.state in TERMINAL_STATES]
        excess = len(finished) - self._history_limit
        if excess <= 0:
            return
        finished.sort(key=lambda j: (j.finished_at or j.created_at, j.job_id))
        for job in finished[:excess]:
            del self._jobs[job.job_id]
            key = job.request.idempotency_key
            if key is not None and self._idempotency.get(key, ("", ""))[1] == job.job_id:
                del self._idempotency[key]
            _unlink_quietly(self._records_dir / f"{job.job_id}.json")

    # -- persistence ------------------------------------------------------------------

    def _persist(self, job: _Job) -> None:
        record = {
            "version": RECORD_VERSION,
            "owner": job.owner,
            "job": self._info(job).model_dump(mode="json", by_alias=True),
            "request": job.request.model_dump(mode="json", by_alias=True),
        }
        path = self._records_dir / f"{job.job_id}.json"
        tmp = self._records_dir / f".{job.job_id}.{secrets.token_hex(4)}.tmp"
        try:
            tmp.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            _replace_with_retry(tmp, path)
        except OSError:
            logger.exception("could not persist job record %s", path)
            _unlink_quietly(tmp)

    def _recover(self) -> None:
        """Load job records; unfinished ones of dead owners become cancelled ("server restart")."""
        for stale in self._records_dir.glob(".job_*.tmp"):
            try:
                young = time.time() - stale.stat().st_mtime <= STALE_TMP_S
            except OSError:
                continue
            if not young:  # a younger one may be another live process's write in flight
                _unlink_quietly(stale)
        now = datetime.now(UTC)
        for path in sorted(self._records_dir.glob("job_*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                info = JobInfo.model_validate(raw["job"])
                request = SegmentRequest.model_validate(raw["request"])
                owner = str(raw.get("owner", ""))
            except (OSError, ValueError, KeyError, TypeError, ValidationError):
                logger.warning("removing unreadable job record %s", path, exc_info=True)
                _unlink_quietly(path)
                continue
            if info.job_id != path.stem or info.job_id in self._jobs:
                continue
            if info.state not in TERMINAL_STATES:
                if owner and owner != self._owner_id and self._owner_alive(owner):
                    continue  # still owned by another live process
                job = self._job_from(info, request, owner)
                job.state = "cancelled"
                job.finished_at = now
                job.error = _cancelled(RESTART_MESSAGE)
                self._jobs[job.job_id] = job
                self._persist(job)
                logger.info("job %s marked cancelled after a server restart", job.job_id)
                # The key stays free: a client retrying after the restart gets a new job.
                continue
            self._jobs[info.job_id] = self._job_from(info, request, owner)
            if request.idempotency_key is not None:
                self._idempotency.setdefault(request.idempotency_key, (canonical_request(request), info.job_id))
        self._evict()

    @staticmethod
    def _job_from(info: JobInfo, request: SegmentRequest, owner: str) -> _Job:
        return _Job(
            job_id=info.job_id,
            run_id=info.run_id,
            request=request,
            client=info.client,
            created_at=info.created_at,
            owner=owner,
            state=info.state,
            stage=info.stage,
            progress=info.progress,
            started_at=info.started_at,
            finished_at=info.finished_at,
            cancel_requested=info.cancel_requested,
            object_count=info.object_count,
            error=info.error,
            timings=list(info.timings),
            tiles=info.tiles,
        )


def _read_text_with_retry(path: Path, attempts: int = 20, delay_s: float = 0.05) -> str:
    """Read a record that another process may be replacing (Windows denies access for that moment)."""
    for _ in range(attempts - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(delay_s)
    return path.read_text(encoding="utf-8")


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("could not remove %s", path, exc_info=True)


def _cancelled(message: str) -> ErrorPayload:
    return BiaError(ErrorCode.CANCELLED, message).payload()


def _replace_with_retry(src: Path, dst: Path, attempts: int = 20, delay_s: float = 0.05) -> None:
    """``os.replace`` that retries transient Windows sharing violations (indexers, antivirus)."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay_s)
