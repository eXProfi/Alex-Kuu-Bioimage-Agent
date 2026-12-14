"""Batch manager: many images segmented as one bounded, resumable job on the existing compute worker.

A batch is a list of items (image references) with one plane selection and one
parameter set. One coordinator thread processes queued batches in order and,
inside a batch, one item at a time: it submits the item as an ordinary
segmentation job (validation reads the image metadata, the compute worker reads
the plane), waits for the job and records the item's outcome. So a batch never
has more than one remote read in flight, and its items appear as ordinary jobs
and runs in every surface.

* **Per-item status and errors.** An item that cannot be read or segmented is
  recorded as ``failed`` with its ``ErrorPayload``; the batch continues. The
  final state is ``succeeded`` (all items), ``failed`` (none), ``partial`` or
  ``cancelled``.
* **Cancellation at the next item boundary.** ``cancel`` lets the running item
  finish and marks the remaining items ``cancelled``. A batch owned by another
  process (a CLI ``bia batch``) is cancelled through a ``<batch_id>.cancel``
  marker file that its coordinator checks between items.
* **Idempotent resume.** Every batch has an idempotency key bound to the
  canonical request (``(key, request)`` per run store, like segmentation jobs).
  Repeating the request with the same key returns the batch while it is queued
  or running; once it has stopped, the same call resumes it: only items that
  are not ``succeeded`` (or whose run disappeared) run again, succeeded items
  keep their runs. The same key with a different request is
  ``INVALID_ARGUMENT`` (field ``idempotency_key``).
* **Durability.** Every change is written atomically to
  ``<records_dir>/<batch_id>.json``. At start-up, unfinished batches whose owner
  process is gone become ``cancelled`` ("server restart"); an item whose run was
  committed before the stop takes that run's status, object count and times.
  Unlike job keys, batch keys survive restarts, which is what makes "resume
  missing" possible.
* **Several processes, one run store.** The record on disk is the truth for
  every batch this process is not running: reads reload it when it changed.
  Claims (create with a key, resume, cancel, restart recovery) happen under one
  exclusive OS lock, ``<records_dir>/.claim.lock``, after re-reading the record,
  so one key never gets two batches and a batch never runs in two processes.

Events: ``batch.created``, ``batch.updated`` (start, every item change, cancel
request) and ``batch.finished``; ``data`` is the summary without the request.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .domain.errors import BiaError, ErrorCode, ErrorPayload
from .domain.types import (
    AreaBox,
    BatchCounts,
    BatchInfo,
    BatchItem,
    BatchItemState,
    BatchRequest,
    BatchState,
    BatchStopReason,
    BatchSummary,
    EventType,
    JobInfo,
    PlaneSelection,
    RunManifest,
    SegmentRequest,
)
from .store import StoreLock

__all__ = [
    "BATCH_ID_RE",
    "CSV_COLUMNS",
    "BatchHooks",
    "BatchManager",
    "canonical_batch_request",
    "new_batch_id",
    "new_idempotency_key",
    "summary_csv",
]

logger = logging.getLogger(__name__)

BATCH_ID_RE = re.compile(r"^batch_\d{8}T\d{6}Z_[0-9a-f]{8}$")
RECORD_VERSION = 1
HISTORY_LIMIT = 200
MAX_WAIT_S = 30.0
ITEM_WAIT_SLICE_S = 5.0
BUSY_RETRY_MAX_S = 5.0
CLAIM_TIMEOUT_S = 30.0
STALE_TMP_S = 60.0
STOP_MESSAGES: dict[BatchStopReason, str] = {
    "cancel_requested": "Cancelled by request at an item boundary.",
    "server_restart": "server restart",
    "internal_error": "Internal error in the batch coordinator; resume to continue.",
}
TERMINAL_BATCH_STATES: frozenset[BatchState] = frozenset({"succeeded", "partial", "failed", "cancelled"})
_TERMINAL_JOB_STATES = frozenset({"succeeded", "failed", "cancelled"})

CSV_COLUMNS: tuple[str, ...] = (
    "index",
    "ref",
    "name",
    "status",
    "attempts",
    "run_id",
    "object_count",
    "area_unit",
    "area_median",
    "area_q1",
    "area_q3",
    "duration_s",
    "started_at",
    "finished_at",
    "error_code",
    "error_message",
)


def new_batch_id(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    return f"batch_{stamp}_{secrets.token_hex(4)}"


def new_idempotency_key() -> str:
    return f"batch-{secrets.token_hex(8)}"


def canonical_batch_request(request: BatchRequest) -> str:
    """Canonical JSON of the request fields an idempotency key is bound to."""
    data = request.model_dump(mode="json", by_alias=True, exclude={"idempotency_key"})
    if not request.best_focus:
        # Preserve the canonical identity of batches stored before focus selection.
        data.pop("best_focus", None)
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class BatchHooks:
    """The App operations a batch uses; the App stays the owner of jobs, runs and sources."""

    submit: Callable[[SegmentRequest, str | None], JobInfo]
    """Validate and queue one item (``App.start_segmentation``); raises ``BiaError``."""
    wait: Callable[[str, float], JobInfo]
    """Block until the job is terminal or the timeout passes."""
    run: Callable[[str], RunManifest | None]
    """Manifest of a stored run, ``None`` when no run with this ID is stored."""
    item_area: Callable[[str], AreaBox | None]
    """Object-area summary of a succeeded run."""
    focus_plane: Callable[[str, PlaneSelection], PlaneSelection] | None = None


@dataclass(eq=False)
class _Batch:
    info: BatchInfo
    owner: str
    canonical: str
    cancel: bool = False
    stamp: tuple[int, int] | None = None
    """``(mtime_ns, size)`` of the record as last written or read here."""

    @property
    def batch_id(self) -> str:
        return self.info.batch_id


Publisher = Callable[[EventType, dict[str, Any]], object]


class BatchManager:
    """Thread-safe owner of every batch of this run store."""

    def __init__(
        self,
        *,
        records_dir: Path,
        hooks: BatchHooks,
        capacity: int,
        publish: Publisher | None = None,
        owner_id: str = "",
        owner_alive: Callable[[str], bool] | None = None,
        history_limit: int = HISTORY_LIMIT,
        start: bool = True,
    ) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self._dir = Path(records_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._hooks = hooks
        self._capacity = capacity
        self._publish_cb = publish
        self._owner_id = owner_id
        self._owner_alive = owner_alive or (lambda _owner: False)
        self._history_limit = history_limit
        self._claim = StoreLock(self._dir / ".claim.lock")
        self._cond = threading.Condition(threading.RLock())
        self._batches: dict[str, _Batch] = {}
        self._keys: dict[str, str] = {}
        self._queue: deque[_Batch] = deque()
        self._running: _Batch | None = None
        self._stopping = False
        self._thread: threading.Thread | None = None
        self._recover()
        if start:
            self.start()

    # -- lifecycle ------------------------------------------------------------------

    def start(self) -> None:
        with self._cond:
            if self._thread is not None or self._stopping:
                return
            self._thread = threading.Thread(target=self._work, name="bia-batch-coordinator", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop taking items: queued batches are cancelled, the running batch stops after its current item.

        Call before closing the job manager (which cancels the running item's
        job), then :meth:`close` to join the coordinator.
        """
        with self._cond:
            if self._stopping:
                return
            self._stopping = True
            while self._queue:
                self._finish(self._queue.popleft(), reason="server_restart")
            self._cond.notify_all()

    def close(self, timeout_s: float = 10.0) -> None:
        self.stop()
        with self._cond:
            thread = self._thread
        if thread is not None:
            thread.join(timeout_s)
            if thread.is_alive():
                logger.warning("batch coordinator still busy after %.1f s; its record stays unfinished", timeout_s)

    # -- commands -------------------------------------------------------------------

    def find(self, request: BatchRequest) -> BatchInfo | None:
        """The batch created with this request's idempotency key, or ``None``.

        Raises ``INVALID_ARGUMENT`` (field ``idempotency_key``) when the key was
        used with a different request.
        """
        key = request.idempotency_key
        if key is None:
            return None
        canonical = canonical_batch_request(request)
        with self._cond:
            batch = self._by_key(key)
            if batch is None:
                return None
            self._refresh(batch)
            if batch.canonical != canonical:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    "This idempotency_key was already used for a different batch request.",
                    field="idempotency_key",
                    recovery="Repeat the original request to resume it, or use a new idempotency_key.",
                )
            return self._snapshot(batch)

    def submit(
        self,
        request: BatchRequest,
        expand: Callable[[], list[tuple[str, str]]],
        client: str | None,
        *,
        reuse: BatchInfo | None = None,
    ) -> BatchInfo:
        """Return or resume the batch of ``request``'s idempotency key, or create it over ``expand()``.

        The lookup and the create or resume run under the run store's claim
        lock, so processes sharing the store agree on one batch per key. The
        selection is expanded outside the lock (it may list a remote dataset)
        and the key is looked up again before the batch is created.
        """
        if request.idempotency_key is None:
            raise ValueError("submit needs an idempotency key")
        with self._claimed():
            existing = self.find(request)
            if existing is not None:
                return self.resume(existing.batch_id)
        items = expand()
        with self._claimed():
            existing = self.find(request)
            if existing is not None:
                return self.resume(existing.batch_id)
            return self.create(request, items, client, reuse=reuse)

    def create(
        self, request: BatchRequest, items: list[tuple[str, str]], client: str | None, *, reuse: BatchInfo | None = None
    ) -> BatchInfo:
        """Queue a new batch over ``items`` (``(ref, name)`` pairs); ``request`` carries the idempotency key.

        Prefer :meth:`submit`, which makes the key lookup and the creation atomic across processes.
        """
        if request.idempotency_key is None:
            raise ValueError("create needs an idempotency key")
        if not items:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "The batch selection contains no images.",
                field="refs" if request.refs is not None else "query",
                recovery="Check the folder or IDR dataset with find_images first.",
            )
        entries = [BatchItem(index=i, ref=ref, name=name) for i, (ref, name) in enumerate(items)]
        if (
            reuse is not None
            and reuse.request.plane == request.plane
            and reuse.request.params == request.params
            and reuse.request.best_focus == request.best_focus
        ):
            completed = {item.ref: item for item in reuse.items if self._item_done(item)}
            entries = [
                completed[item.ref].model_copy(update={"index": item.index, "name": item.name})
                if item.ref in completed
                else item
                for item in entries
            ]
        with self._claimed(), self._cond:
            self._check_capacity()
            batch_id = self._new_unique_id()
            info = BatchInfo(
                batch_id=batch_id,
                state="queued",
                idempotency_key=request.idempotency_key,
                client=client,
                created_at=datetime.now(UTC),
                counts=_count(entries),
                request=request,
                items=entries,
            )
            batch = _Batch(info=info, owner=self._owner_id, canonical=canonical_batch_request(request))
            self._batches[batch_id] = batch
            self._keys[request.idempotency_key] = batch_id
            self._queue.append(batch)
            self._persist(batch)
            self._publish("batch.created", batch)
            self._cond.notify_all()
            logger.info("batch %s queued with %d items (key %s)", batch_id, len(items), request.idempotency_key)
            return self._snapshot(batch)

    def resume(self, batch_id: str) -> BatchInfo:
        """Requeue the items of a stopped batch that are not succeeded; running or queued batches are returned.

        The record is re-read under the claim lock, so a batch that another
        live process queued or runs is returned, not run a second time.
        """
        with self._claimed(), self._cond:
            batch = self._require(batch_id)
            self._refresh(batch)
            info = batch.info
            if info.state not in TERMINAL_BATCH_STATES:
                return self._snapshot(batch)  # queued or running here or in another live process
            missing = [item for item in info.items if not self._item_done(item)]
            if not missing:
                return self._snapshot(batch)
            self._check_capacity()
            for item in missing:
                item.state = "queued"
                item.job_id = None
                item.run_id = None
                item.object_count = None
                item.area = None
                item.started_at = None
                item.finished_at = None
                item.duration_s = None
                item.error = None
            info.state = "queued"
            info.resumes += 1
            info.cancel_requested = False
            info.message = None
            info.stop_reason = None
            info.finished_at = None
            info.current = None
            info.counts = _count(info.items)
            batch.owner = self._owner_id
            batch.cancel = False
            _unlink_quietly(self._marker(batch_id))
            self._queue.append(batch)
            self._persist(batch)
            self._publish("batch.updated", batch)
            self._cond.notify_all()
            logger.info("batch %s resumed: %d of %d items requeued", batch_id, len(missing), len(info.items))
            return self._snapshot(batch)

    def cancel(self, batch_id: str) -> BatchInfo:
        """Stop at the next item boundary; a queued batch is cancelled at once."""
        with self._claimed(), self._cond:
            batch = self._require(batch_id)
            self._refresh(batch)
            info = batch.info
            if info.state in TERMINAL_BATCH_STATES:
                return self._snapshot(batch)
            if batch in self._queue:
                self._queue.remove(batch)
                batch.cancel = True
                info.cancel_requested = True
                self._finish(batch, reason="cancel_requested")
                return self._snapshot(batch)
            info.cancel_requested = True
            if batch is self._running:
                batch.cancel = True
                self._persist(batch)
                self._publish("batch.updated", batch)
                self._cond.notify_all()
                return self._snapshot(batch)
            if self._alive(batch.owner):
                # Queued or running in another live process: its coordinator reads the marker between items.
                self._marker(batch_id).write_text(datetime.now(UTC).isoformat(), encoding="utf-8")
                return self._snapshot(batch)
            # An unfinished record without a live owner: stop it now.
            self._finish(batch, reason="cancel_requested")
            return self._snapshot(batch)

    def get(self, batch_id: str) -> BatchInfo:
        with self._cond:
            batch = self._require(batch_id)
            self._refresh(batch)
            return self._snapshot(batch)

    def wait(self, batch_id: str, timeout_s: float = MAX_WAIT_S) -> BatchInfo:
        """Block until the batch has stopped or ``min(timeout_s, 30)`` seconds pass."""
        deadline = time.monotonic() + min(max(float(timeout_s), 0.0), MAX_WAIT_S)
        with self._cond:
            batch = self._require(batch_id)
            while True:
                self._refresh(batch)
                remaining = deadline - time.monotonic()
                if batch.info.state in TERMINAL_BATCH_STATES or remaining <= 0:
                    return self._snapshot(batch)
                # Batches of another process are polled from disk.
                self._cond.wait(remaining if self._is_local(batch) else min(remaining, 0.5))

    def list(self, limit: int = 50) -> list[BatchSummary]:
        """Known batches, newest first (records written by other processes included)."""
        with self._cond:
            self._scan()
            batches = sorted(self._batches.values(), key=lambda b: (b.info.created_at, b.batch_id), reverse=True)
            result = []
            for batch in batches[:limit]:
                self._refresh(batch)
                fields = batch.info.model_dump(by_alias=True, exclude={"items", "next_cursor"})
                result.append(BatchSummary.model_validate(fields))
            return result

    def summary_csv(self, batch_id: str) -> str:
        """The batch summary as CSV: one row per item with status and error code."""
        return summary_csv(self.get(batch_id))

    # -- coordinator ------------------------------------------------------------------

    def _work(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._stopping:
                    self._cond.wait()
                if self._stopping:
                    return
                batch = self._queue.popleft()
                self._running = batch
                info = batch.info
                info.state = "running"
                info.started_at = info.started_at or datetime.now(UTC)
                self._persist(batch)
                self._publish("batch.updated", batch)
            try:
                self._run(batch)
            except Exception:
                logger.exception("batch %s coordinator failed", batch.batch_id)
                with self._cond:
                    self._finish(batch, reason="internal_error")
            finally:
                with self._cond:
                    self._running = None

    def _run(self, batch: _Batch) -> None:
        for item in batch.info.items:
            if item.state != "queued":
                continue
            with self._cond:
                if self._stopping or self._cancel_requested(batch):
                    break
            self._run_item(batch, item)
        with self._cond:
            reason: BatchStopReason | None = (
                "server_restart" if self._stopping else "cancel_requested" if self._cancel_requested(batch) else None
            )
            self._finish(batch, reason=reason)

    def _run_item(self, batch: _Batch, item: BatchItem) -> None:
        request = batch.info.request
        with self._cond:
            item.state = "running"
            item.attempts += 1
            item.started_at = datetime.now(UTC)
            item.error = None
            item.focus_z = None
            batch.info.current = item.index
            self._changed(batch)
        segment: SegmentRequest | None = None
        job: JobInfo | None = None
        while job is None:
            try:
                if segment is None:
                    plane = request.plane
                    if request.best_focus:
                        if self._hooks.focus_plane is None:
                            raise BiaError(ErrorCode.INTERNAL, "Focus selection is unavailable.")
                        plane = self._hooks.focus_plane(item.ref, plane)
                    segment = SegmentRequest(ref=item.ref, plane=plane, params=request.params)
                job = self._hooks.submit(segment, batch.info.client)
            except BiaError as exc:
                if exc.code is ErrorCode.BUSY:
                    with self._cond:
                        if self._stopping or self._cancel_requested(batch):
                            self._item_end(batch, item, "cancelled", error=exc.payload())
                            return
                        self._cond.wait(min(exc.retry_after_s or 1.0, BUSY_RETRY_MAX_S))
                    continue
                with self._cond:
                    self._item_end(batch, item, "failed", error=exc.payload())
                return
            except Exception as exc:  # a defect: record it on the item and continue with the batch
                logger.exception("batch %s item %d could not be submitted", batch.batch_id, item.index)
                error = BiaError(ErrorCode.INTERNAL, f"Unexpected error: {type(exc).__name__}: {exc}").payload()
                with self._cond:
                    self._item_end(batch, item, "failed", error=error)
                return
        with self._cond:
            item.job_id, item.run_id = job.job_id, job.run_id
            if request.best_focus:
                item.focus_z = segment.plane.z
            self._changed(batch)
        while job.state not in _TERMINAL_JOB_STATES:
            job = self._hooks.wait(job.job_id, ITEM_WAIT_SLICE_S)
        duration = (
            (job.finished_at - job.started_at).total_seconds()
            if job.finished_at is not None and job.started_at is not None
            else None
        )
        run_id = job.run_id if self._hooks.run(job.run_id) is not None else None
        if job.state == "succeeded":
            area = None
            try:
                area = self._hooks.item_area(job.run_id)
            except Exception:
                logger.warning("area summary of %s failed", job.run_id, exc_info=True)
            with self._cond:
                item.area = area
                self._item_end(batch, item, "succeeded", run_id=run_id, objects=job.object_count, duration=duration)
            return
        state: BatchItemState = "cancelled" if job.state == "cancelled" else "failed"
        with self._cond:
            self._item_end(batch, item, state, error=job.error, run_id=run_id, duration=duration)

    # -- internals --------------------------------------------------------------------

    def _item_end(
        self,
        batch: _Batch,
        item: BatchItem,
        state: BatchItemState,
        *,
        error: ErrorPayload | None = None,
        run_id: str | None = None,
        objects: int | None = None,
        duration: float | None = None,
    ) -> None:
        item.state = state
        item.error = error
        item.run_id = run_id
        item.object_count = objects
        item.duration_s = round(duration, 3) if duration is not None else None
        item.finished_at = datetime.now(UTC)
        batch.info.current = None
        self._changed(batch)
        logger.info(
            "batch %s item %d %s%s",
            batch.batch_id,
            item.index,
            state,
            f" ({error.code.value}: {error.message})" if error else "",
        )

    def _changed(self, batch: _Batch) -> None:
        batch.info.counts = _count(batch.info.items)
        self._persist(batch)
        self._publish("batch.updated", batch)
        self._cond.notify_all()

    def _finish(self, batch: _Batch, *, reason: BatchStopReason | None) -> None:
        info = batch.info
        for item in info.items:
            if item.state == "running":
                self._settle_running(item)
            if item.state in ("queued", "running"):
                item.state = "cancelled"
        info.counts = counts = _count(info.items)
        if counts.cancelled:
            info.state = "cancelled"
        elif counts.failed == 0:
            info.state = "succeeded"
        elif counts.succeeded == 0:
            info.state = "failed"
        else:
            info.state = "partial"
        info.stop_reason = reason if info.state == "cancelled" and reason is not None else None
        info.message = STOP_MESSAGES[info.stop_reason] if info.stop_reason is not None else None
        info.current = None
        info.finished_at = datetime.now(UTC)
        _unlink_quietly(self._marker(batch.batch_id))
        self._persist(batch)
        self._publish("batch.finished", batch)
        self._cond.notify_all()
        self._evict()
        logger.info("batch %s %s: %s", batch.batch_id, info.state, counts.model_dump())

    def _cancel_requested(self, batch: _Batch) -> bool:
        if not batch.cancel and self._marker(batch.batch_id).exists():
            batch.cancel = True
            batch.info.cancel_requested = True
        return batch.cancel

    def _settle_running(self, item: BatchItem) -> None:
        """An item that was running when its batch stopped takes the outcome of its committed run.

        Without a stored run the reserved ``run_id`` is dropped (the item ends
        ``cancelled``); ``job_id`` stays for traceability.
        """
        run = self._hooks.run(item.run_id) if item.run_id is not None else None
        if run is None:
            item.run_id = None
            return
        item.finished_at = run.finished_at
        item.duration_s = round(max((run.finished_at - run.created_at).total_seconds(), 0.0), 3)
        if run.status == "succeeded":
            item.state = "succeeded"
            item.object_count = run.object_count
            try:
                item.area = self._hooks.item_area(run.run_id)
            except Exception:
                logger.warning("area summary of %s failed", run.run_id, exc_info=True)
            return
        item.state = "failed"
        item.error = (
            run.error
            or BiaError(
                ErrorCode.INTERNAL,
                "The item's run failed before the batch stopped.",
                recovery="Open the run for details, or resume the batch to run the item again.",
            ).payload()
        )

    def _item_done(self, item: BatchItem) -> bool:
        return item.state == "succeeded" and item.run_id is not None and self._hooks.run(item.run_id) is not None

    def _check_capacity(self) -> None:
        if self._stopping:
            raise BiaError(
                ErrorCode.BUSY,
                "The server is shutting down.",
                retry_after_s=5.0,
                recovery="Retry once the server has restarted.",
            )
        if len(self._queue) >= self._capacity:
            raise BiaError(
                ErrorCode.BUSY,
                f"The batch queue is full ({len(self._queue)} batches queued).",
                retry_after_s=60.0,
                recovery="Wait for a batch to finish or cancel a queued batch.",
            )

    def _publish(self, event_type: EventType, batch: _Batch) -> None:
        if self._publish_cb is None:
            return
        data = batch.info.model_dump(mode="json", by_alias=True, exclude={"items", "next_cursor", "request"})
        try:
            self._publish_cb(event_type, data)
        except Exception:
            logger.exception("publishing %s for %s failed", event_type, batch.batch_id)

    def _snapshot(self, batch: _Batch) -> BatchInfo:
        return batch.info.model_copy(deep=True)

    def _require(self, batch_id: str) -> _Batch:
        if not isinstance(batch_id, str) or not BATCH_ID_RE.match(batch_id):
            raise _not_found(batch_id)
        batch = self._batches.get(batch_id)
        if batch is None:
            batch = self._load(self._dir / f"{batch_id}.json")
            if batch is None:
                raise _not_found(batch_id)
            self._adopt(batch)
        return batch

    def _by_key(self, key: str) -> _Batch | None:
        batch_id = self._keys.get(key)
        if batch_id is None:
            self._scan()  # a batch created by another process since start-up
            batch_id = self._keys.get(key)
        return self._batches.get(batch_id) if batch_id is not None else None

    def _claimed(self) -> _Claim:
        return _Claim(self._claim, CLAIM_TIMEOUT_S)

    def _is_local(self, batch: _Batch) -> bool:
        """Queued or running in this process: the in-memory copy is the truth."""
        return batch is self._running or batch in self._queue

    def _alive(self, owner: str) -> bool:
        return bool(owner) and (owner == self._owner_id or self._owner_alive(owner))

    def _refresh(self, batch: _Batch) -> None:
        """Bring a batch this process is not running up to date with its record; recover a dead owner's batch."""
        if self._is_local(batch):
            return
        self._reload(batch)
        if batch.info.state not in TERMINAL_BATCH_STATES and not self._alive(batch.owner):
            self._recover_dead(batch)

    def _reload(self, batch: _Batch) -> None:
        path = self._dir / f"{batch.batch_id}.json"
        stamp = _stamp(path)
        if stamp is None or stamp == batch.stamp:
            return
        fresh = self._load(path)
        if fresh is not None:
            batch.info, batch.owner, batch.canonical = fresh.info, fresh.owner, fresh.canonical
            batch.stamp = fresh.stamp
            batch.cancel = False

    def _recover_dead(self, batch: _Batch) -> None:
        """Finish an unfinished batch whose owner process is gone, under the claim lock.

        The lock is only tried: when another thread or process holds it (a claim
        in progress), the batch is left as recorded and the next read recovers it.
        """
        if not self._claim.acquire(0):
            return
        try:
            self._reload(batch)
            if batch.info.state not in TERMINAL_BATCH_STATES and not self._alive(batch.owner):
                self._interrupted(batch)
        finally:
            self._claim.release()

    def _scan(self) -> None:
        for path in self._dir.glob("batch_*.json"):
            if path.stem not in self._batches:
                batch = self._load(path)
                if batch is not None:
                    self._adopt(batch)

    def _adopt(self, batch: _Batch) -> None:
        self._batches[batch.batch_id] = batch
        key = batch.info.idempotency_key
        bound = self._batches.get(self._keys.get(key, ""))
        # Records written before keys were claimed across processes may share a key: the oldest wins.
        if bound is None or (batch.info.created_at, batch.batch_id) < (bound.info.created_at, bound.batch_id):
            self._keys[key] = batch.batch_id
        if batch.info.state not in TERMINAL_BATCH_STATES and not self._alive(batch.owner):
            self._recover_dead(batch)

    def _interrupted(self, batch: _Batch) -> None:
        """An unfinished batch whose process is gone: committed runs count, the rest is cancelled."""
        batch.owner = self._owner_id
        self._finish(batch, reason="server_restart")
        logger.info("batch %s marked cancelled after a server restart", batch.batch_id)

    def _new_unique_id(self) -> str:
        while True:
            batch_id = new_batch_id()
            if batch_id not in self._batches and not (self._dir / f"{batch_id}.json").exists():
                return batch_id

    def _marker(self, batch_id: str) -> Path:
        return self._dir / f"{batch_id}.cancel"

    def _evict(self) -> None:
        finished = [b for b in self._batches.values() if b.info.state in TERMINAL_BATCH_STATES]
        excess = len(finished) - self._history_limit
        if excess <= 0:
            return
        if not self._claim.acquire(0):
            return  # a claim is in progress here or in another process; evict on a later finish
        try:
            finished.sort(key=lambda b: (b.info.finished_at or b.info.created_at, b.batch_id))
            for batch in finished[:excess]:
                if not self._is_local(batch):
                    self._reload(batch)
                if batch.info.state not in TERMINAL_BATCH_STATES:
                    continue  # resumed by another process since this one saw it stop
                del self._batches[batch.batch_id]
                if self._keys.get(batch.info.idempotency_key) == batch.batch_id:
                    del self._keys[batch.info.idempotency_key]
                _unlink_quietly(self._dir / f"{batch.batch_id}.json")
        finally:
            self._claim.release()

    # -- persistence ------------------------------------------------------------------

    def _persist(self, batch: _Batch) -> None:
        record = {
            "version": RECORD_VERSION,
            "owner": batch.owner,
            "batch": batch.info.model_dump(mode="json", by_alias=True, exclude={"next_cursor"}),
        }
        path = self._dir / f"{batch.batch_id}.json"
        tmp = self._dir / f".{batch.batch_id}.{secrets.token_hex(4)}.tmp"
        try:
            tmp.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            stamp = _stamp(tmp)  # a rename keeps the file's mtime and size
            _replace_with_retry(tmp, path)
            batch.stamp = stamp
        except OSError:
            logger.exception("could not persist batch record %s", path)
            _unlink_quietly(tmp)

    def _load(self, path: Path) -> _Batch | None:
        try:
            stamp = _stamp(path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            info = BatchInfo.model_validate(raw["batch"])
            owner = str(raw.get("owner", ""))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            logger.warning("ignoring unreadable batch record %s", path, exc_info=True)
            return None
        if info.batch_id != path.stem:
            return None
        return _Batch(info=info, owner=owner, canonical=canonical_batch_request(info.request), stamp=stamp)

    def _recover(self) -> None:
        for stale in self._dir.glob(".batch_*.tmp"):
            if _older_than(stale, STALE_TMP_S):  # a younger one may be another live process's write in flight
                _unlink_quietly(stale)
        with self._cond:
            for path in sorted(self._dir.glob("batch_*.json")):
                batch = self._load(path)
                if batch is not None and batch.batch_id not in self._batches:
                    self._adopt(batch)
            for marker in self._dir.glob("batch_*.cancel"):
                batch = self._batches.get(marker.stem)
                if batch is None or batch.info.state in TERMINAL_BATCH_STATES:
                    _unlink_quietly(marker)
            self._evict()


def summary_csv(info: BatchInfo) -> str:
    """``bia.batch/1`` summary CSV: UTF-8, comma, header row, one row per item; ``area_unit`` is um2 or px."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for item in info.items:
        area = item.area
        writer.writerow(
            [
                item.index,
                item.ref,
                item.name,
                item.state,
                item.attempts,
                item.run_id or "",
                "" if item.object_count is None else item.object_count,
                ("um2" if area.unit == "µm²" else area.unit) if area else "",
                f"{area.median:.6g}" if area else "",
                f"{area.q1:.6g}" if area else "",
                f"{area.q3:.6g}" if area else "",
                "" if item.duration_s is None else f"{item.duration_s:.3f}",
                item.started_at.isoformat() if item.started_at else "",
                item.finished_at.isoformat() if item.finished_at else "",
                item.error.code.value if item.error else "",
                item.error.message if item.error else "",
            ]
        )
    return out.getvalue()


def _count(items: list[BatchItem]) -> BatchCounts:
    tally = {"queued": 0, "running": 0, "succeeded": 0, "failed": 0, "cancelled": 0}
    for item in items:
        tally[item.state] += 1
    return BatchCounts(total=len(items), **tally)


def _not_found(batch_id: object) -> BiaError:
    return BiaError(
        ErrorCode.JOB_NOT_FOUND,
        f"Batch {batch_id!s:.80} does not exist.",
        field="batch_id",
        recovery="List batches (GET /api/batches or bia batch --list) and use an existing batch_id.",
    )


class _Claim:
    """Context manager over the claim lock; ``BUSY`` when another process holds it too long."""

    def __init__(self, lock: StoreLock, timeout_s: float) -> None:
        self._lock = lock
        self._timeout_s = timeout_s

    def __enter__(self) -> None:
        if not self._lock.acquire(self._timeout_s):
            raise BiaError(
                ErrorCode.BUSY,
                "Another process is creating, resuming or cancelling a batch on this run store.",
                retry_after_s=1.0,
                recovery="Retry the call.",
            )

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def _older_than(path: Path, age_s: float) -> bool:
    try:
        return time.time() - path.stat().st_mtime > age_s
    except OSError:
        return False


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("could not remove %s", path, exc_info=True)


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
