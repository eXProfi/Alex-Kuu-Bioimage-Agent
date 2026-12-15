"""Resolving a folder dropped from the operating system to the data root (task_0013, control C15)."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from fastapi.testclient import TestClient

from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.domain.types import LOCATE_MAX_FILES
from bioimage_agent.sources import locate

BASE = "http://127.0.0.1:8765"


def _field(path: Path, value: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(
        path,
        np.full((2, 16, 16), value, dtype=np.uint16),
        ome=True,
        photometric="minisblack",
        metadata={"axes": "CYX", "Channel": {"Name": ["FKHR-EGFP", "DAPI"]}},
    )


def _listing(folder: Path) -> list[dict[str, Any]]:
    return [
        {"path": path.relative_to(folder).as_posix(), "size": path.stat().st_size}
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    ]


@pytest.fixture
def api(make_app: Callable[..., App]) -> Any:
    app = make_app(source_resolver=None, image_finder=None)
    root = app.settings.resolved_data_root
    _field(root / "lab" / "2026" / "plate" / "A01.ome.tif")
    _field(root / "lab" / "2026" / "plate" / "A02.ome.tif")
    (root / "lab" / "2026" / "plate" / "notes" / "protocol.txt").parent.mkdir(parents=True)
    (root / "lab" / "2026" / "plate" / "notes" / "protocol.txt").write_text("fixed 4% PFA\n", encoding="utf-8")
    # Same name, different listing: one file is missing.
    _field(root / "archive" / "plate" / "A01.ome.tif")
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url=BASE) as client:
        yield client, root


def test_a_unique_folder_is_found_and_scanned_by_the_confined_scanner(api: Any) -> None:
    client, root = api
    body = {"name": "plate", "files": _listing(root / "lab" / "2026" / "plate")}

    located = client.post("/api/quick/locate", json=body)

    assert located.status_code == 200, located.text
    result = located.json()
    assert (result["status"], result["folder"]) == ("found", "lab/2026/plate")
    assert sorted(result["candidates"]) == ["archive/plate", "lab/2026/plate"]
    detected = client.post("/api/quick/detect", json={"folder": result["folder"]})
    assert detected.status_code == 200
    assert [field["name"] for field in detected.json()["fields"]] == ["A01.ome.tif", "A02.ome.tif"]


def test_a_changed_size_or_extra_file_is_not_a_match(api: Any) -> None:
    client, root = api
    files = _listing(root / "lab" / "2026" / "plate")
    files[0]["size"] += 1

    result = client.post("/api/quick/locate", json={"name": "plate", "files": files}).json()

    assert (result["status"], result["folder"]) == ("not_found", None)
    assert sorted(result["candidates"]) == ["archive/plate", "lab/2026/plate"]
    unknown = client.post("/api/quick/locate", json={"name": "elsewhere", "files": files[:1]}).json()
    assert (unknown["status"], unknown["candidates"]) == ("not_found", [])


def test_two_identical_folders_are_ambiguous(api: Any) -> None:
    client, root = api
    copy = root / "backup" / "plate"
    for item in _listing(root / "lab" / "2026" / "plate"):
        target = copy / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / "lab" / "2026" / "plate" / item["path"]).read_bytes())

    result = client.post(
        "/api/quick/locate", json={"name": "plate", "files": _listing(root / "lab" / "2026" / "plate")}
    ).json()

    assert result["status"] == "ambiguous"
    assert result["folder"] is None
    assert sorted(result["candidates"]) == ["backup/plate", "lab/2026/plate"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "plate", "files": [{"path": "../secret.tif", "size": 1}]},
        {"name": "plate", "files": [{"path": "C:/secret.tif", "size": 1}]},
        {"name": "plate", "files": [{"path": "a\\b.tif", "size": 1}]},
        {"name": "plate", "files": [{"path": "a//b.tif", "size": 1}]},
        {"name": "plate", "files": [{"path": "a.tif", "size": 1}, {"path": "a.tif", "size": 1}]},
        {"name": "../plate", "files": [{"path": "a.tif", "size": 1}]},
        {"name": "plate", "files": [{"path": "a.tif", "size": -1}]},
        {"name": "plate", "files": []},
        {"name": "plate", "files": [{"path": f"f{i}.tif", "size": 1} for i in range(LOCATE_MAX_FILES + 1)]},
    ],
)
def test_invalid_listings_are_refused(api: Any, body: dict[str, Any]) -> None:
    client, _root = api

    response = client.post("/api/quick/locate", json=body)

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "INVALID_ARGUMENT"


def test_the_request_size_is_bounded_before_parsing(api: Any) -> None:
    client, _root = api
    filler = [{"path": "x" * 500 + f"/{i}.tif", "size": 1} for i in range(4500)]
    content = json.dumps({"name": "plate", "files": filler})
    assert len(content) > 2 * 1024 * 1024

    response = client.post("/api/quick/locate", content=content, headers={"content-type": "application/json"})

    assert response.status_code == 422
    assert response.json()["field"] == "files"
    assert "MiB" in response.json()["message"]


def test_the_search_is_bounded(api: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    client, root = api
    monkeypatch.setattr(locate, "MAX_DIRECTORIES", 2)

    result = client.post(
        "/api/quick/locate", json={"name": "plate", "files": _listing(root / "lab" / "2026" / "plate")}
    ).json()

    assert result["status"] == "search_limit"
    assert result["folder"] is None
    assert result["searched"] == 2


def test_a_link_out_of_the_data_root_is_neither_followed_nor_listed(api: Any, tmp_path: Path) -> None:
    client, root = api
    outside = tmp_path / "outside" / "plate"
    _field(outside / "A01.ome.tif")
    (outside / "private.txt").write_text("outside the data root\n", encoding="utf-8")
    try:
        os.symlink(outside, root / "linked-plate", target_is_directory=True)
        (root / "holder").mkdir()
        os.symlink(outside, root / "holder" / "plate", target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot create directory symbolic links")

    result = client.post("/api/quick/locate", json={"name": "plate", "files": _listing(outside)}).json()

    assert (result["status"], result["folder"]) == ("not_found", None)
    assert "holder/plate" not in result["candidates"]
