"""Home empty-state examples and preset time estimates (task_0013, Home tab S13)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
import tifffile
from fastapi.testclient import TestClient
from PIL import Image
from typer.testing import CliRunner

from bioimage_agent import fixtures
from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.cli import cli
from bioimage_agent.domain.types import (
    EngineRecord,
    EnvironmentRecord,
    InputRecord,
    PlaneSelection,
    RunManifest,
    SegmentationParams,
)
from bioimage_agent.groundtruth import f5
from bioimage_agent.quick_presets import ESTIMATE_RUNS, estimate_quick_run
from bioimage_agent.settings import Settings

BASE = "http://127.0.0.1:8765"
runner = CliRunner()
START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _run(
    runs_dir: Path,
    index: int,
    seconds: float,
    *,
    status: str = "succeeded",
    engine: str = "cellpose",
    device: str = "cpu",
    shape: tuple[int, int] = (640, 640),
    model: str = "nuclei",
) -> None:
    """Write the manifest of a committed run created ``index`` minutes after START."""
    created = START + timedelta(minutes=index)
    run_id = f"run_{created:%Y%m%dT%H%M%SZ}_{index:08x}"
    manifest = RunManifest.model_validate(
        {
            "run_id": run_id,
            "status": status,
            "created_at": created,
            "finished_at": created + timedelta(seconds=seconds),
            "input": InputRecord(
                ref="file:plate/A01.ome.tif",
                name="A01.ome.tif",
                format="ome-tiff",
                plane=PlaneSelection(),
                z_resolved=0,
                shape=shape,
                dtype="uint16",
                downsample=1.0,
                array_sha256="0" * 64,
            ),
            "params": SegmentationParams(
                engine="cellpose" if engine == "manual-edit" else engine, model=model, device=device
            ),
            "engine": EngineRecord(name=engine, version="1", model_id=model, device=device),
            "environment": EnvironmentRecord(python="3.12", platform="test", packages={}),
            "error": {"code": "INTERNAL", "message": "failed"} if status == "failed" else None,
        }
    )
    folder = runs_dir / run_id
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(manifest.model_dump_json(by_alias=True), encoding="utf-8")


def _tree(path: Path) -> dict[str, int]:
    return {p.relative_to(path).as_posix(): p.stat().st_size for p in sorted(path.rglob("*")) if p.is_file()}


# --------------------------------------------------------------------------- estimates


def test_an_empty_store_gives_no_estimate(bia_settings: Settings) -> None:
    estimate = estimate_quick_run(bia_settings, 96, 640 * 640, SegmentationParams())

    assert (estimate.fields, estimate.seconds, estimate.per_field_seconds, estimate.runs) == (96, None, None, 0)
    assert estimate.device is None
    assert not bia_settings.resolved_runs_dir.exists()


def test_the_estimate_is_the_median_of_the_newest_comparable_runs(bia_settings: Settings) -> None:
    runs = bia_settings.resolved_runs_dir
    for index in range(25):  # comparable, 1..25 s; the newest 20 are 6..25 s
        _run(runs, index, index + 1.0)
    _run(runs, 30, 900.0, status="failed")
    _run(runs, 31, 900.0, engine="baseline", model="otsu-watershed")
    _run(runs, 32, 900.0, device="cuda")
    _run(runs, 33, 900.0, engine="manual-edit")
    _run(runs, 34, 900.0, shape=(256, 256))  # 0.16 of the field area
    _run(runs, 35, 900.0, model="cyto3")
    broken = runs / "run_20261201T100000Z_ffffffff"
    broken.mkdir()
    (broken / "manifest.json").write_text("{", encoding="utf-8")

    estimate = estimate_quick_run(bia_settings, 96, 600 * 700, SegmentationParams(device="cpu"))

    assert estimate.runs == ESTIMATE_RUNS == 20
    assert estimate.per_field_seconds == 15.5
    assert estimate.seconds == 15.5 * 96
    assert (estimate.engine, estimate.device) == ("cellpose", "cpu")
    # Fields more than twice the area of every run: no comparable basis, no number.
    large = estimate_quick_run(bia_settings, 6, 1200 * 1200, SegmentationParams(device="cpu"))
    assert (large.seconds, large.runs) == (None, 0)
    small = estimate_quick_run(bia_settings, 6, 256 * 256, SegmentationParams(device="cpu"))
    assert (small.seconds, small.runs) == (900.0 * 6, 1)
    # A GPU configuration does not borrow CPU timings.
    gpu = estimate_quick_run(bia_settings, 96, 640 * 640, SegmentationParams(device="cuda"))
    assert (gpu.seconds, gpu.runs, gpu.device) == (900.0 * 96, 1, "cuda")


@pytest.fixture
def local_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)
    root = tmp_path / "microscopy"
    (root / "plate").mkdir(parents=True)
    home = tmp_path / "product-state"
    monkeypatch.setenv("BIA_HOME", str(home))
    monkeypatch.setenv("BIA_DATA_ROOT", str(root))
    monkeypatch.setenv("BIA_OFFLINE", "true")
    for well in ("A01", "A02", "A03"):
        tifffile.imwrite(
            root / "plate" / f"{well}.ome.tif",
            np.zeros((2, 32, 32), dtype=np.uint16),
            ome=True,
            photometric="minisblack",
            metadata={"axes": "CYX", "Channel": {"Name": ["DAPI", "Ki-67"]}},
        )
    return root, home


def test_quick_dry_run_prints_the_estimate_and_writes_nothing(local_root: tuple[Path, Path]) -> None:
    _root, home = local_root
    result = runner.invoke(cli, ["quick", "plate", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Estimated time: no estimate yet (no comparable finished runs in this store)." in result.stdout
    assert not home.exists()

    for index, seconds in enumerate((30.0, 40.0, 50.0)):
        _run(home / "runs", index, seconds, shape=(32, 32))
    before = _tree(home)
    text = runner.invoke(cli, ["quick", "plate", "--dry-run"])
    plan = runner.invoke(cli, ["quick", "plate", "--dry-run", "--json"])

    assert text.exit_code == plan.exit_code == 0, text.output + plan.output
    assert "Estimated time: about 2 min (median 40 s per field from your last 3 runs on CPU)." in text.stdout
    estimate = json.loads(plan.stdout)["estimate"]
    assert estimate == {
        "fields": 3,
        "seconds": 120.0,
        "per_field_seconds": 40.0,
        "runs": 3,
        "engine": "cellpose",
        "device": "cpu",
    }
    assert _tree(home) == before


# --------------------------------------------------------------------------- examples


@pytest.fixture
def api(make_app: Callable[..., App]) -> Iterator[tuple[TestClient, App]]:
    app = make_app(source_resolver=None, image_finder=None)
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url=BASE) as client:
        yield client, app


def test_the_estimate_endpoint_uses_the_dry_run_function(api: tuple[TestClient, App]) -> None:
    client, app = api
    for index in range(3):
        _run(app.settings.resolved_runs_dir, 100 + index, 10.0 * (index + 1))

    response = client.get("/api/quick/estimate", params={"fields": 96, "area_px": 640 * 640})

    assert response.status_code == 200, response.text
    expected = estimate_quick_run(app.settings, 96, 640 * 640, SegmentationParams(device=app.settings.device))
    assert response.json() == expected.model_dump(mode="json") and expected.seconds == 20.0 * 96
    assert client.get("/api/quick/estimate", params={"fields": 0, "area_px": 1}).status_code == 422


def test_the_synthetic_example_is_written_into_the_data_root_and_detected(api: tuple[TestClient, App]) -> None:
    client, app = api
    root = app.settings.resolved_data_root
    examples = client.get("/api/quick/examples").json()
    assert [(e["id"], e["network"], e["ready"]) for e in examples] == [
        ("synthetic-plate", False, False),
        ("bbbc013", True, False),
    ]
    home_before = _tree(app.settings.home)

    prepared = client.post("/api/quick/examples/synthetic-plate/prepare")

    assert prepared.status_code == 202, prepared.text
    example = prepared.json()
    assert (example["ready"], example["folder"], example["layout_csv"]) == (True, "demo/plate", "demo/plate_layout.csv")
    assert example["preparation"]["state"] == "succeeded"
    written = {k: v for k, v in _tree(app.settings.home).items() if k not in home_before}
    data = root.relative_to(app.settings.home).as_posix()
    assert written and all(name.startswith(f"{data}/demo/") or name.startswith("runs/") for name in written)
    assert sorted(path.name for path in (root / "demo" / "plate").iterdir()) == [
        f"synthetic_{well}.ome.tif" for well in fixtures.SYNTHETIC_PLATE_WELLS
    ]
    detected = client.post("/api/quick/detect", json={"folder": example["folder"]}).json()
    assert (detected["plate_format"], detected["warnings"]) == (6, [])
    assert [field["well"] for field in detected["fields"]] == list(fixtures.SYNTHETIC_PLATE_WELLS)
    assert {(field["size_y"], field["size_x"]) for field in detected["fields"]} == {(256, 256)}
    assert [(c["name"], c["role"], c["confidence"]) for c in detected["fields"][0]["channels"]] == [
        ("nuclei", "nuclei", "high"),
        ("marker", "marker", "high"),
    ]
    stamp = (root / "demo" / "plate" / "synthetic_A01.ome.tif").stat().st_mtime_ns
    assert client.post("/api/quick/examples/synthetic-plate/prepare").json()["ready"] is True
    assert (root / "demo" / "plate" / "synthetic_A01.ome.tif").stat().st_mtime_ns == stamp


def test_synthetic_plate_marker_follows_the_column_share() -> None:
    for well, (_, share) in zip(("A01", "A02", "B03"), (("", 0.0), ("", 0.3), ("", 0.7)), strict=True):
        field = fixtures.synthetic_plate_field(well)
        _, labels = fixtures.synthetic_nuclei(100 + fixtures.SYNTHETIC_PLATE_WELLS.index(well))
        means = np.array([field[1][labels == label].mean() for label in range(1, int(labels.max()) + 1)])
        assert np.count_nonzero(means > 600) == round(share * means.size)
        assert np.array_equal(field, fixtures.synthetic_plate_field(well))
    assert fixtures.synthetic_plate_layout().splitlines()[1:3] == ["A01,Control,,,,1", "A02,Low,,,,1"]


def test_the_bbbc013_example_shows_size_and_licence_and_refuses_offline(api: tuple[TestClient, App]) -> None:
    client, app = api
    example = client.get("/api/quick/examples").json()[1]

    assert (example["id"], example["folder"], example["unavailable"]) == ("bbbc013", "f5/plate", "offline")
    assert example["download_bytes"] == f5.plate_download_bytes() == 32404692 + 513
    assert example["licence"] == "CC BY 3.0"
    assert example["source"] == "https://bbbc.broadinstitute.org/BBBC013"
    refused = client.post("/api/quick/examples/bbbc013/prepare")
    assert refused.status_code == 502 and refused.json()["code"] == "SOURCE_UNREACHABLE"
    assert not (app.settings.resolved_data_root / "f5").exists()
    unknown = client.post("/api/quick/examples/idr/prepare")
    assert unknown.status_code == 422 and unknown.json()["field"] == "example_id"


# --------------------------------------------------------------------------- F5 download as a background task


def _bmp(value: int) -> bytes:
    out = io.BytesIO()
    Image.fromarray(np.full((8, 8), value, dtype=np.uint8)).save(out, format="BMP")
    return out.getvalue()


@pytest.fixture
def fake_f5(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Pins for a one-well plate served by an in-process transport; the archive waits for ``release``."""
    members = {"Channel1-01-A-01.BMP": _bmp(10), "Channel2-01-A-01.BMP": _bmp(200)}
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, data in members.items():
            bundle.writestr(f"BBBC013_v1_images_bmp/{name}", data)
        bundle.writestr("padding.bin", b"\0" * (3 << 20))  # several 1 MiB download blocks
    archive_bytes = archive.getvalue()
    platemap = ("dose\n" + "0\n" * 96).encode()
    pins = {
        "directory": "f5",
        "plate": {
            "name": "BBBC013 test plate",
            "licence": "CC BY 3.0 (test)",
            "citation": "test",
            "page": "https://bbbc.test/BBBC013",
            "archive": "https://bbbc.test/plate.zip",
            "archive_bytes": len(archive_bytes),
            "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
            "platemap": "https://bbbc.test/platemap.txt",
            "platemap_bytes": len(platemap),
            "platemap_sha256": hashlib.sha256(platemap).hexdigest(),
            "channels": ["FKHR-EGFP", "DNA (DRAQ)"],
            "members": [
                {
                    "member": f"BBBC013_v1_images_bmp/{name}",
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
                for name, data in members.items()
            ],
        },
        "samples": [
            {
                "format": "czi",
                "file": "czi/x.czi",
                "bytes": 1,
                "sha256": "0" * 64,
                "licence": "",
                "credit": "",
                "source": "",
                "url": "https://bbbc.test/x.czi",
            }
        ],
    }
    release = threading.Event()
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/plate.zip":
            release.wait(10)
            return httpx.Response(200, content=archive_bytes)
        return httpx.Response(200, content=platemap)

    real_client = httpx.Client

    def client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs.pop("verify", None)
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(f5, "_pins", lambda: pins)
    monkeypatch.setattr(httpx, "Client", client)
    return {"release": release, "requested": requested, "pins": pins}


def _wait(client: TestClient, predicate: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        example = client.get("/api/quick/examples").json()[1]
        if predicate(example):
            return example
        time.sleep(0.05)
    raise AssertionError("the example did not reach the expected state")


@pytest.fixture
def online_api(make_app: Callable[..., App], bia_settings: Settings) -> Iterator[tuple[TestClient, App]]:
    app = make_app(settings=bia_settings.model_copy(update={"offline": False}), source_resolver=None, image_finder=None)
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url=BASE) as client:
        yield client, app


def test_the_bbbc013_download_runs_in_the_background_with_progress(
    online_api: tuple[TestClient, App], fake_f5: dict[str, Any]
) -> None:
    client, app = online_api
    started = client.post("/api/quick/examples/bbbc013/prepare")

    assert started.status_code == 202
    running = started.json()["preparation"]
    assert (running["state"], running["stage"], running["bytes_total"]) == (
        "running",
        "download",
        fake_f5["pins"]["plate"]["archive_bytes"] + fake_f5["pins"]["plate"]["platemap_bytes"],
    )
    assert (
        client.post("/api/quick/examples/bbbc013/prepare").json()["preparation"]["started_at"] == running["started_at"]
    )
    fake_f5["release"].set()
    done = _wait(client, lambda e: e["preparation"]["state"] != "running")

    assert done["preparation"]["state"] == "succeeded", done
    assert done["ready"] is True
    assert done["preparation"]["bytes_done"] == done["preparation"]["bytes_total"]
    assert done["preparation"]["progress"] == 1.0
    root = app.settings.resolved_data_root / "f5"
    assert sorted(_tree(root)) == ["SOURCES.txt", "layout.csv", "plate/BBBC013-01-A-01.ome.tif"]
    assert not any("x.czi" in url for url in fake_f5["requested"])  # the vendor samples are not part of the example
    with tifffile.TiffFile(root / "plate" / "BBBC013-01-A-01.ome.tif") as tif:
        assert tif.asarray().shape == (2, 8, 8)


def test_cancelling_the_bbbc013_download_writes_no_plate_image(
    online_api: tuple[TestClient, App], fake_f5: dict[str, Any]
) -> None:
    client, app = online_api
    client.post("/api/quick/examples/bbbc013/prepare")
    cancelled = client.post("/api/quick/examples/bbbc013/cancel").json()
    assert cancelled["preparation"]["cancel_requested"] is True
    fake_f5["release"].set()
    done = _wait(client, lambda e: e["preparation"]["state"] != "running")

    assert done["preparation"]["state"] == "cancelled"
    assert done["preparation"]["error"]["code"] == "CANCELLED"
    assert done["ready"] is False
    assert not (app.settings.resolved_data_root / "f5" / "plate").exists()
    restarted = client.post("/api/quick/examples/bbbc013/prepare").json()
    assert restarted["preparation"]["state"] == "running"
    _wait(client, lambda e: e["preparation"]["state"] == "succeeded")


def test_demo_data_plate_writes_the_offline_example_for_bia_quick(local_root: tuple[Path, Path]) -> None:
    root, _home = local_root
    result = runner.invoke(cli, ["demo-data", "--plate", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == ["file:demo/f2_synthetic.ome.tif", "demo/plate", "demo/plate_layout.csv"]
    plan = runner.invoke(cli, ["quick", "demo/plate", "--preset", "marker-positive", "--dry-run", "--json"])
    assert plan.exit_code == 0, plan.output
    detection = json.loads(plan.stdout)["detection"]
    assert (detection["plate_format"], len(detection["fields"])) == (6, 6)
    assert (root / "demo" / "plate_layout.csv").read_text(encoding="utf-8").startswith("well,condition,")
