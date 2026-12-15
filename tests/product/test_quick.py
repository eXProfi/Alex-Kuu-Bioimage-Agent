"""Quick analysis dry-run with real TIFF headers and the production CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from conftest import InMemoryCatalog, InMemorySource
from typer.testing import CliRunner

from bioimage_agent.cli import cli
from bioimage_agent.domain.types import BatchRequest, ExperimentAnalysis, PixelSize, PlaneSelection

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


# --------------------------------------------------------------------------- best focus and dropped folders


def _defocus_stack(focus: int, depth: int = 9) -> np.ndarray:
    """Widefield-like stack: blur grows away from ``focus``; shot noise, read noise and a camera offset."""
    from scipy import ndimage

    from bioimage_agent.fixtures import synthetic_nuclei

    image, _ = synthetic_nuclei(seed=7)
    rng = np.random.default_rng(3)
    planes = []
    for z in range(depth):
        blurred = ndimage.gaussian_filter(image.astype(np.float64), 0.6 + 1.5 * abs(z - focus))
        planes.append(rng.poisson(blurred) + 100.0 + rng.normal(0.0, 3.0, blurred.shape))
    return np.stack(planes)


def test_focus_score_peaks_at_the_sharp_plane_and_ignores_gain_and_offset() -> None:
    from bioimage_agent.experiments import focus_score

    stack = _defocus_stack(focus=6)
    scores = [focus_score(plane) for plane in stack]

    assert int(np.argmax(scores)) == 6
    # Blurred planes must score lower, not be stretched into noisy high scores (the defocused end included).
    assert scores[0] < scores[3] < scores[6] > scores[8]
    assert focus_score(3.0 * stack[2] + 250.0) == pytest.approx(scores[2], rel=1e-9)
    assert focus_score(np.full((32, 32), 7.0)) == 0.0


def test_best_focus_plane_picks_the_sharpest_z_through_the_app(make_app: Any, catalog: InMemoryCatalog) -> None:
    stack = np.clip(_defocus_stack(focus=2, depth=7), 0, 65535).astype(np.uint16)
    source = catalog.add(InMemorySource("file:stack.ome.tif", stack[None, None], pixel_size=PixelSize(x=0.5, y=0.5)))
    app = make_app()

    chosen = app._best_focus_plane(source.ref, PlaneSelection(c=0))

    assert chosen.z == 2


def test_f6_focus_fixture_is_pinned_and_refuses_offline_fetch(bia_settings: Any) -> None:
    from bioimage_agent.domain.errors import BiaError
    from bioimage_agent.groundtruth import f6

    pins = f6._pins()
    assert len(pins["archives"]) == 34
    assert all(url.startswith("https://data.broadinstitute.org/bbbc/BBBC006/") for url in pins["archives"])
    assert [field["name"] for field in pins["fields"]] == [
        f"BBBC006-{w}-s1" for w in ("B03", "E08", "H13", "K18", "N23")
    ]
    assert all(
        len(field["planes"]) == 34 and all(len(p["sha256"]) == 64 for p in field["planes"]) for field in pins["fields"]
    )
    info = f6.f6_info(bia_settings)
    assert (info.id, info.present, info.ready) == ("f6", 0, False)
    assert info.refs[0] == "file:f6/stacks/BBBC006-B03-s1.ome.tif"
    with pytest.raises(BiaError) as raised:
        f6.fetch_f6(bia_settings)
    assert raised.value.code.value == "SOURCE_UNREACHABLE"
