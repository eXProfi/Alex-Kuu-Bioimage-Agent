"""Batches (task_0007): per-item status and errors, cancel at the item boundary, idempotent resume,
restart recovery, cross-process cancel, item paging, the summary CSV, REST, MCP ``segment_batch``,
``bia batch`` and IDR container browsing for ``find_images``.
"""

from __future__ import annotations

import csv
import io
import json
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import mcp_types as types
import numpy as np
import pytest
from conftest import F2_REF, InMemoryCatalog, InMemorySource
from fastapi.testclient import TestClient
from mcp import Client
from mcp.shared.memory import create_client_server_memory_streams
from typer.testing import CliRunner

from bioimage_agent import cli as cli_module
from bioimage_agent.app import App
from bioimage_agent.batches import BatchHooks, BatchManager, summary_csv
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    BatchInfo,
    BatchRequest,
    EngineDescriptor,
    JobInfo,
    PixelSize,
    RunManifest,
    SegmentationOutput,
    SegmentationParams,
    SegmentRequest,
)
from bioimage_agent.mcp_server import build_mcp_server
from bioimage_agent.mcp_server.wire import RESULT_BUDGET, TOOLS_LIST_BUDGET
from bioimage_agent.settings import Settings

BASELINE = SegmentationParams(engine="baseline")
TERMINAL = ("succeeded", "partial", "failed", "cancelled")


class CountingGate:
    """Engine double: counts calls; while ``hold`` is set, each call blocks until ``release`` is set once."""

    name = "baseline"

    def __init__(self, *, hold: bool) -> None:
        self.calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self.hold = hold
        self._lock = threading.Lock()

    def describe(self) -> EngineDescriptor:
        return EngineDescriptor(name="baseline", version="gate-1", models=["otsu-watershed"], available=True)

    def segment(self, image, params, cancel, progress, tiles=None) -> SegmentationOutput:
        with self._lock:
            self.calls += 1
        self.entered.set()
        if self.hold:
            assert self.release.wait(10.0)
            self.release.clear()
        return SegmentationOutput(
            labels=(image > 0.5).astype(np.uint16), engine_version="gate-1", model_id="otsu-watershed", device="cpu"
        )


def _add_images(catalog: InMemoryCatalog, f2: np.ndarray, count: int) -> list[str]:
    refs = []
    for index in range(count):
        ref = f"file:plate/img_{index:02d}.ome.tif"
        catalog.add(InMemorySource(ref, f2, pixel_size=PixelSize(x=0.5, y=0.5), name=f"img_{index:02d}.ome.tif"))
        refs.append(ref)
    return refs


def _wait(app: App, batch_id: str) -> BatchInfo:
    info = app.batch(batch_id, "status")
    for _ in range(40):
        if info.state in TERMINAL:
            return info
        info = app.batch(batch_id, "wait", 5)
    raise AssertionError(f"batch did not stop: {info.state}")


def test_batch_with_an_unreadable_item_finishes_with_runs_and_one_structured_error(
    make_app: Callable[..., App], catalog: InMemoryCatalog, f2_arrays, bia_settings: Settings
) -> None:
    app = make_app()
    refs = _add_images(catalog, f2_arrays[0], 4)
    refs.insert(2, "file:plate/broken.tif")  # not in the catalog: SOURCE_INVALID at validation
    started = app.start_batch(BatchRequest(refs=refs, params=BASELINE, idempotency_key="b-1"), client="studio")
    assert started.state == "queued" and started.counts.total == 5 and started.idempotency_key == "b-1"

    info = _wait(app, started.batch_id)
    assert info.state == "partial"
    assert (info.counts.succeeded, info.counts.failed, info.counts.cancelled) == (4, 1, 0)
    broken = info.items[2]
    assert broken.state == "failed" and broken.run_id is None and broken.job_id is None
    assert broken.error is not None and broken.error.code is ErrorCode.SOURCE_INVALID and broken.error.recovery
    for item in (i for i in info.items if i.index != 2):
        assert item.state == "succeeded" and item.attempts == 1
        manifest = app.get_run(item.run_id or "")
        assert manifest.status == "succeeded" and manifest.client == "studio"
        assert item.object_count == manifest.object_count and item.object_count
        assert item.area is not None and item.area.unit == "µm²" and item.area.q1 <= item.area.median <= item.area.q3
        assert item.duration_s is not None and item.started_at is not None and item.finished_at is not None
    assert len(app.list_runs().items) == 4

    rows = list(csv.DictReader(io.StringIO(app.batch_summary_csv(info.batch_id))))
    assert [r["status"] for r in rows] == ["succeeded", "succeeded", "failed", "succeeded", "succeeded"]
    assert rows[2]["error_code"] == "SOURCE_INVALID" and rows[0]["area_unit"] == "um2" and rows[0]["run_id"]

    record = json.loads((bia_settings.resolved_runs_dir / ".batches" / f"{info.batch_id}.json").read_text("utf-8"))
    schema = BatchInfo.model_json_schema(by_alias=True, mode="serialization")
    jsonschema.validate(record["batch"], schema)
    assert record["batch"]["schema"] == "bia.batch/1"
    types_seen = [e.type for e in app.events.replay(0) if e.type.startswith("batch.")]
    assert types_seen[0] == "batch.created" and types_seen[-1] == "batch.finished"
    assert all("request" not in e.data for e in app.events.replay(0) if e.type.startswith("batch."))


def test_cancel_stops_at_the_next_item_and_the_same_key_resumes_only_missing_items(
    make_app: Callable[..., App], catalog: InMemoryCatalog, f2_arrays
) -> None:
    gate = CountingGate(hold=True)
    app = make_app(engines={"baseline": gate})
    refs = _add_images(catalog, f2_arrays[0], 4)
    request = BatchRequest(refs=refs, params=BASELINE, idempotency_key="resume-me")
    started = app.start_batch(request, client="cli")
    assert gate.entered.wait(10.0)

    requested = app.batch(started.batch_id, "cancel")
    assert requested.cancel_requested and requested.state == "running" and requested.current == 0
    gate.release.set()  # the running item finishes; nothing else starts
    cancelled = _wait(app, started.batch_id)
    assert cancelled.state == "cancelled" and cancelled.message and "item boundary" in cancelled.message
    assert [i.state for i in cancelled.items] == ["succeeded", "cancelled", "cancelled", "cancelled"]
    assert gate.calls == 1 and len(app.list_runs().items) == 1
    first_run, first_finished = cancelled.items[0].run_id, cancelled.items[0].finished_at

    # Same key and request while running would return the batch; once stopped it resumes the missing items.
    gate.hold = False
    resumed = app.start_batch(request, client="cli")
    assert resumed.batch_id == started.batch_id and resumed.resumes == 1 and resumed.state in ("queued", "running")
    done = _wait(app, started.batch_id)
    assert done.state == "succeeded" and done.counts.succeeded == 4
    assert gate.calls == 4 and len(app.list_runs().items) == 4
    assert done.items[0].run_id == first_run and done.items[0].finished_at == first_finished
    assert [i.attempts for i in done.items] == [1, 1, 1, 1]
    assert all(i.started_at is not None and i.started_at > first_finished for i in done.items[1:])

    # A third call with the same key has nothing missing: no new run.
    again = app.start_batch(request, client="cli")
    assert again.state == "succeeded" and again.resumes == 1 and gate.calls == 4


def test_idempotency_key_is_bound_to_the_request(make_app: Callable[..., App], catalog, f2_arrays) -> None:
    app = make_app()
    refs = _add_images(catalog, f2_arrays[0], 2)
    first = app.start_batch(BatchRequest(refs=refs, params=BASELINE, idempotency_key="k"))
    _wait(app, first.batch_id)
    with pytest.raises(BiaError) as error:
        app.start_batch(BatchRequest(refs=refs[:1], params=BASELINE, idempotency_key="k"))
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "idempotency_key")
    generated = app.start_batch(BatchRequest(refs=refs, params=BASELINE))
    assert generated.idempotency_key.startswith("batch-") and generated.batch_id != first.batch_id


def test_selection_is_expanded_once_and_validated(make_app: Callable[..., App], catalog, f2_arrays) -> None:
    app = make_app()
    _add_images(catalog, f2_arrays[0], 3)
    info = app.start_batch(BatchRequest(query="img_0", params=BASELINE))
    assert [i.ref for i in info.items] == [f"file:plate/img_0{n}.ome.tif" for n in range(3)]
    assert info.request.query == "img_0" and info.request.refs is None
    _wait(app, info.batch_id)
    for bad, field in (
        (BatchRequest(query="nothing-matches", params=BASELINE), "query"),
        (BatchRequest(refs=[F2_REF, F2_REF], params=BASELINE), "refs"),
    ):
        with pytest.raises(BiaError) as error:
            app.start_batch(bad)
        assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, field)
    with pytest.raises(ValueError):
        BatchRequest(refs=[F2_REF], folder="plate")
    with pytest.raises(BiaError) as error:
        app.start_batch(BatchRequest(refs=[F2_REF], params=SegmentationParams(engine="bioimageio")))
    assert error.value.code in (ErrorCode.MODEL_UNAVAILABLE, ErrorCode.INVALID_ARGUMENT)


def test_items_page_with_a_cursor_and_an_edited_cursor_expires(
    make_app: Callable[..., App], catalog, f2_arrays
) -> None:
    app = make_app()
    refs = _add_images(catalog, f2_arrays[0], 5)
    info = _wait(app, app.start_batch(BatchRequest(refs=refs, params=BASELINE)).batch_id)
    first = app.batch(info.batch_id, limit=2)
    assert [i.index for i in first.items] == [0, 1] and first.next_cursor
    second = app.batch(info.batch_id, limit=2, cursor=first.next_cursor)
    assert [i.index for i in second.items] == [2, 3]
    with pytest.raises(BiaError) as error:
        app.batch(app.start_batch(BatchRequest(refs=refs[:3], params=BASELINE)).batch_id, cursor=first.next_cursor)
    assert error.value.code is ErrorCode.CURSOR_EXPIRED
    with pytest.raises(BiaError) as missing:
        app.batch("batch_20990101T000000Z_00000000")
    assert (missing.value.code, missing.value.field) == (ErrorCode.JOB_NOT_FOUND, "batch_id")


# --------------------------------------------------------------------------- manager: restart and other processes


RUN_A = "run_20261210T120000Z_0000000a"
RUN_B = "run_20261210T120000Z_0000000b"
RUN_C = "run_20261210T120000Z_0000000c"


def _manifest(run_id: str, status: str = "succeeded", objects: int | None = 7) -> RunManifest:
    return RunManifest.model_validate(
        {
            "run_id": run_id,
            "status": status,
            "created_at": datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC),
            "finished_at": datetime(2026, 12, 10, 12, 0, 2, 500000, tzinfo=UTC),
            "input": {
                "ref": "file:b.tif",
                "name": "b",
                "format": "tiff",
                "plane": {},
                "z_resolved": 0,
                "shape": [64, 64],
                "dtype": "uint8",
                "downsample": 1,
                "array_sha256": "0" * 64,
            },
            "params": {"engine": "baseline"},
            "environment": {"python": "3.12", "platform": "test", "packages": {}},
            "object_count": objects,
            "error": None if status == "succeeded" else {"code": "INTERNAL", "message": "engine crashed"},
        }
    )


class _Hooks:
    def __init__(self) -> None:
        self.runs: dict[str, RunManifest] = {}

    def hooks(self) -> BatchHooks:
        def submit(request: SegmentRequest, client: str | None) -> JobInfo:
            raise AssertionError("not started in this test")

        return BatchHooks(
            submit=submit,
            wait=lambda job_id, timeout: (_ for _ in ()).throw(AssertionError("no wait")),
            run=self.runs.get,
            item_area=lambda run_id: None,
        )


def test_restart_cancels_unfinished_batches_and_keeps_committed_runs(tmp_path: Path) -> None:
    hooks = _Hooks()
    first = BatchManager(records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="aaaaaaaaaaaa", start=False)
    request = BatchRequest(refs=["file:a.tif", "file:b.tif", "file:c.tif"], idempotency_key="k")
    info = first.create(request, [("file:a.tif", "a"), ("file:b.tif", "b"), ("file:c.tif", "c")], "cli")
    # Simulate a crash while item 1 ran: item 0 done, item 1's run was committed before the stop.
    batch = first._batches[info.batch_id]
    batch.info.state = "running"
    batch.info.items[0].state, batch.info.items[0].run_id = "succeeded", RUN_A
    batch.info.items[1].state, batch.info.items[1].run_id = "running", RUN_B
    batch.info.items[1].job_id = "job_b"
    first._persist(batch)
    hooks.runs.update({RUN_A: _manifest(RUN_A), RUN_B: _manifest(RUN_B, objects=134)})

    alive = BatchManager(
        records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="bbbbbbbbbbbb", owner_alive=lambda o: True
    )
    assert alive.get(info.batch_id).state == "running"  # its owner still runs it
    alive.close()

    restarted = BatchManager(
        records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="cccccccccccc", start=False
    )
    recovered = restarted.get(info.batch_id)
    assert recovered.state == "cancelled" and recovered.message == "server restart"
    assert recovered.stop_reason == "server_restart"
    assert [i.state for i in recovered.items] == ["succeeded", "succeeded", "cancelled"]
    # The run committed before the crash fills the item, not only its state.
    committed = recovered.items[1]
    assert (committed.run_id, committed.object_count, committed.duration_s) == (RUN_B, 134, 2.5)
    assert committed.finished_at == datetime(2026, 12, 10, 12, 0, 2, 500000, tzinfo=UTC)
    found = restarted.find(request)
    assert found is not None and found.batch_id == info.batch_id  # the key survives the restart
    resumed = restarted.resume(info.batch_id)
    assert resumed.state == "queued" and [i.state for i in resumed.items] == ["succeeded", "succeeded", "queued"]


def test_cancel_of_a_batch_running_in_another_process_uses_a_marker(tmp_path: Path) -> None:
    hooks = _Hooks()
    owner = BatchManager(records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="aaaaaaaaaaaa", start=False)
    info = owner.create(BatchRequest(refs=["file:a.tif"], idempotency_key="k"), [("file:a.tif", "a")], "cli")
    other = BatchManager(
        records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="bbbbbbbbbbbb", owner_alive=lambda o: True
    )
    answered = other.cancel(info.batch_id)
    assert answered.cancel_requested and (tmp_path / f"{info.batch_id}.cancel").exists()
    other.close()
    batch = owner._batches[info.batch_id]
    with owner._cond:
        assert owner._cancel_requested(batch)


def test_an_interrupted_item_without_a_committed_run_drops_its_reserved_run_id(tmp_path: Path) -> None:
    hooks = _Hooks()
    first = BatchManager(records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="aaaaaaaaaaaa", start=False)
    info = first.create(
        BatchRequest(refs=["file:a.tif", "file:b.tif", "file:c.tif"], idempotency_key="k"),
        [("file:a.tif", "a"), ("file:b.tif", "b"), ("file:c.tif", "c")],
        "cli",
    )
    batch = first._batches[info.batch_id]
    batch.info.state = "running"
    batch.info.items[0].state, batch.info.items[0].run_id = "succeeded", RUN_A
    batch.info.items[1].state, batch.info.items[1].run_id = "running", RUN_B  # reserved, never committed
    batch.info.items[1].job_id = "job_b"
    batch.info.items[2].state, batch.info.items[2].run_id = "running", RUN_C  # its run failed
    first._persist(batch)
    hooks.runs.update({RUN_A: _manifest(RUN_A), RUN_C: _manifest(RUN_C, status="failed", objects=None)})

    restarted = BatchManager(
        records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id="cccccccccccc", start=False
    )
    recovered = restarted.get(info.batch_id)
    lost, failed = recovered.items[1], recovered.items[2]
    assert (lost.state, lost.run_id, lost.job_id) == ("cancelled", None, "job_b")
    assert failed.state == "failed" and failed.run_id == RUN_C and failed.error is not None
    assert failed.error.message == "engine crashed" and failed.duration_s == 2.5
    rows = list(csv.DictReader(io.StringIO(summary_csv(recovered))))
    assert rows[1]["run_id"] == "" and rows[2]["error_code"] == "INTERNAL"


def test_two_managers_on_one_store_treat_the_record_as_the_truth(tmp_path: Path) -> None:
    """A manager that saw a batch stop sees another process resume it, and neither runs it twice."""
    hooks = _Hooks()

    def alive(owner: str) -> bool:
        return True

    a, b = (
        BatchManager(
            records_dir=tmp_path, hooks=hooks.hooks(), capacity=4, owner_id=owner, owner_alive=alive, start=False
        )
        for owner in ("aaaaaaaaaaaa", "bbbbbbbbbbbb")
    )
    request = BatchRequest(refs=["file:a.tif", "file:b.tif"], idempotency_key="shared")
    items = [("file:a.tif", "a"), ("file:b.tif", "b")]
    created = a.submit(request, lambda: items, "studio")
    stopped = a.cancel(created.batch_id)  # queued here: cancelled at once
    assert stopped.state == "cancelled" and stopped.stop_reason == "cancel_requested"

    resumed = b.submit(request, lambda: items, "cli")  # same key in the other process resumes it there
    assert resumed.batch_id == created.batch_id and resumed.state == "queued" and resumed.resumes == 1
    seen = a.get(created.batch_id)
    assert seen.state == "queued" and seen.resumes == 1  # not the stale "cancelled" copy
    again = a.submit(request, lambda: (_ for _ in ()).throw(AssertionError("no new expansion")), "studio")
    assert again.batch_id == created.batch_id and again.resumes == 1 and not a._queue  # returned, not requeued
    assert a.resume(created.batch_id).resumes == 1 and not a._queue
    assert a.list()[0].state == "queued"

    a.cancel(created.batch_id)  # owned by b: the marker reaches b's coordinator
    assert (tmp_path / f"{created.batch_id}.cancel").exists()
    with b._cond:
        assert b._cancel_requested(b._batches[created.batch_id])
    assert len(list(tmp_path.glob("batch_*.json"))) == 1


def test_start_up_keeps_another_process_record_write_in_flight(tmp_path: Path) -> None:
    import os
    import time

    young = tmp_path / ".batch_20261210T120000Z_0000000a.0123abcd.tmp"
    old = tmp_path / ".batch_20261210T120000Z_0000000b.0123abcd.tmp"
    young.write_text("{}", encoding="utf-8")
    old.write_text("{}", encoding="utf-8")
    hour_ago = time.time() - 3600
    os.utime(old, (hour_ago, hour_ago))
    BatchManager(records_dir=tmp_path, hooks=_Hooks().hooks(), capacity=4, owner_id="cccccccccccc", start=False)
    assert young.exists() and not old.exists()


_RACE_SCRIPT = """
import sys, time
from pathlib import Path
from bioimage_agent.batches import BatchHooks, BatchManager
from bioimage_agent.domain.types import BatchRequest
from bioimage_agent.store import FsRunStore

runs, go, done = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
store = FsRunStore(runs)
never = lambda *a: (_ for _ in ()).throw(AssertionError("not called"))
new_id = BatchManager._new_unique_id
def slow_new_id(self):  # widen the window between the key lookup and the record write
    time.sleep(0.3)
    return new_id(self)
BatchManager._new_unique_id = slow_new_id
manager = BatchManager(
    records_dir=runs / ".batches", hooks=BatchHooks(submit=never, wait=never, run=lambda r: None, item_area=never),
    capacity=4, owner_id=store.instance_id, owner_alive=store.owner_alive, start=False,
)
while not go.exists():
    time.sleep(0.005)
expand = lambda: [("file:a.tif", "a"), ("file:b.tif", "b")]
info = manager.submit(BatchRequest(refs=["file:a.tif", "file:b.tif"], idempotency_key="race"), expand, "cli")
print(info.batch_id, flush=True)
done.joinpath(store.instance_id).touch()
while len(list(done.iterdir())) < 2:  # stay alive (and the owner) until both answered
    time.sleep(0.01)
store.close()
"""


def test_two_processes_starting_the_same_new_key_get_one_batch(tmp_path: Path) -> None:
    import subprocess
    import sys

    runs, go, done = tmp_path / "runs", tmp_path / "go", tmp_path / "done"
    runs.mkdir()
    done.mkdir()
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", _RACE_SCRIPT, str(runs), str(go), str(done)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    go.touch()
    outputs = [proc.communicate(timeout=120) for proc in procs]
    assert all(proc.returncode == 0 for proc in procs), [err for _, err in outputs]
    batch_ids = {out.strip() for out, _ in outputs}
    assert len(batch_ids) == 1, batch_ids
    assert [p.stem for p in (runs / ".batches").glob("batch_*.json")] == list(batch_ids)


def test_summary_csv_has_one_row_per_item_with_status_and_error_code() -> None:
    info = BatchInfo.model_validate(
        {
            "batch_id": "batch_20261210T120000Z_0123abcd",
            "state": "partial",
            "idempotency_key": "k",
            "created_at": datetime(2026, 12, 10, tzinfo=UTC),
            "counts": {"total": 2, "queued": 0, "running": 0, "succeeded": 1, "failed": 1, "cancelled": 0},
            "request": {"refs": ["file:a.tif", "file:b.tif"]},
            "items": [
                {"index": 0, "ref": "file:a.tif", "name": "a", "state": "succeeded", "attempts": 1, "object_count": 3},
                {
                    "index": 1,
                    "ref": "file:b.tif",
                    "name": "b",
                    "state": "failed",
                    "attempts": 2,
                    "error": {"code": "SOURCE_UNREACHABLE", "message": "Could not reach uk1s3.embassy.ebi.ac.uk."},
                },
            ],
        }
    )
    rows = list(csv.reader(io.StringIO(summary_csv(info))))
    assert rows[0][:4] == ["index", "ref", "name", "status"] and len(rows) == 3
    assert rows[2][rows[0].index("error_code")] == "SOURCE_UNREACHABLE"


# --------------------------------------------------------------------------- REST, MCP, CLI


def test_rest_batch_endpoints(make_app: Callable[..., App], catalog, f2_arrays) -> None:
    from bioimage_agent.api import create_api

    app = make_app()
    refs = _add_images(catalog, f2_arrays[0], 2)
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url="http://127.0.0.1:8765") as client:
        body = {"refs": refs, "params": {"engine": "baseline"}, "idempotency_key": "rest-1"}
        created = client.post("/api/batches", json=body, headers={"X-BIA-Client": "studio"})
        assert created.status_code == 202, created.text
        batch_id = created.json()["batch_id"]
        waited = client.get(f"/api/batches/{batch_id}/wait", params={"timeout_s": 20}).json()
        if waited["state"] not in TERMINAL:
            waited = _wait(app, batch_id).model_dump(mode="json")
        assert waited["state"] == "succeeded" and waited["client"] == "studio"
        listed = client.get("/api/batches").json()
        assert listed[0]["batch_id"] == batch_id and "items" not in listed[0]
        page = client.get(f"/api/batches/{batch_id}", params={"limit": 1}).json()
        assert len(page["items"]) == 1 and page["next_cursor"]
        csv_response = client.get(f"/api/batches/{batch_id}/summary.csv")
        assert csv_response.headers["content-type"].startswith("text/csv")
        assert f"{batch_id}_summary.csv" in csv_response.headers["content-disposition"]
        assert csv_response.text.count("\n") == 3
        assert client.post(f"/api/batches/{batch_id}/cancel").json()["state"] == "succeeded"
        assert client.get("/api/batches/batch_bad").status_code == 404
        conflict = client.post("/api/batches", json={**body, "refs": refs[:1]})
        assert conflict.status_code == 422 and conflict.json()["field"] == "idempotency_key"


@asynccontextmanager
async def _mcp_client(app: App) -> AsyncIterator[Client]:
    handle = build_mcp_server(app)
    async with (
        create_client_server_memory_streams() as (client_streams, server_streams),
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(handle.serve_streams, *server_streams)

        @asynccontextmanager
        async def pair() -> AsyncIterator[Any]:
            yield client_streams

        client = Client(pair(), mode="legacy", cache=None, client_info=types.Implementation(name="pytest", version="1"))
        async with client:
            yield client
        with anyio.fail_after(5):
            await server_streams[0].aclose()


def _payload(result: types.CallToolResult) -> dict[str, Any]:
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    return json.loads(block.text)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_mcp_segment_batch_start_wait_cancel_resume_and_paging(
    make_app: Callable[..., App], catalog: InMemoryCatalog, f2_arrays
) -> None:
    gate = CountingGate(hold=True)
    app = make_app(engines={"baseline": gate})
    refs = [*_add_images(catalog, f2_arrays[0], 3), "file:plate/missing.tif"]
    start = {"refs": refs, "engine": "baseline", "idempotency_key": "mcp-1"}
    async with _mcp_client(app) as client:
        listed = await client.list_tools()
        assert "segment_batch" in [t.name for t in listed.tools]
        started = _payload(await client.call_tool("segment_batch", start))
        batch_id = started["batch_id"]
        assert started["idempotency_key"] == "mcp-1" and started["counts"]["total"] == 4
        await anyio.to_thread.run_sync(gate.entered.wait, 10.0)
        cancelled = _payload(await client.call_tool("segment_batch", {"batch_id": batch_id, "action": "cancel"}))
        assert cancelled["cancel_requested"] is True
        gate.release.set()
        stopped = _payload(await client.call_tool("segment_batch", {"batch_id": batch_id, "action": "wait"}))
        assert stopped["state"] == "cancelled" and stopped["counts"]["succeeded"] == 1

        gate.hold = False
        resumed = _payload(await client.call_tool("segment_batch", start))
        assert resumed["batch_id"] == batch_id and resumed["resumes"] == 1
        final = resumed
        for _ in range(10):
            final = _payload(await client.call_tool("segment_batch", {"batch_id": batch_id, "action": "wait"}))
            if final["state"] in TERMINAL:
                break
        assert final["state"] == "partial" and final["counts"]["succeeded"] == 3 and final["counts"]["failed"] == 1
        failed = [item for item in final["items"] if item["state"] == "failed"]
        assert (
            failed == [{"index": 3, "ref": "file:plate/missing.tif", "state": "failed", "error": failed[0]["error"]}]
            and failed[0]["error"]["code"] == "SOURCE_INVALID"
        )
        assert gate.calls == 3

        mixed = await client.call_tool("segment_batch", {"batch_id": batch_id, "refs": refs})
        assert mixed.is_error and _payload(mixed)["field"] == "refs"
        orphan = await client.call_tool("segment_batch", {"refs": refs, "action": "wait"})
        assert orphan.is_error and _payload(orphan)["field"] == "action"
        bad = await client.call_tool("segment_batch", {"batch_id": batch_id, "cursor": "eyJvIjoxLCJxIjoiMDAifQ"})
        assert bad.is_error and _payload(bad)["code"] == "CURSOR_EXPIRED"

    sizes = [r.response_bytes for r in app.mcp_calls(1000) if r.tool == "segment_batch"]
    assert sizes and max(sizes) <= RESULT_BUDGET
    tools_list = [r for r in app.mcp_calls(1000) if r.method == "tools/list"]
    assert tools_list and tools_list[0].response_bytes <= TOOLS_LIST_BUDGET


def test_cli_batch_from_a_list_file_then_status_and_list(
    make_app: Callable[..., App], catalog, f2_arrays, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refs = _add_images(catalog, f2_arrays[0], 2)
    apps: list[App] = []

    monkeypatch.setenv("BIA_HOME", str(tmp_path / "cli-home"))

    def build(settings: Settings, *, start_worker: bool, watch_store: bool = False) -> App:
        app = make_app(start_worker=start_worker)  # the test's settings and in-memory catalog
        apps.append(app)
        return app

    monkeypatch.setattr(cli_module, "_build_app", build)
    listing = tmp_path / "refs.txt"
    listing.write_text("# two images and one missing\n" + "\n".join(refs) + "\nfile:plate/gone.tif\n", "utf-8")
    out_csv, out_json = tmp_path / "summary.csv", tmp_path / "summary.json"
    runner = CliRunner()
    result = runner.invoke(
        cli_module.cli,
        [
            "batch",
            "--from-file",
            str(listing),
            "--engine",
            "baseline",
            "--idempotency-key",
            "cli-1",
            "--summary-csv",
            str(out_csv),
            "--summary-json",
            str(out_json),
        ],
    )
    assert result.exit_code == 3, result.output  # partial: the first item error's code (SOURCE_INVALID)
    assert "3 images: 2 done, 1 failed" in result.output
    summary = json.loads(out_json.read_text("utf-8"))
    assert summary["schema"] == "bia.batch/1" and summary["state"] == "partial"
    assert out_csv.read_text("utf-8").count("SOURCE_INVALID") == 1
    status = runner.invoke(cli_module.cli, ["batch", "--status", summary["batch_id"], "--json"])
    assert status.exit_code == 0 and json.loads(status.output)["batch_id"] == summary["batch_id"]
    listed = runner.invoke(cli_module.cli, ["batch", "--list"])
    assert listed.exit_code == 0 and summary["batch_id"] in listed.output
    usage = runner.invoke(cli_module.cli, ["batch", "--engine", "baseline"])
    assert usage.exit_code == 2


# --------------------------------------------------------------------------- IDR browsing


def test_idr_browsing_pages_through_the_json_api(bia_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from bioimage_agent import sources
    from bioimage_agent.sources import idr

    settings = bia_settings.model_copy(update={"offline": False})
    calls: list[str] = []
    images = [{"@id": 6001240 + i, "Name": f"B{i}.tif", "Pixels": {"SizeT": 1, "SizeC": 2, "SizeZ": 236,
               "SizeY": 275, "SizeX": 271}} for i in range(11)]  # fmt: skip

    def fake_get_json(url: str, *, missing_ok: bool = False) -> dict[str, Any]:
        calls.append(url)
        if "/projects/?" in url:
            return {"data": [{"@id": 801, "Name": "idr0062-blin-nuclearsegmentation/experimentA",
                              "omero:childCount": 5}, {"@id": 101, "Name": "idr0018-neff/experimentA"}]}  # fmt: skip
        if "/projects/801/datasets/" in url:
            return {"data": [{"@id": 7754, "Name": "Blastocysts", "omero:childCount": 11}], "meta": {"totalCount": 1}}
        assert "/datasets/7754/images/" in url
        query = dict(part.split("=") for part in url.split("?", 1)[1].split("&"))
        offset, limit = int(query["offset"]), int(query["limit"])
        return {"data": images[offset : offset + limit], "meta": {"totalCount": len(images)}}

    monkeypatch.setattr(idr, "get_json", fake_get_json)
    study, total = sources.find_images(settings, query="idr-study:IDR0062", folder=None, offset=0, limit=25)
    assert total == 1 and study[0].ref == "idr-project:801" and study[0].kind == "project" and study[0].children == 5
    sources.find_images(settings, query="idr-study:idr0018", folder=None, offset=0, limit=25)
    assert sum("/projects/?" in c for c in calls) == 1  # the project list is cached
    datasets, _ = sources.find_images(settings, query="idr-project:801", folder=None, offset=0, limit=25)
    assert datasets[0].ref == "idr-dataset:7754" and datasets[0].children == 11
    page, total = sources.find_images(settings, query="idr-dataset:7754", folder=None, offset=5, limit=5)
    assert total == 11 and [i.ref for i in page] == [f"idr:{6001245 + i}" for i in range(5)]
    assert page[0].shape == (1, 2, 236, 275, 271) and page[0].format == "ome-zarr"
    with pytest.raises(BiaError) as error:
        sources.find_images(settings, query="idr-dataset:abc", folder=None, offset=0, limit=5)
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "query")
    with pytest.raises(BiaError) as offline:
        sources.find_images(bia_settings, query="idr-dataset:7754", folder=None, offset=0, limit=5)
    assert offline.value.code is ErrorCode.SOURCE_UNREACHABLE


def test_idr_dataset_cursor_expires_when_the_dataset_changes(make_app: Callable[..., App]) -> None:
    sizes = {"n": 11}

    def finder(settings: Settings, *, query, folder, offset, limit):
        from bioimage_agent.domain.types import ImageListItem

        total = sizes["n"]
        items = [ImageListItem(ref=f"idr:{i}", name=str(i)) for i in range(offset, min(offset + limit, total))]
        return items, total

    app = make_app(image_finder=finder)
    first = app.find_images(query="idr-dataset:7754", limit=5)
    assert first.total == 11 and first.next_cursor
    second = app.find_images(query="idr-dataset:7754", limit=5, cursor=first.next_cursor)
    assert second.items[0].ref == "idr:5"
    sizes["n"] = 12
    with pytest.raises(BiaError) as error:
        app.find_images(query="idr-dataset:7754", limit=5, cursor=first.next_cursor)
    assert error.value.code is ErrorCode.CURSOR_EXPIRED


def test_a_forged_huge_cursor_offset_expires_before_the_source_error_is_reported(
    make_app: Callable[..., App], bia_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    from bioimage_agent import sources
    from bioimage_agent.sources import idr

    images = [{"@id": 6001240 + i, "Name": f"B{i}.tif"} for i in range(11)]

    def fake_get_json(url: str, *, missing_ok: bool = False) -> dict[str, Any]:
        query = dict(part.split("=") for part in url.split("?", 1)[1].split("&"))
        if int(query["offset"]) > 10**9:  # IDR answers a huge offset with HTTP 500
            raise BiaError(ErrorCode.SOURCE_UNREACHABLE, "Request to idr.openmicroscopy.org failed (HTTP 500).")
        offset, limit = int(query["offset"]), int(query["limit"])
        return {"data": images[offset : offset + limit], "meta": {"totalCount": len(images)}}

    monkeypatch.setattr(idr, "get_json", fake_get_json)
    app = make_app(settings=bia_settings.model_copy(update={"offline": False}), image_finder=sources.find_images)
    first = app.find_images(query="idr-dataset:7754", limit=3)
    assert first.total == 11 and first.next_cursor
    forged = base64.urlsafe_b64encode(json.dumps({"o": 10**18, "q": "0" * 16}).encode()).decode().rstrip("=")
    with pytest.raises(BiaError) as error:
        app.find_images(query="idr-dataset:7754", limit=3, cursor=forged)
    assert (error.value.code, error.value.field) == (ErrorCode.CURSOR_EXPIRED, "cursor")
    assert app.find_images(query="idr-dataset:7754", limit=3, cursor=first.next_cursor).items[0].ref == "idr:6001243"
