"""task_0006: edited labels become ``manual-edit`` child runs; OME-Zarr export; napari view and launcher.

Real App, real store, real baseline engine and real measurement on the in-memory
F2 source. Tests that build a napari viewer run only where napari and Qt are
installed (the optional ``napari`` extra); CI covers the import path.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tracemalloc
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import tifffile
import zarr
from conftest import F2_REF, InMemoryCatalog, InMemorySource
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr, ValidationError

from bioimage_agent import launcher, measure
from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    LabelEdit,
    PixelSize,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
)
from bioimage_agent.edits import diff_labels
from bioimage_agent.fixtures import F2_PIXEL_SIZE_UM
from bioimage_agent.labels_io import LABEL_FILE_RECOVERY, label_file_format, read_label_file, write_labels
from bioimage_agent.settings import Settings
from bioimage_agent.store import OME_ZARR_NAME, directory_digest

BASELINE = SegmentationParams(engine="baseline")
ZARR_REF = "file:demo/f2_local.ome.zarr"
BASE = "http://127.0.0.1:8765"


def segment(app: App, ref: str = F2_REF, level: int = 0) -> RunManifest:
    job = app.start_segmentation(SegmentRequest(ref=ref, params=BASELINE, plane={"level": level}), client="cli")
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "succeeded", finished
    return app.get_run(finished.run_id)


def error_of(call: Any, *args: Any, **kwargs: Any) -> BiaError:
    with pytest.raises(BiaError) as caught:
        call(*args, **kwargs)
    return caught.value


def tree(path: Path) -> dict[str, str]:
    return {
        p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def tiff_bytes(labels: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    tifffile.imwrite(buffer, labels)
    return buffer.getvalue()


def npy_bytes(array: np.ndarray, **kwargs: Any) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, array, **kwargs)
    return buffer.getvalue()


def edit(labels: np.ndarray) -> tuple[np.ndarray, int, int, int]:
    """Erase the first label, grow the second by a 3-px band, paint a new label in the background."""
    edited = labels.astype(np.int32).copy()
    ids = np.unique(labels[labels > 0])
    removed, changed = int(ids[0]), int(ids[1])
    edited[labels == removed] = 0
    ys, xs = np.nonzero(labels == changed)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    band = np.zeros_like(labels, dtype=bool)
    band[max(y0 - 3, 0) : y1 + 4, max(x0 - 3, 0) : x1 + 4] = True
    edited[band & (labels == 0)] = changed
    background = np.argwhere(edited == 0)
    y, x = background[len(background) // 2]
    added = int(ids.max()) + 7  # label values are kept, gaps are allowed
    patch = edited[max(y - 2, 0) : y + 3, max(x - 2, 0) : x + 3]  # a view: painting it paints `edited`
    patch[patch == 0] = added
    return edited, removed, changed, added


@pytest.fixture
def zarr_catalog(catalog: InMemoryCatalog, f2_arrays: tuple[np.ndarray, np.ndarray]) -> InMemoryCatalog:
    catalog.add(
        InMemorySource(
            ZARR_REF,
            f2_arrays[0],
            pixel_size=PixelSize(x=F2_PIXEL_SIZE_UM, y=F2_PIXEL_SIZE_UM),
            levels=2,
            name="F2 zarr",
            image_format="ome-zarr",
        )
    )
    return catalog


# ---------------------------------------------------------------------------- label files and diff


def test_label_file_formats_and_refusals() -> None:
    labels = np.zeros((8, 9), dtype=np.uint16)
    labels[2:5, 3:6] = 300
    buffer = io.BytesIO()
    tifffile.imwrite(buffer, labels, ome=True)
    png = io.BytesIO()
    Image.fromarray(labels).save(png, format="PNG")
    cases = {
        "a.ome.tif": (buffer.getvalue(), "ome-tiff"),
        "dir/b.TIF": (tiff_bytes(labels[None]), "tiff"),
        "C:\\edits\\c.png": (png.getvalue(), "png"),
        "d.npy": (npy_bytes(labels.astype(np.int64)), "npy"),
    }
    for name, (data, fmt) in cases.items():
        array, detected = read_label_file(data, name)
        assert detected == fmt
        assert array.shape == (8, 9) and np.array_equal(array, labels), name
    mask, _ = read_label_file(npy_bytes(labels > 0), "mask.npy")
    assert mask.dtype == np.uint8 and int(mask.max()) == 1
    assert label_file_format("x.ome.tiff") == "ome-tiff"
    assert error_of(label_file_format, "labels.jpg").code is ErrorCode.INVALID_ARGUMENT
    assert error_of(read_label_file, npy_bytes(labels.astype(np.float32)), "f.npy").code is ErrorCode.SOURCE_INVALID
    assert error_of(read_label_file, npy_bytes(-labels.astype(np.int32)), "n.npy").code is ErrorCode.SOURCE_INVALID
    pickled = npy_bytes(np.array([{"x": 1}], dtype=object), allow_pickle=True)
    assert error_of(read_label_file, pickled, "p.npy").code is ErrorCode.SOURCE_INVALID  # never unpickled
    assert error_of(read_label_file, npy_bytes(np.zeros((2, 3, 4), np.uint8)), "s.npy").code is ErrorCode.SOURCE_INVALID
    rgb = io.BytesIO()
    Image.fromarray(np.zeros((4, 4, 3), np.uint8)).save(rgb, format="PNG")
    assert error_of(read_label_file, rgb.getvalue(), "rgb.png").code is ErrorCode.SOURCE_INVALID
    assert error_of(read_label_file, b"not a tiff", "x.tif").code is ErrorCode.SOURCE_INVALID
    # A one-object mask saved as a 1-bit TIFF (tifffile, Fiji, scikit-image) reads like the .npy mask.
    bool_tiff, fmt = read_label_file(tiff_bytes(labels > 0), "mask.tif")
    assert fmt == "tiff" and bool_tiff.dtype == np.uint8 and np.array_equal(bool_tiff, mask)


def zeros_tiff(shape: tuple[int, int], dtype: str) -> bytes:
    """A zlib TIFF of zeros written tile by tile: a few hundred KiB on disk, ``shape`` × itemsize decoded."""
    tile = (1024, 1024)
    count = -(-shape[0] // tile[0]) * -(-shape[1] // tile[1])

    def tiles() -> Iterator[np.ndarray]:
        for _ in range(count):
            yield np.zeros(tile, dtype)

    buffer = io.BytesIO()
    tifffile.imwrite(buffer, tiles(), shape=shape, dtype=dtype, tile=tile, compression="zlib")
    return buffer.getvalue()


def test_label_file_errors_name_the_file_field() -> None:
    labels = np.zeros((8, 9), dtype=np.int32)
    labels[2:5, 3:6] = 3
    cases = {
        "float.tif": (tiff_bytes(labels.astype(np.float32)), ErrorCode.SOURCE_INVALID),
        "negative.tif": (tiff_bytes(-labels), ErrorCode.SOURCE_INVALID),
        "negative.npy": (npy_bytes(-labels), ErrorCode.SOURCE_INVALID),
        "garbage.png": (b"not a png", ErrorCode.SOURCE_INVALID),
        "huge.tif": (zeros_tiff((8192, 8200), "uint8"), ErrorCode.INPUT_TOO_LARGE),
    }
    for name, (data, code) in cases.items():
        error = error_of(read_label_file, data, name)
        assert (error.code, error.field, error.recovery) == (code, "file", LABEL_FILE_RECOVERY), name


def test_label_file_shape_is_checked_before_the_pixels_are_decoded() -> None:
    # 8192 × 8192 uint64 zeros: about 0.5 MiB of zlib TIFF that decodes to 512 MiB.
    bomb = zeros_tiff((8192, 8192), "uint64")
    assert len(bomb) < 2 * 1024 * 1024
    tracemalloc.start()
    try:
        error = error_of(read_label_file, bomb, "bomb.tif", expected_shape=(256, 256))
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert (error.code, error.field) == (ErrorCode.INVALID_ARGUMENT, "file")
    assert "8192 × 8192" in error.message and "256 × 256" in error.message
    assert peak < 16 * 1024 * 1024, peak  # the header was enough; nothing near 512 MiB was allocated

    # .npy and PNG are refused from their headers too.
    header_only = npy_bytes(np.zeros((300, 256), np.int64))
    assert error_of(read_label_file, header_only, "x.npy", expected_shape=(256, 256)).code is ErrorCode.INVALID_ARGUMENT
    png = io.BytesIO()
    Image.fromarray(np.zeros((256, 300), np.uint16)).save(png, format="PNG")
    assert error_of(read_label_file, png.getvalue(), "x.png", expected_shape=(256, 256)).code is (
        ErrorCode.INVALID_ARGUMENT
    )
    ok, _ = read_label_file(header_only, "x.npy", expected_shape=(300, 256))
    assert ok.shape == (300, 256)


def test_diff_labels_counts_by_label_value() -> None:
    parent = np.zeros((6, 6), np.uint16)
    parent[0:2, 0:2] = 1
    parent[3:5, 3:5] = 2
    parent[0:2, 4:6] = 3
    child = parent.copy()
    child[parent == 1] = 0  # removed
    child[5, 3] = 2  # changed (grown)
    child[4:6, 0:2] = 9  # added
    diff = diff_labels(parent, child)
    assert diff.added.tolist() == [9]
    assert diff.removed.tolist() == [1]
    assert diff.changed.tolist() == [2]
    assert diff.unchanged == 1  # label 3
    assert diff.changed_pixels == 4 + 1 + 4


# ---------------------------------------------------------------------------- import round trip


def test_import_labels_creates_a_remeasured_child_and_keeps_the_parent(make_app, bia_settings: Settings) -> None:
    app = make_app()
    parent = segment(app)
    parent_dir = bia_settings.resolved_runs_dir / parent.run_id
    before = tree(parent_dir)
    labels = tifffile.imread(parent_dir / "labels.ome.tif")
    edited, removed, changed, added = edit(labels)
    data = tiff_bytes(edited)

    child = app.import_labels(parent.run_id, data, "edited_labels.tif", client="cli")

    assert tree(parent_dir) == before  # parent bytes unchanged
    assert child.parent_run == parent.run_id and child.edit_source == "manual-edit"
    assert child.engine is not None and child.engine.name == "manual-edit"
    assert child.engine.effective_params["base_engine"] == "baseline"
    assert child.input == parent.input and child.params == parent.params
    assert [a.name for a in child.artifacts] == ["labels.ome.tif", "measurements.csv", "overlay.png", "run.log.jsonl"]
    assert child.edit == LabelEdit(
        file_name="edited_labels.tif",
        file_format="tiff",
        file_bytes=len(data),
        file_sha256=hashlib.sha256(data).hexdigest(),
        parent_labels_sha256=child.edit.parent_labels_sha256,
        labels_sha256=child.edit.labels_sha256,
        added_count=1,
        removed_count=1,
        changed_count=1,
        unchanged_count=len(np.unique(labels)) - 1 - 2,
        changed_pixels=int(np.count_nonzero(edited != labels)),
        added=[added],
        removed=[removed],
        changed=[changed],
    )
    assert child.object_count == len(np.unique(edited)) - 1
    assert [t.stage for t in child.timings] == ["fetch", "measure", "write"]

    child_dir = bia_settings.resolved_runs_dir / child.run_id
    stored = tifffile.imread(child_dir / "labels.ome.tif")
    assert np.array_equal(stored, edited) and stored.dtype == np.uint16
    table = pd.read_csv(child_dir / "measurements.csv")
    expected = measure.measure(edited.astype(np.uint16), app.view_data(parent.run_id).plane, parent.input.pixel_size)
    pd.testing.assert_frame_equal(table, expected, check_dtype=False)
    old = pd.read_csv(parent_dir / "measurements.csv").set_index("label")
    new = table.set_index("label")
    assert removed not in new.index and added in new.index
    assert new.loc[changed, "area_px"] > old.loc[changed, "area_px"]
    page = app.measurements(child.run_id, filter=f"area_px >= {int(new.loc[added, 'area_px'])}", limit=5000)
    assert page.total == child.object_count
    assert app.qc_findings(child.run_id) is not None

    lineage = app.lineage(child.run_id)
    assert [(e.parent, e.child, e.edit_source, e.change) for e in lineage.edges] == [
        (parent.run_id, child.run_id, "manual-edit", "manual-edit +1 −1 ~1")
    ]
    summary = next(r for r in app.list_runs().items if r.run_id == child.run_id)
    assert summary.engine == "manual-edit"
    history = next(r for r in app.run_history() if r.run_id == child.run_id)
    assert history.engine == "manual-edit"
    compare = app.compare_runs(parent.run_id, child.run_id)
    assert compare.relation == "a-parent-of-b" and compare.object_count_delta == 0 and compare.same_input
    refused = error_of(app.reproduce, child.run_id)
    assert refused.code is ErrorCode.INVALID_ARGUMENT and parent.run_id in (refused.recovery or "")

    # A child of the child works the same way (labels compared with its own parent).
    again = edited.copy()
    again[again == added] = 0
    grandchild = app.import_labels(child.run_id, npy_bytes(again), "second.npy")
    assert grandchild.parent_run == child.run_id and grandchild.edit is not None
    assert grandchild.edit.removed == [added] and grandchild.edit.file_format == "npy"
    assert grandchild.engine is not None and grandchild.engine.effective_params["base_engine"] == "baseline"
    assert grandchild.engine.effective_params["base_model_id"] == parent.engine.model_id
    assert grandchild.engine.effective_params.get("normalization") == child.engine.effective_params.get("normalization")


def test_import_labels_replay_returns_the_existing_child(make_app, bia_settings: Settings) -> None:
    app = make_app()
    parent = segment(app)
    edited = edit(app.view_data(parent.run_id).labels)[0]
    data = tiff_bytes(edited)
    first = app.import_labels(parent.run_id, data, "edited.tif", client="cli")
    again = app.import_labels(parent.run_id, data, "edited.tif", client="cli")
    # Same label content in another container (a retry from another tool) is the same edit too.
    as_npy = app.import_labels(parent.run_id, npy_bytes(edited.astype(np.uint32)), "edited.npy", client="api")
    assert again == first and as_npy == first
    runs = {r.run_id for r in app.list_runs(limit=500).items}
    assert runs == {parent.run_id, first.run_id}
    # Different labels still make a new child.
    other = edited.copy()
    other[other == int(np.unique(other[other > 0])[-1])] = 0
    second = app.import_labels(parent.run_id, npy_bytes(other), "other.npy")
    assert second.run_id != first.run_id and second.parent_run == parent.run_id


def test_import_labels_refusals(make_app, catalog: InMemoryCatalog, bia_settings: Settings, f2_arrays) -> None:
    app = make_app()
    parent = segment(app)
    labels = tifffile.imread(bia_settings.resolved_runs_dir / parent.run_id / "labels.ome.tif")
    edited = edit(labels)[0]

    wrong = error_of(app.import_labels, parent.run_id, npy_bytes(edited[:-1]), "x.npy")
    assert (wrong.code, wrong.field) == (ErrorCode.INVALID_ARGUMENT, "file")
    same = error_of(app.import_labels, parent.run_id, tiff_bytes(labels), "same.tif")
    assert (same.code, same.field) == (ErrorCode.INVALID_ARGUMENT, "file")
    assert error_of(app.import_labels, parent.run_id, npy_bytes(edited), "x.bmp").code is ErrorCode.INVALID_ARGUMENT
    assert error_of(app.import_labels, "run_20990101T000000Z_00000000", npy_bytes(edited), "x.npy").code is (
        ErrorCode.RUN_NOT_FOUND
    )
    small = make_app(settings=bia_settings.model_copy(update={"max_labels_upload_bytes": 1024 * 1024}))
    big = error_of(small.import_labels, parent.run_id, b"\0" * (1024 * 1024 + 1), "big.npy")
    assert (big.code, big.field) == (ErrorCode.INPUT_TOO_LARGE, "file")

    # The source plane changed since the run: measurements would not describe the analysed image.
    catalog.add(InMemorySource(F2_REF, f2_arrays[0] + 1, pixel_size=None, levels=2, name="F2"))
    changed_app = make_app()
    stale = error_of(changed_app.import_labels, parent.run_id, npy_bytes(edited), "x.npy")
    assert (stale.code, stale.field) == (ErrorCode.SOURCE_INVALID, "ref")
    runs = {r.run_id for r in app.list_runs(limit=500).items}
    assert runs == {parent.run_id}  # nothing committed by any refusal
    assert not any((bia_settings.resolved_runs_dir / ".partial").iterdir())


def test_manifest_edit_requires_manual_edit_lineage(make_app) -> None:
    app = make_app()
    parent = segment(app)
    edit_record = LabelEdit(
        file_name="x.npy",
        file_format="npy",
        file_bytes=1,
        file_sha256="0" * 64,
        parent_labels_sha256="0" * 64,
        labels_sha256="0" * 64,
        added_count=0,
        removed_count=0,
        changed_count=0,
        unchanged_count=0,
        changed_pixels=0,
    )
    with pytest.raises(ValidationError):
        RunManifest.model_validate({**parent.model_dump(by_alias=True), "edit": edit_record.model_dump()})


# ---------------------------------------------------------------------------- OME-Zarr export


def test_local_ome_zarr_runs_carry_an_ngff_labels_group(make_app, zarr_catalog, bia_settings: Settings) -> None:
    app = make_app()
    run = segment(app, ZARR_REF, level=1)
    run_dir = bia_settings.resolved_runs_dir / run.run_id
    export = run_dir / OME_ZARR_NAME
    info = run.artifact(OME_ZARR_NAME)
    assert info is not None and info.media_type == "application/x-ome-zarr"
    assert (info.bytes, info.sha256) == directory_digest(export)

    root = zarr.open_group(str(export), mode="r", zarr_format=2)
    attrs = root.attrs.asdict()
    scale = attrs["multiscales"][0]["datasets"][0]["coordinateTransformations"][0]["scale"]
    assert attrs["multiscales"][0]["version"] == "0.4" and scale == [2 * F2_PIXEL_SIZE_UM] * 2
    assert attrs["multiscales"][0]["axes"][0] == {"name": "y", "type": "space", "unit": "micrometer"}
    window = attrs["omero"]["channels"][0]["window"]
    normalization = run.engine.effective_params["normalization"]
    assert (window["start"], window["end"]) == (normalization["low_value"], normalization["high_value"])
    assert attrs["omero"]["channels"][0]["label"] == "ch0"
    assert root["labels"].attrs.asdict() == {"labels": ["segmentation"]}
    label_attrs = root["labels/segmentation"].attrs.asdict()
    assert label_attrs["image-label"] == {"version": "0.4", "source": {"image": "../../"}}
    view = app.view_data(run.run_id)
    assert np.array_equal(root["0"][:], view.plane)
    assert np.array_equal(root["labels/segmentation/0"][:], tifffile.imread(run_dir / "labels.ome.tif"))

    # Children of a local OME-Zarr run export too; runs of other inputs do not.
    edited = edit(view.labels)[0]
    child = app.import_labels(run.run_id, npy_bytes(edited), "e.npy")
    child_export = bia_settings.resolved_runs_dir / child.run_id / OME_ZARR_NAME
    assert np.array_equal(zarr.open_group(str(child_export), mode="r")["labels/segmentation/0"][:], edited)
    other = segment(app)
    assert other.artifact(OME_ZARR_NAME) is None

    archive = zipfile.ZipFile(io.BytesIO(app.artifact_archive(run.run_id, OME_ZARR_NAME)))
    assert "labels.ome.zarr/labels/segmentation/.zattrs" in archive.namelist()
    assert error_of(app.artifact_archive, run.run_id, "labels.ome.tif").code is ErrorCode.INVALID_ARGUMENT
    absent = error_of(app.artifact_archive, other.run_id, OME_ZARR_NAME)
    assert absent.code is ErrorCode.INVALID_ARGUMENT and "local OME-Zarr" in (absent.recovery or "")


# ---------------------------------------------------------------------------- REST


def test_rest_import_labels_upload_and_zip_download(make_app, zarr_catalog, bia_settings: Settings) -> None:
    app = make_app()
    run = segment(app, ZARR_REF)
    edited = edit(app.view_data(run.run_id).labels)[0]
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web"})
    with TestClient(create_api(app, settings, mount_mcp=False), base_url=BASE) as client:
        response = client.post(
            f"/api/runs/{run.run_id}/import-labels",
            params={"filename": "edited.npy"},
            content=npy_bytes(edited),
            headers={"Content-Type": "application/octet-stream", "X-BIA-Client": "studio"},
        )
        assert response.status_code == 201, response.text
        child = response.json()
        assert (child["parent_run"], child["edit_source"], child["engine"]["name"], child["client"]) == (
            run.run_id,
            "manual-edit",
            "manual-edit",
            "studio",
        )
        assert client.get(f"/api/runs/{child['run_id']}").json()["edit"]["file_name"] == "edited.npy"
        retried = client.post(
            f"/api/runs/{run.run_id}/import-labels",
            params={"filename": "edited.npy"},
            content=npy_bytes(edited),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert (retried.status_code, retried.json()["run_id"]) == (201, child["run_id"])  # same response as the first

        bad = client.post(f"/api/runs/{run.run_id}/import-labels", params={"filename": "e.npy"}, content=b"")
        assert (bad.status_code, bad.json()["code"]) == (422, "INVALID_ARGUMENT")
        declared = client.post(
            f"/api/runs/{run.run_id}/import-labels",
            params={"filename": "e.npy"},
            content=b"x",
            headers={"Content-Length": str(settings.max_labels_upload_bytes + 1)},
        )
        assert (declared.status_code, declared.json()["code"]) == (413, "INPUT_TOO_LARGE")
        cross = client.post(
            f"/api/runs/{run.run_id}/import-labels",
            params={"filename": "e.npy"},
            content=npy_bytes(edited),
            headers={"Origin": "http://evil.example"},
        )
        assert cross.status_code == 401

        download = client.get(f"/api/runs/{run.run_id}/artifacts/{OME_ZARR_NAME}")
        assert download.status_code == 200 and download.headers["content-type"] == "application/zip"
        assert 'filename="labels.ome.zarr.zip"' in download.headers["content-disposition"]
        assert "labels.ome.zarr/0/.zarray" in zipfile.ZipFile(io.BytesIO(download.content)).namelist()


def test_open_in_napari_refusals(make_app, bia_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "napari_installed", lambda: (None, "napari is not installed on the server machine."))
    app = make_app()
    run = segment(app)
    status = app.status().napari
    assert not status.available and "not installed" in (status.reason or "")
    missing = error_of(app.open_in_napari, run.run_id)
    assert (missing.code, missing.field) == (ErrorCode.INVALID_ARGUMENT, "napari")
    assert "--extra napari" in (missing.recovery or "")

    monkeypatch.setattr(launcher, "napari_installed", lambda: ("0.10.0", None))
    remote_settings = bia_settings.model_copy(update={"host": "0.0.0.0", "token": SecretStr("t" * 32)})
    remote = make_app(settings=remote_settings)
    assert "non-loopback" in (remote.status().napari.reason or "")
    assert error_of(remote.open_in_napari, run.run_id).code is ErrorCode.UNAUTHORIZED
    with TestClient(create_api(remote, remote_settings, mount_mcp=False)) as client:
        response = client.post(
            f"/api/runs/{run.run_id}/open-in-napari", headers={"Authorization": f"Bearer {'t' * 32}"}
        )
        assert (response.status_code, response.json()["code"]) == (401, "UNAUTHORIZED")
    assert error_of(app.open_in_napari, "run_20990101T000000Z_00000000").code is ErrorCode.RUN_NOT_FOUND


def test_open_in_napari_starts_the_viewer_command(make_app, monkeypatch: pytest.MonkeyPatch) -> None:
    # Build the app and its run before faking Windows: `launcher.sys` is the global
    # `sys` module, and on Linux `shutil.which` breaks once `sys.platform` says win32.
    app = make_app()
    run = segment(app)
    monkeypatch.setattr(launcher, "napari_installed", lambda: ("0.10.0", None))
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    started: list[dict[str, Any]] = []

    class Process:
        pid = 4321

        def wait(self, timeout: float) -> int:
            raise subprocess.TimeoutExpired("bia view", timeout)

        def poll(self) -> None:
            return None

    def popen(command: list[str], **kwargs: Any) -> Process:
        started.append({"command": command, **kwargs})
        return Process()

    monkeypatch.setattr(launcher.subprocess, "Popen", popen)
    monkeypatch.setattr(launcher.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)
    monkeypatch.setattr(launcher.subprocess, "CREATE_NO_WINDOW", 0x8000000, raising=False)
    result = app.open_in_napari(run.run_id)
    assert result.pid == 4321 and result.command[-3:] == ["bioimage_agent", "view", run.run_id]
    env = started[0]["env"]
    assert env["BIA_RUNS_DIR"] == str(app.settings.resolved_runs_dir)
    assert env["BIA_DATA_ROOT"] == str(app.settings.resolved_data_root)
    assert json.loads(env["BIA_ALLOWED_HOSTS"]) == list(app.settings.allowed_hosts)
    for key, value in env.items():  # the child `bia view` must be able to load these settings
        if key.startswith("BIA_"):
            monkeypatch.setenv(key, value)
    child = Settings()
    assert (child.resolved_runs_dir, child.allowed_hosts) == (
        app.settings.resolved_runs_dir,
        app.settings.allowed_hosts,
    )

    class Crashed(Process):
        def wait(self, timeout: float) -> int:
            return 4

    monkeypatch.setattr(launcher.subprocess, "Popen", lambda command, **kwargs: Crashed())
    crashed = error_of(app.open_in_napari, run.run_id)
    assert crashed.code is ErrorCode.INTERNAL and f"bia view {run.run_id}" in (crashed.recovery or "")


# ---------------------------------------------------------------------------- viewer data and napari


def test_view_data_has_writable_labels_and_the_run_contrast(make_app, catalog: InMemoryCatalog, f2_arrays) -> None:
    app = make_app()
    run = segment(app)
    view = app.view_data(run.run_id)
    assert view.plane is not None and view.plane_reason is None
    normalization = run.engine.effective_params["normalization"]
    assert view.contrast == (normalization["low_value"], normalization["high_value"])
    view.labels[0, 0] = 99  # a viewer edits its own copy
    assert int(app.view_data(run.run_id).labels[0, 0]) != 99
    assert list(view.table.columns)[:3] == ["label", "centroid_x_px", "centroid_y_px"]

    catalog.add(InMemorySource(F2_REF, f2_arrays[0] + 1, pixel_size=None, levels=2, name="F2"))
    stale = make_app().view_data(run.run_id)
    assert stale.plane is None and "changed" in (stale.plane_reason or "")


def test_napari_viewer_has_three_named_layers_at_physical_scale(make_app) -> None:
    pytest.importorskip("napari", reason="optional napari extra not installed (CI covers the import path)")
    pytest.importorskip("qtpy")
    from bioimage_agent import napari_viewer

    app = make_app()
    run = segment(app)
    view = app.view_data(run.run_id)
    viewer, report = napari_viewer.build_viewer(view, show=False)
    try:
        assert [layer.name for layer in viewer.layers] == ["image", "labels", "centroids"]
        scale = [F2_PIXEL_SIZE_UM, F2_PIXEL_SIZE_UM]
        for layer in viewer.layers:
            assert list(layer.scale) == pytest.approx(scale)
        assert tuple(viewer.layers["image"].contrast_limits) == pytest.approx(view.contrast)
        assert viewer.layers["image"].metadata["channel"] == "ch0"
        points = viewer.layers["centroids"]
        assert len(points.data) == run.object_count
        assert list(points.features.columns) == list(view.table.columns)
        assert points.data[:, 0] == pytest.approx(view.table["centroid_y_px"].to_numpy())
        assert np.array_equal(viewer.layers["labels"].data, view.labels)
        assert run.run_id in report.title and "ch0" in report.title
    finally:
        viewer.close()


def test_labels_written_by_the_store_round_trip_through_import(tmp_path: Path) -> None:
    labels = np.zeros((5, 5), np.uint32)
    labels[1:3, 1:3] = 70_000
    path = tmp_path / "l.ome.tif"
    write_labels(path, labels, PixelSize(x=0.5, y=0.5))
    array, fmt = read_label_file(path.read_bytes(), path.name)
    assert fmt == "ome-tiff" and array.dtype == np.uint32 and np.array_equal(array, labels)
