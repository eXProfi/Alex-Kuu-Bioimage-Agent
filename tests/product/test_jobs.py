"""Job manager (capacity, idempotency, cancellation, persistence, restart) and the event bus."""

from __future__ import annotations

import asyncio
import itertools
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import STAGES, JobInfo, SegmentationParams, SegmentRequest, TileProgress
from bioimage_agent.events import EventBus
from bioimage_agent.jobs import STAGE_WEIGHTS, JobContext, JobManager, JobOutcome


class GatedRunner:
    """Runner double: blocks inside ``fetch`` until released, then walks the remaining stages."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.stages: dict[str, list[str]] = {}

    def __call__(self, context: JobContext) -> JobOutcome:
        visited = self.stages.setdefault(context.job_id, [])
        context.report("fetch", 0.0)
        visited.append("fetch")
        self.started.set()
        assert self.release.wait(10.0)
        for stage in STAGES[1:]:
            context.cancel.raise_if_cancelled()
            context.report(stage, 0.0)
            visited.append(stage)
        return JobOutcome(succeeded=True, object_count=3)


def request(ref: str = "file:a.tif", key: str | None = None, **params) -> SegmentRequest:
    return SegmentRequest(ref=ref, params=SegmentationParams(engine="baseline", **params), idempotency_key=key)


def manager(
    tmp_path: Path,
    runner: Callable[[JobContext], JobOutcome],
    *,
    capacity: int = 2,
    start: bool = True,
    events: list[tuple[str, JobInfo]] | None = None,
    owner_id: str = "aaaaaaaaaaaa",
    owner_alive: Callable[[str], bool] | None = None,
) -> JobManager:
    counter = itertools.count()
    return JobManager(
        records_dir=tmp_path / "jobs",
        runner=runner,
        reserve_run_id=lambda: f"run_20261209T120000Z_{next(counter):08x}",
        capacity=capacity,
        publish=(lambda kind, info: events.append((kind, info))) if events is not None else None,
        owner_id=owner_id,
        owner_alive=owner_alive,
        start=start,
    )


def record(tmp_path: Path, job_id: str) -> dict:
    return json.loads((tmp_path / "jobs" / f"{job_id}.json").read_text(encoding="utf-8"))


def test_full_queue_raises_busy_with_retry_after(tmp_path: Path) -> None:
    runner = GatedRunner()
    jobs = manager(tmp_path, runner, capacity=2)
    try:
        first = jobs.submit(request("file:1.tif"))
        assert runner.started.wait(5.0)
        queued = [jobs.submit(request(f"file:{i}.tif")) for i in (2, 3)]
        assert [j.queue_position for j in queued] == [1, 2]
        assert jobs.get(first.job_id).state == "running"
        with pytest.raises(BiaError) as error:
            jobs.submit(request("file:4.tif"))
        assert error.value.code is ErrorCode.BUSY
        assert error.value.retry_after_s is not None and error.value.retry_after_s >= 1.0
        status = jobs.queue_status()
        assert (status.running, status.queued, status.capacity) == (1, 2, 2)

        runner.release.set()
        for job in (first, *queued):
            finished = jobs.wait(job.job_id, 10.0)
            assert finished.state == "succeeded"
            assert finished.object_count == 3
            assert finished.progress == 1.0
            assert record(tmp_path, job.job_id)["job"]["state"] == "succeeded"
    finally:
        runner.release.set()
        jobs.close()


def test_idempotency_key_is_bound_to_the_arguments(tmp_path: Path) -> None:
    jobs = manager(tmp_path, GatedRunner(), start=False)
    try:
        first = jobs.submit(request(key="k-1"), client="mcp:test")
        again = jobs.submit(request(key="k-1"), client="mcp:other")
        assert again.job_id == first.job_id
        assert jobs.find_existing(request(key="k-1")).job_id == first.job_id
        assert jobs.queue_status().queued == 1
        for call in (jobs.submit, jobs.find_existing):
            with pytest.raises(BiaError) as error:
                call(request(key="k-1", min_size_px=99))
            assert error.value.code is ErrorCode.INVALID_ARGUMENT
            assert error.value.field == "idempotency_key"
        assert jobs.submit(request(key="k-2")).job_id != first.job_id
    finally:
        jobs.close()


def test_cancel_of_a_queued_job_is_immediate(tmp_path: Path) -> None:
    events: list[tuple[str, JobInfo]] = []
    jobs = manager(tmp_path, GatedRunner(), start=False, events=events)
    try:
        first = jobs.submit(request("file:1.tif"))
        second = jobs.submit(request("file:2.tif"))
        cancelled = jobs.cancel(first.job_id)
        assert cancelled.state == "cancelled"
        assert cancelled.cancel_requested
        assert cancelled.error is not None and cancelled.error.code is ErrorCode.CANCELLED
        assert cancelled.queue_position is None
        assert jobs.get(second.job_id).queue_position == 1
        assert jobs.queue_status().queued == 1
        assert ("job.finished", first.job_id) in [(kind, info.job_id) for kind, info in events]
        assert record(tmp_path, first.job_id)["job"]["state"] == "cancelled"
        assert jobs.cancel(first.job_id).state == "cancelled"  # idempotent
    finally:
        jobs.close()


def test_cancel_of_a_running_job_stops_at_the_next_stage_boundary(tmp_path: Path) -> None:
    runner = GatedRunner()
    jobs = manager(tmp_path, runner)
    try:
        job = jobs.submit(request())
        assert runner.started.wait(5.0)
        requested = jobs.cancel(job.job_id)
        assert requested.state == "running"
        assert requested.cancel_requested
        assert record(tmp_path, job.job_id)["job"]["cancel_requested"] is True

        assert jobs.wait(job.job_id, 0.05).state == "running"  # wait returns at its timeout
        runner.release.set()
        finished = jobs.wait(job.job_id, 10.0)
        assert finished.state == "cancelled"
        assert finished.error is not None
        assert (finished.error.code, finished.error.message) == (ErrorCode.CANCELLED, "Cancelled by request.")
        assert runner.stages[job.job_id] == ["fetch"]
    finally:
        runner.release.set()
        jobs.close()


def test_restart_marks_unfinished_jobs_of_dead_owners_cancelled(tmp_path: Path) -> None:
    crashed = manager(tmp_path, GatedRunner(), start=False, owner_id="aaaaaaaaaaaa")
    queued = crashed.submit(request("file:1.tif", key="retry-me"))
    # Simulate a crash: the first manager is never closed, its records stay "queued".
    assert record(tmp_path, queued.job_id)["job"]["state"] == "queued"

    still_alive = manager(tmp_path, GatedRunner(), start=False, owner_id="bbbbbbbbbbbb", owner_alive=lambda o: True)
    assert all(j.job_id != queued.job_id for j in still_alive.list())
    still_alive.close()

    restarted = manager(tmp_path, GatedRunner(), start=False, owner_id="cccccccccccc", owner_alive=lambda o: False)
    try:
        recovered = restarted.get(queued.job_id)
        assert recovered.state == "cancelled"
        assert recovered.error is not None
        assert (recovered.error.code, recovered.error.message) == (ErrorCode.CANCELLED, "server restart")
        assert record(tmp_path, queued.job_id)["job"]["state"] == "cancelled"
        assert restarted.submit(request("file:1.tif", key="retry-me")).job_id != queued.job_id
    finally:
        restarted.close()


def test_failures_become_failed_jobs_with_their_error(tmp_path: Path) -> None:
    outcomes: list[Callable[[], JobOutcome]] = [
        lambda: JobOutcome(succeeded=False, error=BiaError(ErrorCode.SOURCE_INVALID, "bad file").payload()),
        lambda: (_ for _ in ()).throw(BiaError(ErrorCode.MODEL_UNAVAILABLE, "no weights")),
        lambda: (_ for _ in ()).throw(RuntimeError("boom")),
    ]
    jobs = manager(tmp_path, lambda context: outcomes[int(context.request.ref[5])](), capacity=4)
    try:
        submitted = [jobs.submit(request(f"file:{i}.tif")) for i in range(3)]
        finished = [jobs.wait(j.job_id, 10.0) for j in submitted]
        assert [f.state for f in finished] == ["failed"] * 3
        assert [f.error.code for f in finished] == [
            ErrorCode.SOURCE_INVALID,
            ErrorCode.MODEL_UNAVAILABLE,
            ErrorCode.INTERNAL,
        ]
        assert "RuntimeError: boom" in finished[2].error.message
    finally:
        jobs.close()


def test_progress_events_are_throttled_but_stage_changes_are_not(tmp_path: Path) -> None:
    events: list[tuple[str, JobInfo]] = []

    def runner(context: JobContext) -> JobOutcome:
        for stage in STAGES:
            context.report(stage, 0.0)
            for i in range(200):
                context.report(stage, i / 200)
        return JobOutcome(succeeded=True, object_count=0)

    jobs = manager(tmp_path, runner, events=events)
    try:
        job = jobs.submit(request())
        assert jobs.wait(job.job_id, 10.0).state == "succeeded"
    finally:
        jobs.close()
    updates = [info for kind, info in events if kind == "job.updated" and info.stage is not None]
    assert [s for s in STAGES if any(u.stage == s for u in updates)] == list(STAGES)
    assert len(updates) < 6 * 4  # 1200 reports collapse to the stage changes plus a few timed updates
    progress = [u.progress for u in updates]
    assert progress == sorted(progress)
    assert events[0][0] == "job.created"
    assert events[-1][0] == "job.finished"


def test_tile_events_publish_the_empty_grid_and_pair_counts_with_progress(tmp_path: Path) -> None:
    """The first tile report is never throttled away; each tile event carries the progress of that count."""
    events: list[tuple[str, JobInfo]] = []
    total = 6

    def runner(context: JobContext) -> JobOutcome:
        context.report("segment", 0.0)
        context.report("segment", 0.4)  # model loaded: published just before the grid starts
        context.report_tiles(TileProgress(done=0, total=total, rows=2, cols=3))
        for done in range(2, total + 1, 2):
            time.sleep(0.15)  # longer than the throttle interval: a slow network batch
            context.report("segment", 0.6 + 0.3 * done / total)
            context.report_tiles(TileProgress(done=done, total=total, rows=2, cols=3))
        return JobOutcome(succeeded=True, object_count=0)

    jobs = manager(tmp_path, runner, events=events)
    try:
        job = jobs.submit(request())
        assert jobs.wait(job.job_id, 10.0).state == "succeeded"
    finally:
        jobs.close()
    tiled = [info for kind, info in events if kind == "job.updated" and info.tiles is not None]
    assert tiled[0].tiles.done == 0
    assert [u.tiles.done for u in tiled] == [0, 2, 4, 6]
    segment_start = sum(STAGE_WEIGHTS[s] for s in STAGES[: STAGES.index("segment")])
    for update in tiled[1:]:
        assert update.stage == "segment"
        fraction = 0.6 + 0.3 * update.tiles.done / total
        assert update.progress == pytest.approx(segment_start + STAGE_WEIGHTS["segment"] * fraction)


def test_unknown_job_ids_and_close(tmp_path: Path) -> None:
    jobs = manager(tmp_path, GatedRunner(), start=False)
    queued = jobs.submit(request())
    for job_id in ("job_000000000000", "../job", "", "JOB_ABC"):
        with pytest.raises(BiaError) as error:
            jobs.get(job_id)
        assert error.value.code is ErrorCode.JOB_NOT_FOUND
    jobs.close()
    closed = jobs.get(queued.job_id)
    assert closed.state == "cancelled"
    assert closed.error is not None and closed.error.message == "server restart"
    with pytest.raises(BiaError) as error:
        jobs.submit(request("file:later.tif"))
    assert error.value.code is ErrorCode.BUSY


# --------------------------------------------------------------------------- event bus


def test_event_bus_sequences_ring_and_replay() -> None:
    bus = EventBus(capacity=1000)

    def publish_many(worker: int) -> None:
        for i in range(300):
            bus.publish("status.changed", {"worker": worker, "i": i})

    threads = [threading.Thread(target=publish_many, args=(w,)) for w in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    events = bus.replay(0)
    assert len(events) == 1000
    assert [e.seq for e in events] == list(range(201, 1201))
    assert bus.last_seq == 1200 and bus.oldest_seq == 201
    assert [e.seq for e in bus.replay(1195)] == [1196, 1197, 1198, 1199, 1200]
    assert bus.replay(1200) == [] and bus.replay(5000) == []
    assert events[-1].model_dump(by_alias=True)["schema"] == "bia.events/1"


def test_async_subscriber_gets_backlog_then_live_events_in_order() -> None:
    bus = EventBus()
    for i in range(3):
        bus.publish("status.changed", {"i": i})

    async def consume() -> list[int]:
        received: list[int] = []
        async with bus.subscribe(since=1) as subscription:
            publisher = threading.Thread(target=lambda: [bus.publish("status.changed", {"i": i}) for i in range(3, 50)])
            publisher.start()
            async for event in subscription:
                received.append(event.seq)
                if event.seq == 50:
                    break
            publisher.join()
        return received

    assert asyncio.run(asyncio.wait_for(consume(), 10.0)) == list(range(2, 51))
    assert bus.subscriber_count() == 0


def test_slow_subscriber_is_dropped_instead_of_blocking_publishers() -> None:
    bus = EventBus()

    async def overflow() -> tuple[bool, list[int]]:
        subscription = bus.subscribe(max_queue=5)
        publisher = threading.Thread(target=lambda: [bus.publish("status.changed", {"i": i}) for i in range(20)])
        started = time.monotonic()
        publisher.start()
        publisher.join()
        assert time.monotonic() - started < 2.0
        await asyncio.sleep(0.05)  # let the loop run the delivery callbacks
        received = [event.seq async for event in subscription]
        return subscription.dropped, received

    dropped, received = asyncio.run(asyncio.wait_for(overflow(), 10.0))
    assert dropped
    assert received == []
    assert bus.subscriber_count() == 0
    assert len(bus.replay(0)) == 20
