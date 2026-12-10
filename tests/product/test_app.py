"""End-to-end App behaviour on fixture F2 through an in-memory ImageSource and the real baseline engine."""

from __future__ import annotations

import errno
import hashlib
import json
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jsonschema
import numpy as np
import pandas as pd
import pytest
import tifffile
from conftest import F2_REF, InMemoryCatalog, InMemorySource, write_fake_run

from bioimage_agent import app as app_module
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    ChannelRender,
    EngineDescriptor,
    McpCallRecord,
    PixelSize,
    PlaneSelection,
    RunManifest,
    SegmentationOutput,
    SegmentationParams,
    SegmentRequest,
)
from bioimage_agent.engines import BaselineEngine, CellposeEngine
from bioimage_agent.pipeline import analysis_pixel_size, normalize_plane, postprocess_labels, resolve_plane
from bioimage_agent.settings import Settings

BASELINE = SegmentationParams(engine="baseline")


def segment(app: App, request: SegmentRequest | None = None, client: str = "cli") -> RunManifest:
    job = app.start_segmentation(request or SegmentRequest(ref=F2_REF, params=BASELINE), client=client)
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state in ("succeeded", "failed"), finished
    return app.get_run(finished.run_id)


def error_of(call, *args, **kwargs) -> BiaError:
    with pytest.raises(BiaError) as caught:
        call(*args, **kwargs)
    return caught.value


class GateEngine:
    """Engine double: blocks in ``segment`` until released; thresholds the normalised plane."""

    name = "baseline"

    def __init__(self, fail_with: BiaError | None = None) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.fail_with = fail_with

    def describe(self) -> EngineDescriptor:
        return EngineDescriptor(name="baseline", version="gate-1", models=["otsu-watershed"], available=True)

    def segment(self, image, params, cancel, progress, tiles=None) -> SegmentationOutput:
        self.entered.set()
        assert self.release.wait(10.0)
        if self.fail_with is not None:
            raise self.fail_with
        return SegmentationOutput(
            labels=(image > 0.5).astype(np.uint16), engine_version="gate-1", model_id="otsu-watershed", device="cpu"
        )


def test_baseline_run_end_to_end(make_app, bia_settings: Settings, f2_arrays) -> None:
    app = make_app()
    manifest = segment(app)

    assert manifest.status == "succeeded"
    assert manifest.client == "cli"
    assert manifest.object_count is not None and manifest.object_count > 20
    assert manifest.input.ref == F2_REF
    assert manifest.input.z_resolved == 0
    assert manifest.input.shape == (256, 256)
    assert manifest.input.pixel_size == PixelSize(x=0.5, y=0.5)
    expected_sha = hashlib.sha256(np.ascontiguousarray(f2_arrays[0], dtype="<u2").tobytes()).hexdigest()
    assert manifest.input.array_sha256 == expected_sha
    assert [t.stage for t in manifest.timings] == ["fetch", "normalize", "segment", "postprocess", "measure", "write"]
    assert manifest.engine is not None and manifest.engine.effective_params["normalization"]["high_percentile"] == 99.8
    assert set(manifest.environment.packages) >= {"numpy", "scikit-image", "bioimage_agent"}

    run_dir = bia_settings.resolved_runs_dir / manifest.run_id
    assert sorted(p.name for p in run_dir.iterdir()) == [
        "labels.ome.tif",
        "manifest.json",
        "measurements.csv",
        "overlay.png",
        "run.log.jsonl",
    ]
    assert list((bia_settings.resolved_runs_dir / ".partial").iterdir()) == []
    for artifact in manifest.artifacts:
        assert hashlib.sha256((run_dir / artifact.name).read_bytes()).hexdigest() == artifact.sha256

    raw = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    jsonschema.validate(raw, RunManifest.model_json_schema(by_alias=True, mode="serialization"))
    assert raw["schema"] == "bia.run/1" and raw["created_at"].endswith("Z")

    with tifffile.TiffFile(run_dir / "labels.ome.tif") as tif:
        labels = tif.asarray()
    assert labels.shape == (256, 256) and int(labels.max()) == manifest.object_count
    table = pd.read_csv(run_dir / "measurements.csv")
    assert len(table) == manifest.object_count
    np.testing.assert_allclose(table["area_um2"], table["area_px"] * 0.25)
    log = [json.loads(line) for line in (run_dir / "run.log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {"ts", "level", "stage", "message", "extra"} <= set(log[0])
    assert {r["stage"] for r in log} >= {"fetch", "segment", "write"}

    kinds = [e.type for e in app.events.replay(0)]
    assert kinds[0] == "job.created" and kinds[-1] == "job.finished"
    assert kinds.index("run.created") < kinds.index("job.finished")


def test_measurements_paging_filter_and_sort_match_pandas(make_app) -> None:
    app = make_app()
    run = segment(app)
    csv = pd.read_csv(app.artifact_path(run.run_id, "measurements.csv"))
    expected = csv[csv["area_um2"] > 30].sort_values(["area_px", "label"], ascending=[False, True])

    labels: list[int] = []
    cursor = None
    while True:
        page = app.measurements(
            run.run_id, filter="area_um2 > 30", sort="area_px", descending=True, limit=7, cursor=cursor
        )
        assert page.total == len(csv) and page.matched == len(expected)
        assert page.filter == "area_um2 > 30" and page.units_available
        labels += [row[0] for row in page.rows]
        cursor = page.next_cursor
        if cursor is None:
            break
    assert labels == expected["label"].tolist()
    summary = {s.column: s for s in page.summary}
    assert summary["area_um2"].min == pytest.approx(expected["area_um2"].min())

    narrow = app.measurements(run.run_id, columns=["label", "area_px"], limit=3)
    assert narrow.columns == ["label", "area_px"] and all(len(r) == 2 for r in narrow.rows)
    assert all(isinstance(r[0], int) for r in narrow.rows)

    first = app.measurements(run.run_id, filter="area_um2 > 30", limit=2)
    assert error_of(app.measurements, run.run_id, filter="area_um2 > 31", limit=2, cursor=first.next_cursor).code is (
        ErrorCode.CURSOR_EXPIRED
    )
    for kwargs, code, field in [
        ({"filter": "area > 3"}, ErrorCode.INVALID_ARGUMENT, "filter"),
        ({"sort": "size"}, ErrorCode.INVALID_ARGUMENT, "sort"),
        ({"limit": 0}, ErrorCode.INVALID_ARGUMENT, "limit"),
        ({"limit": 5001}, ErrorCode.INVALID_ARGUMENT, "limit"),
    ]:
        error = error_of(app.measurements, run.run_id, **kwargs)
        assert (error.code, error.field) == (code, field)
    assert error_of(app.measurements, "run_20261209T000000Z_00000000").code is ErrorCode.RUN_NOT_FOUND


def test_runs_without_pixel_size_refuse_micrometre_filters(make_app, catalog: InMemoryCatalog, f2_arrays) -> None:
    catalog.add(InMemorySource("file:nounits.png", f2_arrays[0], pixel_size=None, image_format="png"))
    app = make_app()
    run = segment(app, SegmentRequest(ref="file:nounits.png", params=BASELINE))
    assert run.input.pixel_size is None
    error = error_of(app.measurements, run.run_id, filter="area_um2 > 30")
    assert (error.code, error.field) == (ErrorCode.UNITS_UNAVAILABLE, "filter")
    page = app.measurements(run.run_id, filter="area_px > 120")
    assert not page.units_available
    assert "area_um2" not in page.columns


def test_reproduce_gives_identical_labels(make_app) -> None:
    app = make_app()
    original = segment(app)
    job = app.reproduce(original.run_id, client="cli")
    assert job.parent_run is None and job.ref == original.input.ref
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "succeeded"
    report = app.reproduce_report(original.run_id, finished.run_id)
    assert report.identical
    assert report.original_labels_sha256 == report.new_labels_sha256
    again = app.get_run(finished.run_id)
    assert again.input.array_sha256 == original.input.array_sha256
    assert again.params == original.params


def test_object_queries_use_level0_coordinates(make_app) -> None:
    app = make_app()
    request = SegmentRequest(
        ref=F2_REF, plane=PlaneSelection(level=1), params=BASELINE.model_copy(update={"min_size_px": 4})
    )
    run = segment(app, request)
    assert run.status == "succeeded"
    assert run.input.downsample == 2.0 and run.input.shape == (128, 128)
    assert run.input.pixel_size == PixelSize(x=1.0, y=1.0)

    table = pd.read_csv(app.artifact_path(run.run_id, "measurements.csv"))
    row = table.sort_values("area_px").iloc[-1]
    label = int(row["label"])
    cx, cy = row["centroid_x_px"], row["centroid_y_px"]
    assert app.label_at(run.run_id, (round(cx) + 0.5) * 2.0, (round(cy) + 0.5) * 2.0) == label
    assert app.label_at(run.run_id, -10.0, 5.0) == 0
    assert app.label_at(run.run_id, 10_000.0, 5.0) == 0
    assert error_of(app.label_at, run.run_id, float("nan"), 1.0).field == "x"

    detail = app.object_detail(run.run_id, label)
    assert detail.values["label"] == label and detail.values["area_px"] == int(row["area_px"])
    xs = [p.x for p in detail.contour]
    ys = [p.y for p in detail.contour]
    assert len(detail.contour) >= 4
    assert min(xs) >= row["bbox_min_x_px"] * 2.0 - 1 and max(xs) <= row["bbox_max_x_px"] * 2.0 + 1
    assert min(ys) >= row["bbox_min_y_px"] * 2.0 - 1 and max(ys) <= row["bbox_max_y_px"] * 2.0 + 1
    error = error_of(app.object_detail, run.run_id, 10_000)
    assert (error.code, error.field) == (ErrorCode.INVALID_ARGUMENT, "label")

    findings = app.qc_findings(run.run_id)
    assert all(f.bbox[2] <= 256 and f.bbox[3] <= 256 for f in findings)
    tile = app.label_tile(run.run_id, scale=1, tx=0, ty=0, mode="fill", highlight=label)
    assert tile.startswith(b"\x89PNG")
    assert app.overlay_png(run.run_id).startswith(b"\x89PNG")


def test_cancel_running_job_commits_nothing(make_app, bia_settings: Settings) -> None:
    gate = GateEngine()
    app = make_app(engines={"baseline": gate})
    job = app.start_segmentation(SegmentRequest(ref=F2_REF, params=BASELINE), client="studio")
    assert gate.entered.wait(10.0)
    requested = app.job(job.job_id, "cancel")
    assert requested.cancel_requested and requested.state == "running"
    gate.release.set()
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "cancelled"
    assert finished.error is not None and finished.error.code is ErrorCode.CANCELLED
    assert not (bia_settings.resolved_runs_dir / job.run_id).exists()
    assert list((bia_settings.resolved_runs_dir / ".partial").iterdir()) == []
    assert error_of(app.get_run, job.run_id).code is ErrorCode.RUN_NOT_FOUND
    assert "run.created" not in [e.type for e in app.events.replay(0)]

    # History lists the cancelled job under the display name a stored run of the image recorded.
    stored = segment(app)
    rows = {row.run_id: row for row in app.run_history()}
    assert rows[job.run_id].status == "cancelled" and rows[job.run_id].error_code == "CANCELLED"
    assert rows[job.run_id].image_name == rows[stored.run_id].image_name == stored.input.name


def test_failure_after_fetch_commits_a_failed_run(make_app, bia_settings: Settings) -> None:
    gate = GateEngine(fail_with=BiaError(ErrorCode.MODEL_UNAVAILABLE, "weights missing"))
    gate.release.set()
    app = make_app(engines={"baseline": gate})
    run = segment(app)
    assert run.status == "failed"
    assert run.error is not None and run.error.code is ErrorCode.MODEL_UNAVAILABLE
    assert [a.name for a in run.artifacts] == ["run.log.jsonl"]
    assert run.engine is None and run.object_count is None
    assert sorted(p.name for p in (bia_settings.resolved_runs_dir / run.run_id).iterdir()) == [
        "manifest.json",
        "run.log.jsonl",
    ]
    log = (bia_settings.resolved_runs_dir / run.run_id / "run.log.jsonl").read_text(encoding="utf-8")
    assert '"level":"ERROR","stage":"segment"' in log
    assert app.job(app.list_jobs()[0].job_id).error.code is ErrorCode.MODEL_UNAVAILABLE
    error = error_of(app.measurements, run.run_id)
    assert (error.code, error.field) == (ErrorCode.INVALID_ARGUMENT, "run_id")


def test_fetch_failure_fails_the_job_without_a_run(make_app, catalog: InMemoryCatalog, f2_arrays, bia_settings) -> None:
    class Unreachable(InMemorySource):
        def read_plane(self, t, c, z, level):
            raise BiaError(ErrorCode.SOURCE_UNREACHABLE, "remote host did not answer", field="ref")

    catalog.add(Unreachable("file:flaky.tif", f2_arrays[0], pixel_size=None))
    app = make_app()
    job = app.start_segmentation(SegmentRequest(ref="file:flaky.tif", params=BASELINE))
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "failed" and finished.error.code is ErrorCode.SOURCE_UNREACHABLE
    assert not (bia_settings.resolved_runs_dir / job.run_id).exists()


def test_requests_are_validated_before_queueing(
    make_app, catalog: InMemoryCatalog, bia_settings: Settings, tmp_path: Path
) -> None:
    rng = np.random.default_rng(1)
    big = rng.integers(0, 100, (512, 512), dtype=np.uint16)
    catalog.add(InMemorySource("file:big.tif", big, pixel_size=None, levels=2))
    settings = bia_settings.model_copy(update={"max_plane_side": 256})
    engines = {
        "baseline": BaselineEngine(),
        "cellpose": CellposeEngine(settings, model_dir=tmp_path / "no-weights"),  # offline without weights
    }
    app = make_app(settings=settings, engines=engines)
    cases = [
        (SegmentRequest(ref="file:missing.tif", params=BASELINE), ErrorCode.SOURCE_INVALID, "ref"),
        (SegmentRequest(ref="zarr:https://evil.example/a.zarr", params=BASELINE), ErrorCode.SOURCE_FORBIDDEN, "ref"),
        (SegmentRequest(ref=F2_REF, plane=PlaneSelection(z=3), params=BASELINE), ErrorCode.INVALID_ARGUMENT, "plane.z"),
        (SegmentRequest(ref=F2_REF, plane=PlaneSelection(c=1), params=BASELINE), ErrorCode.INVALID_ARGUMENT, "plane.c"),
        (
            SegmentRequest(ref=F2_REF, plane=PlaneSelection(level=5), params=BASELINE),
            ErrorCode.INVALID_ARGUMENT,
            "plane.level",
        ),
        (SegmentRequest(ref="file:big.tif", params=BASELINE), ErrorCode.INPUT_TOO_LARGE, "plane.level"),
        (
            SegmentRequest(ref=F2_REF, parent_run="run_20261209T000000Z_00000000", params=BASELINE),
            ErrorCode.RUN_NOT_FOUND,
            "parent_run",
        ),
        (SegmentRequest(ref=F2_REF), ErrorCode.MODEL_UNAVAILABLE, "params.engine"),
    ]
    for request, code, field in cases:
        error = error_of(app.start_segmentation, request)
        assert (error.code, error.field) == (code, field), request
    too_large = error_of(app.start_segmentation, SegmentRequest(ref="file:big.tif", params=BASELINE))
    assert "level=1" in (too_large.recovery or "")
    assert app.list_jobs() == []


def test_idempotent_start_returns_the_same_job(make_app) -> None:
    app = make_app(start_worker=False)
    request = SegmentRequest(ref=F2_REF, params=BASELINE, idempotency_key="abc")
    first = app.start_segmentation(request, client="mcp:test")
    assert app.start_segmentation(request, client="mcp:test").job_id == first.job_id
    changed = request.model_copy(update={"params": BASELINE.model_copy(update={"min_size_px": 3})})
    assert error_of(app.start_segmentation, changed).field == "idempotency_key"
    assert error_of(app.job, first.job_id, "explode").field == "action"
    assert error_of(app.job, first.job_id, "wait", -1).field == "timeout_s"
    assert error_of(app.job, "job_ffffffffffff").code is ErrorCode.JOB_NOT_FOUND


def test_requests_without_a_device_run_on_the_configured_device(make_app, bia_settings: Settings) -> None:
    app = make_app(settings=bia_settings.model_copy(update={"device": "auto"}))
    manifest = segment(app)
    assert manifest.params.device == "auto" and manifest.engine.device == "cpu"
    explicit = segment(app, SegmentRequest(ref=F2_REF, params=BASELINE.model_copy(update={"device": "cpu"})))
    assert explicit.params.device == "cpu"


def test_second_app_does_not_cancel_jobs_of_a_live_app(make_app, bia_settings: Settings) -> None:
    server = make_app(start_worker=False)
    queued = server.start_segmentation(SegmentRequest(ref=F2_REF, params=BASELINE))
    cli = make_app(start_worker=False)
    assert all(j.job_id != queued.job_id for j in cli.list_jobs())
    record = json.loads((bia_settings.resolved_runs_dir / ".jobs" / f"{queued.job_id}.json").read_text())
    assert record["job"]["state"] == "queued"


def test_overview_fits_its_budget_and_names_the_next_call(make_app) -> None:
    app = make_app(start_worker=False)
    assert app.overview().next == 'find_images {"limit":10}'  # offline, nothing to suggest yet
    app.ensure_demo_data()
    assert app.overview().next.startswith('inspect_image {"ref":"file:demo/f2_synthetic.ome.tif"}')
    start = datetime(2026, 12, 9, 8, 0, tzinfo=UTC)
    runs = [write_fake_run(app._store, created_at=start + timedelta(minutes=i)) for i in range(30)]
    overview = app.overview()
    size = len(json.dumps(overview.model_dump(mode="json", by_alias=True), separators=(",", ":"), ensure_ascii=False))
    assert size <= 4096
    assert 0 < len(overview.recent_runs) < 20
    assert [r.run_id for r in overview.recent_runs] == [r.run_id for r in reversed(runs)][: len(overview.recent_runs)]
    assert runs[-1].run_id in overview.next and overview.next.startswith("measurements")


def test_run_and_image_listings_page_with_expiring_cursors(make_app, catalog: InMemoryCatalog, f2_arrays) -> None:
    app = make_app(start_worker=False)
    for i in range(5):
        write_fake_run(app._store, created_at=datetime(2026, 12, 9, 9, i, tzinfo=UTC))
    first = app.list_runs(limit=2)
    assert first.total == 5 and len(first.items) == 2 and first.next_cursor
    second = app.list_runs(limit=2, cursor=first.next_cursor)
    assert [r.run_id for r in second.items] != [r.run_id for r in first.items]
    write_fake_run(app._store)
    assert error_of(app.list_runs, limit=2, cursor=second.next_cursor).code is ErrorCode.CURSOR_EXPIRED
    assert app.list_runs(ref="file:none").total == 0

    for name in ("b", "c"):
        catalog.add(InMemorySource(f"file:{name}.tif", f2_arrays[0], pixel_size=None))
    page = app.find_images(limit=2)
    assert page.total == 3 and page.next_cursor
    assert len(app.find_images(limit=2, cursor=page.next_cursor).items) == 1
    catalog.add(InMemorySource("file:d.tif", f2_arrays[0], pixel_size=None))
    assert error_of(app.find_images, limit=2, cursor=page.next_cursor).code is ErrorCode.CURSOR_EXPIRED


def test_image_reads_status_demo_data_and_mcp_registry(make_app, bia_settings: Settings) -> None:
    app = make_app(start_worker=False)
    meta = app.inspect_image(F2_REF)
    assert (meta.size_x, meta.size_y, len(meta.levels)) == (256, 256, 2)
    histogram = app.histogram(F2_REF, PlaneSelection(), bins=64)
    assert sum(histogram.counts) == 256 * 256 and len(histogram.bins) == 65
    assert histogram.plane.z == 0 and histogram.min <= histogram.p1 <= histogram.p99 <= histogram.max
    assert error_of(app.histogram, F2_REF, PlaneSelection(), bins=1).field == "bins"
    channels = [ChannelRender(index=0, color="#FFFFFF", low=0, high=2000)]
    tile = app.image_tile(F2_REF, t=0, z=0, scale=1, tx=0, ty=0, channels=channels)
    assert error_of(app.image_tile, F2_REF, t=0, z=0, scale=1, tx=0, ty=0, channels=[]).field == "channels"
    assert tile.startswith(b"\x89PNG")

    status = app.status()
    assert status.device == "cpu" and status.queue.capacity == bia_settings.queue_capacity
    assert [e.name for e in status.engines] == ["cellpose", "bioimageio", "baseline"] and status.offline
    assert status.mcp_stdio_command == [
        sys.executable,
        "-m",
        "bioimage_agent",
        "mcp",
        "--server-url",
        bia_settings.local_origin,
    ]

    refs = app.ensure_demo_data()
    demo = bia_settings.resolved_data_root / "demo" / "f2_synthetic.ome.tif"
    assert refs == ["file:demo/f2_synthetic.ome.tif"] and demo.is_file()
    stamp = demo.stat().st_mtime_ns
    assert app.ensure_demo_data() == refs and demo.stat().st_mtime_ns == stamp
    assert tifffile.imread(demo).shape == (256, 256)
    assert [p.name for p in demo.parent.iterdir()] == ["f2_synthetic.ome.tif"]

    now = datetime.now(UTC)
    for i in range(3):
        app.record_mcp_call(
            McpCallRecord(
                call_id=f"c{i}",
                ts=now,
                client="claude",
                transport="http",
                method="tools/call",
                tool="overview",
                request_bytes=10,
                response_bytes=100 + i,
                latency_ms=1.0,
                ok=True,
            )
        )
    assert [c.call_id for c in app.mcp_calls(2)] == ["c2", "c1"]
    app.mcp_client_seen("s1", "claude 1.0", "http")
    app.mcp_client_seen("s1", "claude 1.0", "http")
    (client,) = app.mcp_clients()
    assert (client.session_id, client.calls) == ("s1", 2)
    assert app.status().mcp_clients == 1
    app.mcp_client_gone("s1")
    assert app.mcp_clients() == []
    client_events = [e.data for e in app.events.replay(0) if e.type == "mcp.client"]
    assert [d["connected"] for d in client_events] == [True, False]
    assert len([e for e in app.events.replay(0) if e.type == "mcp.call"]) == 3
    assert error_of(app.mcp_calls, 0).field == "limit"


@pytest.mark.parametrize(
    "failure",
    [
        OSError(errno.EROFS, "Read-only file system"),
        PermissionError(errno.EACCES, "Permission denied"),
    ],
    ids=["read-only", "permission"],
)
def test_demo_data_on_an_unwritable_data_root_is_a_typed_error(
    make_app, bia_settings: Settings, monkeypatch: pytest.MonkeyPatch, failure: OSError
) -> None:
    def refuse(path: Path) -> None:
        path.write_bytes(b"partial")
        raise failure

    monkeypatch.setattr(app_module.fixtures, "write_synthetic", refuse)
    app = make_app(start_worker=False)
    error = error_of(app.ensure_demo_data)
    assert (error.code, error.field) == (ErrorCode.INVALID_ARGUMENT, "data_root")
    assert str(bia_settings.resolved_data_root) in error.message and failure.strerror in error.message
    assert error.recovery is not None and "BIA_DATA_ROOT" in error.recovery and "10001" in error.recovery
    assert isinstance(error.__cause__, OSError)
    assert list((bia_settings.resolved_data_root / "demo").iterdir()) == []


def test_demo_data_keeps_other_storage_failures_unexpected(make_app, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(path: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(app_module.fixtures, "write_synthetic", full)
    with pytest.raises(OSError) as caught:
        make_app(start_worker=False).ensure_demo_data()
    assert caught.value.errno == errno.ENOSPC and not isinstance(caught.value, BiaError)


def test_close_is_idempotent_and_closes_sources(make_app, f2_source: InMemorySource) -> None:
    app = make_app(start_worker=False)
    app.inspect_image(F2_REF)
    app.close()
    app.close()
    assert f2_source.closed
    assert app.status().ready is False


def test_artifact_access_is_limited_to_listed_names(make_app) -> None:
    app = make_app(start_worker=False)
    run = write_fake_run(app._store)
    assert app.artifact_path(run.run_id, "run.log.jsonl").name == "run.log.jsonl"
    assert error_of(app.artifact_path, run.run_id, "../../secret").code is ErrorCode.INVALID_ARGUMENT
    assert error_of(app.get_run, "..\\..\\x").code is ErrorCode.RUN_NOT_FOUND
    assert app.get_run(run.run_id) is not app.get_run(run.run_id)  # copies: callers cannot mutate the index
    assert isinstance(app.artifact_path(run.run_id, "manifest.json"), Path)


# --------------------------------------------------------------------------- pipeline helpers


def test_postprocess_drops_small_objects_and_relabels_in_order() -> None:
    labels = np.array([[0, 4, 4, 0], [9, 9, 9, 0], [0, 0, 2, 0]], dtype=np.int32)
    out, removed = postprocess_labels(labels, 2)
    np.testing.assert_array_equal(out, [[0, 1, 1, 0], [2, 2, 2, 0], [0, 0, 0, 0]])
    assert removed == 1 and out.dtype == np.uint16
    sparse = np.array([[0, 2**40, 2**40], [7, 0, 0]], dtype=np.int64)
    out, removed = postprocess_labels(sparse, 1)
    np.testing.assert_array_equal(out, [[0, 2, 2], [1, 0, 0]])
    assert removed == 0
    assert int(postprocess_labels(np.zeros((3, 3), np.uint32), 5)[0].max()) == 0


def test_normalisation_maps_percentiles_without_clipping() -> None:
    plane = np.arange(100, dtype=np.uint16).reshape(10, 10)
    image, low, high, nonfinite = normalize_plane(plane, 1.0, 99.0)
    assert image.dtype == np.float32 and nonfinite == 0
    assert image.min() < 0 < 1 < image.max()
    np.testing.assert_allclose(image * (high - low) + low, plane, atol=1e-4)
    flat, low, high, _ = normalize_plane(np.full((4, 4), 7, np.uint16), 1.0, 99.8)
    assert (low, high) == (7.0, 7.0) and not flat.any()
    noisy = np.array([[1.0, np.nan], [np.inf, 3.0]], dtype=np.float32)
    cleaned, _, _, nonfinite = normalize_plane(noisy, 0.0, 100.0)
    assert nonfinite == 2 and np.isfinite(cleaned).all()


def test_plane_resolution_and_analysis_pixel_size() -> None:
    stack = np.zeros((2, 3, 5, 16, 16), dtype=np.uint16)
    meta = InMemorySource("file:stack.tif", stack, pixel_size=PixelSize(x=0.2, y=0.3, z=1.0), levels=2).metadata()
    assert resolve_plane(meta, PlaneSelection()).z == 2
    assert resolve_plane(meta, PlaneSelection(z="max", t=1, c=2, level=1)).selection() == PlaneSelection(
        t=1, c=2, z="max", level=1
    )
    for plane, field in [
        (PlaneSelection(t=2), "plane.t"),
        (PlaneSelection(c=3), "plane.c"),
        (PlaneSelection(z=5), "plane.z"),
        (PlaneSelection(level=2), "plane.level"),
    ]:
        assert error_of(resolve_plane, meta, plane).field == field
    assert analysis_pixel_size(meta, 1) == PixelSize(x=0.4, y=0.6, z=1.0)
