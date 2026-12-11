"""Quick analysis dry-run with real TIFF headers and the production CLI."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import tifffile
from typer.testing import CliRunner

from bioimage_agent.cli import cli
from bioimage_agent.domain.types import BatchRequest, ExperimentAnalysis

runner = CliRunner()


def _write_field(path: Path, channels: tuple[str, str], *, z: int = 1) -> None:
    tifffile.imwrite(
        path,
        np.zeros((2, z, 16, 16), dtype=np.uint16),
        ome=True,
        photometric="minisblack",
        metadata={
            "axes": "CZYX",
            "Channel": {"Name": list(channels)},
            "PhysicalSizeX": 0.325,
            "PhysicalSizeY": 0.4,
        },
    )


@pytest.fixture
def local_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    root = tmp_path / "microscopy"
    root.mkdir()
    home = tmp_path / "product-state"
    monkeypatch.setenv("BIA_HOME", str(home))
    monkeypatch.setenv("BIA_DATA_ROOT", str(root))
    monkeypatch.setenv("BIA_OFFLINE", "true")
    return root, home


def test_quick_dry_run_uses_metadata_and_never_opens_store(local_root: tuple[Path, Path]) -> None:
    root, home = local_root
    plate = root / "Plate Δ"
    plate.mkdir()
    wells = ["A01", "A02", "A03", "B01", "B02", "B03"]
    for well in reversed(wells):
        _write_field(plate / f"Well-{well}.ome.tif", ("Ki-67 AF488", "DAPI"), z=3)
    (plate / "notes.txt").write_text("notes", encoding="utf-8")
    (plate / "bad.tif").write_bytes(b"not a tiff")
    inputs = {path.name: path.read_bytes() for path in plate.iterdir()}

    result = runner.invoke(cli, ["quick", str(plate), "--preset", "marker-positive", "--dry-run", "--json"])

    assert result.exit_code == 0, result.output
    plan = json.loads(result.stdout)
    assert (plan["preset"], plan["preset_version"], plan["metric"]) == ("marker-positive", 1, "positive_pct")
    report = plan["detection"]
    assert (report["schema"], report["folder"], report["plate_format"]) == ("bia.detection/1", "Plate Δ", 6)
    assert report["formats"] == {"ome-tiff": 6}
    assert [field["well"] for field in report["fields"]] == wells
    for field in report["fields"]:
        assert (field["size_z"], field["field"], field["well_source"]) == (3, 1, "filename")
        assert (field["pixel_size"]["x"], field["pixel_size"]["y"]) == (0.325, 0.4)
        assert [(c["index"], c["role"], c["confidence"]) for c in field["channels"]] == [
            (0, "marker", "high"),
            (1, "nuclei", "high"),
        ]
    assert [item["path"] for item in report["skipped"]] == ["Plate Δ/bad.tif", "Plate Δ/notes.txt"]
    assert [item["reason"] for item in report["skipped"]] == [
        "SOURCE_INVALID: Invalid or unsupported TIFF image.",
        "Unsupported local image format.",
    ]
    assert report["warnings"] == [
        {"code": "multiple_z", "message": "Multiple Z planes were found. Best focus has not been measured."}
    ]
    batch = BatchRequest.model_validate(plan["batch"])
    analysis = ExperimentAnalysis.model_validate(plan["analysis"])
    assert batch.refs == [f"file:Plate Δ/Well-{well}.ome.tif" for well in wells]
    assert batch.plane.c == analysis.nuclear_channel == 1
    assert batch.plane.z is analysis.z is analysis.positive_threshold is None
    assert batch.params == analysis.params
    assert analysis.marker_channel == 0
    assert not home.exists()
    assert {path.name: path.read_bytes() for path in plate.iterdir()} == inputs


def test_quick_refuses_a_folder_outside_the_data_root(local_root: tuple[Path, Path]) -> None:
    root, home = local_root
    _write_field(root.parent / "private.ome.tif", ("Ki-67", "DAPI"))
    result = runner.invoke(cli, ["quick", "..", "--dry-run", "--json"])

    assert result.exit_code == 3, result.output
    error = json.loads(result.stdout)
    assert (error["code"], error["field"]) == ("SOURCE_FORBIDDEN", "folder")
    assert "private" not in result.stdout
    assert not home.exists()


def test_quick_refuses_a_dye_without_a_marker_target(local_root: tuple[Path, Path]) -> None:
    root, home = local_root
    _write_field(root / "Well-A01.ome.tif", ("Alexa Fluor 488", "DAPI"))
    result = runner.invoke(cli, ["quick", ".", "--dry-run", "--json"])

    assert result.exit_code == 2, result.output
    error = json.loads(result.stdout)
    assert (error["code"], error["field"]) == ("INVALID_ARGUMENT", "preset")
    assert "biological target" in error["recovery"]
    assert not home.exists()
