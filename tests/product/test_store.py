"""Run store: partial write and single-rename commit, sweep, immutability, validation, caches, watcher."""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from conftest import F2_REF, write_fake_run

from bioimage_agent import labels_io, measure
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    InputRecord,
    PixelSize,
    PlaneSelection,
    RunManifest,
    SegmentationParams,
)
from bioimage_agent.environment import environment_record
from bioimage_agent.store import FsRunStore, LruCache


@pytest.fixture
def store(tmp_path: Path):
    store = FsRunStore(tmp_path / "runs")
    yield store
    store.close()


def _real_run(store: FsRunStore, image: np.ndarray, labels: np.ndarray) -> RunManifest:
    pixel_size = PixelSize(x=0.5, y=0.5)
    run_id = store.reserve_run_id()
    draft = store.begin(run_id)
    labels_io.write_labels(draft.labels_path, labels, pixel_size)
    measure.write_csv(measure.measure(labels, image, pixel_size), draft.measurements_path)
    draft.log_path.write_text("{}\n", encoding="utf-8")
    now = datetime.now(UTC)
    manifest = RunManifest(
        run_id=run_id,
        status="succeeded",
        created_at=now,
        finished_at=now,
        input=InputRecord(
            ref=F2_REF,
            name="F2",
            format="ome-tiff",
            plane=PlaneSelection(),
            z_resolved=0,
            shape=labels.shape,
            dtype=str(image.dtype),
            downsample=1.0,
            array_sha256="1" * 64,
            pixel_size=pixel_size,
        ),
        params=SegmentationParams(engine="baseline"),
        environment=environment_record(),
        object_count=int(labels.max()),
        artifacts=draft.artifacts(),
    )
    return store.commit(run_id, manifest)


def test_commit_is_one_rename_and_lists_newest_first(tmp_path: Path) -> None:
    created = []
    store = FsRunStore(tmp_path / "runs", on_created=created.append)
    try:
        start = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
        older = write_fake_run(store, created_at=start)
        newer = write_fake_run(store, created_at=start + timedelta(minutes=1))

        assert [s.run_id for s in store.list()] == [newer.run_id, older.run_id]
        assert [s.run_id for s in created] == [older.run_id, newer.run_id]
        assert list(store.partial_dir.iterdir()) == []
        run_dir = store.root / older.run_id
        assert sorted(p.name for p in run_dir.iterdir()) == ["manifest.json", "overlay.png", "run.log.jsonl"]
        on_disk = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
        assert on_disk == older == store.get(older.run_id)
        for artifact in older.artifacts:
            data = (run_dir / artifact.name).read_bytes()
            assert hashlib.sha256(data).hexdigest() == artifact.sha256
            assert len(data) == artifact.bytes
        assert store.count() == 2
        assert store.total_bytes() > sum(a.bytes for a in older.artifacts)
        assert store.list(ref="file:other.tif") == []
        assert store.newest_run_id() == newer.run_id
    finally:
        store.close()


def test_committed_run_is_never_rewritten(store: FsRunStore) -> None:
    manifest = write_fake_run(store)
    path = store.root / manifest.run_id / "manifest.json"
    before = path.read_bytes()

    with pytest.raises(BiaError) as begin_error:
        store.begin(manifest.run_id)
    assert begin_error.value.code is ErrorCode.INTERNAL

    # A second partial directory with the same ID (another writer) cannot replace the committed run.
    (store.partial_dir / manifest.run_id).mkdir()
    (store.partial_dir / manifest.run_id / "run.log.jsonl").write_text('{"message":"synthetic run"}\n')
    with pytest.raises(BiaError) as commit_error:
        store.commit(manifest.run_id, manifest)
    assert commit_error.value.code is ErrorCode.INTERNAL
    assert path.read_bytes() == before


def test_startup_sweep_removes_only_partials_of_dead_writers(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    live = FsRunStore(root)  # stands for another live process sharing the store
    try:
        live_id = live.reserve_run_id()
        live.begin(live_id).log_path.write_text("x")
        dead_id = "run_20261209T120000Z_deadbeef"
        (root / ".partial" / dead_id).mkdir()
        (root / ".partial" / dead_id / "labels.ome.tif").write_bytes(b"partial")
        (root / ".partial" / f"{dead_id}.owner").write_text("0123456789ab")
        orphan = root / ".partial" / "run_20261209T120001Z_00000000"
        orphan.mkdir()

        fresh = FsRunStore(root)
        try:
            assert not (root / ".partial" / dead_id).exists()
            assert not (root / ".partial" / f"{dead_id}.owner").exists()
            assert not orphan.exists()
            assert (root / ".partial" / live_id).is_dir()
            assert fresh.owner_alive(live.instance_id)
        finally:
            fresh.close()
    finally:
        live.close()

    after = FsRunStore(root)  # the writer is gone now: its partial run is swept
    try:
        assert not (root / ".partial" / live_id).exists()
        assert not after.owner_alive(live.instance_id)
    finally:
        after.close()


def test_artifact_lookup_is_restricted_to_manifest_names(store: FsRunStore) -> None:
    manifest = write_fake_run(store)
    run_dir = store.root / manifest.run_id
    assert store.artifact_path(manifest.run_id, "overlay.png") == run_dir / "overlay.png"
    assert store.artifact_path(manifest.run_id, "manifest.json") == run_dir / "manifest.json"
    for name in ["../manifest.json", "..", "labels.ome.tif", "/etc/passwd", "C:\\Windows\\win.ini", "", "OVERLAY.PNG"]:
        with pytest.raises(BiaError) as error:
            store.artifact_path(manifest.run_id, name)
        assert error.value.code is ErrorCode.INVALID_ARGUMENT
        assert error.value.field == "name"
    for run_id in ["../runs", "run_x", "run_20261209T120000Z_DEADBEEF", "", "run_20261209T120000Z_00000001"]:
        with pytest.raises(BiaError) as error:
            store.artifact_path(run_id, "overlay.png")
        assert error.value.code is ErrorCode.RUN_NOT_FOUND


def test_invalid_run_directories_are_skipped(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    seed = FsRunStore(root)
    valid = write_fake_run(seed)
    seed.close()
    text = (root / valid.run_id / "manifest.json").read_text(encoding="utf-8")

    empty = root / "run_20261209T120000Z_0badf00d"
    empty.mkdir()
    (empty / "manifest.json").write_text("{}", encoding="utf-8")
    renamed = root / "run_20261209T120000Z_0badf00e"
    renamed.mkdir()
    (renamed / "manifest.json").write_text(text, encoding="utf-8")  # names another run
    escaping = root / "run_20261209T120000Z_0badf00f"
    escaping.mkdir()
    tampered = text.replace(valid.run_id, escaping.name).replace('"run.log.jsonl"', '"../run.log.jsonl"')
    (escaping / "manifest.json").write_text(tampered, encoding="utf-8")
    (root / "not-a-run").mkdir()

    store = FsRunStore(root)
    try:
        assert [s.run_id for s in store.list()] == [valid.run_id]
        for bad in (empty.name, renamed.name, escaping.name):
            with pytest.raises(BiaError) as error:
                store.get(bad)
            assert error.value.code is ErrorCode.RUN_NOT_FOUND
    finally:
        store.close()


def test_runs_of_other_processes_are_found_and_watched(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    seen: list[str] = []
    arrived = threading.Event()

    def on_created(summary) -> None:
        seen.append(summary.run_id)
        arrived.set()

    watching = FsRunStore(root, on_created=on_created)
    other = FsRunStore(root)
    try:
        watching.start_watcher(interval_s=0.05)
        manifest = write_fake_run(other)
        assert arrived.wait(5.0)
        assert seen == [manifest.run_id]
        assert watching.get(manifest.run_id).run_id == manifest.run_id
        watching.stop_watcher()

        # Without a watcher, get() still finds a run committed elsewhere, and reports it once.
        second = write_fake_run(other)
        assert watching.get(second.run_id) == second
        assert seen == [manifest.run_id, second.run_id]
        watching.refresh()
        assert seen == [manifest.run_id, second.run_id]
    finally:
        other.close()
        watching.close()


def test_label_and_measurement_caches(store: FsRunStore, f2_arrays) -> None:
    image, labels = f2_arrays
    run = _real_run(store, image, labels)
    first = store.labels(run.run_id)
    assert first is store.labels(run.run_id)
    assert not first.flags.writeable
    np.testing.assert_array_equal(first, labels)
    table = store.measurements(run.run_id)
    assert table is store.measurements(run.run_id)
    assert len(table) == int(labels.max())

    failed = write_fake_run(store, status="failed")
    with pytest.raises(BiaError) as error:
        store.labels(failed.run_id)
    assert error.value.code is ErrorCode.INVALID_ARGUMENT
    assert error.value.field == "run_id"


def test_lru_cache_bounds_entries_and_bytes() -> None:
    cache: LruCache[str, bytes] = LruCache(max_entries=3, max_bytes=10, size_of=len)
    for key in "abc":
        cache.get_or_load(key, lambda k=key: k.encode() * 3)
    assert len(cache) == 3
    cache.get_or_load("a", lambda: b"unused")  # hit: "a" becomes most recent
    cache.get_or_load("d", lambda: b"dddd")  # 13 bytes > 10: evicting the oldest ("b") leaves 10
    assert len(cache) == 3
    loads = []
    cache.get_or_load("a", lambda: loads.append("a") or b"aaa")
    cache.get_or_load("b", lambda: loads.append("b") or b"bbb")
    assert loads == ["b"]
    assert cache.get_or_load("huge", lambda: b"x" * 100) == b"x" * 100  # larger than the bound: not cached
    assert len(cache) <= 3
