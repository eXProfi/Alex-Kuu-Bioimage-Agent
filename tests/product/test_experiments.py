"""Plate experiments and statistics (task_0014): ``projects``, ``stats``, the App flow, REST, MCP and CLI.

The end-to-end test builds a real 24-well dose-response plate in memory (two
channels per well: nuclei and a marker whose nuclear/cytoplasm ratio follows
a known four-parameter logistic), segments it with the baseline engine as one
batch, computes ``bia.stats/1`` and checks the figures, exports, Methods text,
REST, MCP (same document, within 16 KiB) and the independent parity script.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
import numpy as np
import pandas as pd
import pytest
from conftest import InMemoryCatalog, InMemorySource
from fastapi.testclient import TestClient
from mcp import Client
from mcp.shared.memory import create_client_server_memory_streams
from PIL import Image
from pydantic import ValidationError
from scipy import ndimage, optimize
from scipy import stats as sps
from typer.testing import CliRunner

from bioimage_agent import cli as cli_module
from bioimage_agent import experiments, stats
from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    AnalyzeExperimentRequest,
    CreateExperimentRequest,
    ExperimentEdit,
    PixelSize,
    SegmentationParams,
    WellImage,
)
from bioimage_agent.fixtures import synthetic_nuclei
from bioimage_agent.mcp_server import build_mcp_server
from bioimage_agent.mcp_server.wire import ENVELOPE_RESERVE, RESULT_BUDGET, size
from bioimage_agent.projects import (
    ExperimentStore,
    export_layout_csv,
    parse_layout_csv,
    well_from_name,
)
from bioimage_agent.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8765"
TERMINAL = ("succeeded", "partial", "failed", "cancelled")

# Synthetic plate: column 1 vehicle, columns 2-6 one compound at five doses, rows A-D replicates.
DOSES_NM = [1.0, 3.0, 10.0, 30.0, 100.0]
TRUE_IC50_NM = 10.0
TOP, BOTTOM, HILL = 1.0, 0.25, 1.2

LAYOUT_CSV = "well,condition,compound,concentration,unit,replicate\n" + "".join(
    f"{row}{col:02d},{'DMSO' if col == 1 else f'Drug X {DOSES_NM[col - 2]:g} nM'},"
    f"{'' if col == 1 else 'Drug X'},{0 if col == 1 else f'{DOSES_NM[col - 2]:g}'},{'' if col == 1 else 'nM'},"
    f"{'ABCD'.index(row) + 1}\n"
    for row in "ABCD"
    for col in range(1, 7)
)


def _response(dose: float) -> float:
    if dose <= 0:
        return TOP
    return BOTTOM + (TOP - BOTTOM) / (1 + (dose / TRUE_IC50_NM) ** HILL)


# --------------------------------------------------------------------------- projects


@pytest.fixture
def store(tmp_path: Path) -> ExperimentStore:
    return ExperimentStore(tmp_path / "runs")


def _edit(store: ExperimentStore, experiment_id: str, revision: int, *ops: dict[str, Any]) -> Any:
    return store.edit(experiment_id, ExperimentEdit.model_validate({"expected_revision": revision, "ops": ops}), "test")


def test_layout_csv_round_trip_and_painting_equal_import(store: ExperimentStore) -> None:
    conditions, wells = parse_layout_csv(LAYOUT_CSV, 24)
    assert [c.name for c in conditions][:2] == ["DMSO", "Drug X 1 nM"] and len(wells) == 24
    assert conditions[1].compound == "Drug X" and conditions[1].concentration == 1 and conditions[1].unit == "nM"

    imported = store.create(CreateExperimentRequest(name="imported", plate_format=24), "test")
    imported = _edit(store, imported.experiment_id, 1, {"op": "import_layout", "csv": LAYOUT_CSV})
    assert imported.revision == 2 and imported.reference_condition == "dmso"
    assert export_layout_csv(imported).splitlines()[1:] == sorted(
        LAYOUT_CSV.splitlines()[1:], key=lambda line: ([c.name for c in conditions].index(line.split(",")[1]), line)
    )

    painted = store.create(CreateExperimentRequest(name="painted", plate_format=24), "test")
    revision = painted.revision
    for condition in conditions:
        spec = {"op": "upsert_condition", "name": condition.name, "compound": condition.compound}
        spec |= {"concentration": condition.concentration, "unit": condition.unit}
        painted = _edit(store, painted.experiment_id, revision, spec)
        revision = painted.revision
        for replicate in range(1, 5):
            cells = [w.well for w in wells if w.condition == condition.id and w.replicate == replicate]
            op = {"op": "assign", "wells": cells, "condition": condition.id, "replicate": replicate}
            painted = _edit(store, painted.experiment_id, revision, op)
            revision = painted.revision
    painted = _edit(store, painted.experiment_id, revision, {"op": "set_reference", "condition": "dmso"})

    def content(doc: Any) -> Any:
        return (doc.conditions, doc.wells, doc.reference_condition)

    assert content(painted) == content(imported)
    assert export_layout_csv(painted) == export_layout_csv(imported)


def test_stale_revision_conflicts_and_undo_restores(store: ExperimentStore) -> None:
    doc = store.create(CreateExperimentRequest(name="conflict", plate_format=24), "test")
    doc = _edit(store, doc.experiment_id, 1, {"op": "import_layout", "csv": LAYOUT_CSV})
    first = _edit(store, doc.experiment_id, 2, {"op": "assign", "wells": ["A01"], "condition": None})
    assert first.revision == 3 and "A01" not in {w.well for w in first.wells}
    with pytest.raises(BiaError) as stale:
        _edit(store, doc.experiment_id, 2, {"op": "assign", "wells": ["B01"], "condition": None})
    assert stale.value.code is ErrorCode.REVISION_CONFLICT and stale.value.field == "expected_revision"
    assert "3" in (stale.value.recovery or "")
    assert store.get(doc.experiment_id).revision == 3  # nothing written
    undone = _edit(store, doc.experiment_id, 3, {"op": "restore", "revision": 2})
    assert undone.revision == 4 and undone.wells == doc.wells
    assert store.revision(doc.experiment_id, 3).revision == 3  # history is kept


def test_exclusion_requires_a_reason(store: ExperimentStore) -> None:
    doc = store.create(CreateExperimentRequest(name="exclusions", plate_format=24), "test")
    doc = _edit(store, doc.experiment_id, 1, {"op": "import_layout", "csv": LAYOUT_CSV})
    with pytest.raises(ValidationError):
        ExperimentEdit.model_validate({"expected_revision": 2, "ops": [{"op": "exclude", "wells": ["A01"]}]})
    with pytest.raises(ValidationError):
        ExperimentEdit.model_validate(
            {"expected_revision": 2, "ops": [{"op": "exclude", "wells": ["A01"], "reason": "  "}]}
        )
    with pytest.raises(ValidationError):  # whitespace does not count towards the 3 characters
        ExperimentEdit.model_validate(
            {"expected_revision": 2, "ops": [{"op": "exclude", "wells": ["A01"], "reason": "  x   "}]}
        )
    doc = _edit(store, doc.experiment_id, 2, {"op": "exclude", "wells": ["A01"], "reason": " Out of focus "})
    assert [(e.well, e.reason) for e in doc.exclusions] == [("A01", "Out of focus")]


def test_layout_csv_errors_name_the_line() -> None:
    with pytest.raises(BiaError) as bad:
        parse_layout_csv("well,condition\nZ99,DMSO\n", 96)
    assert bad.value.code is ErrorCode.INVALID_ARGUMENT and bad.value.field == "csv" and "2" in bad.value.message
    conditions, wells = parse_layout_csv("﻿well;condition;concentration;unit\nB3;Drug;2,5;µM\n", 96)
    assert wells[0].well == "B03" and conditions[0].concentration == 2.5 and conditions[0].unit == "µM"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("r02c03f04p01-ch1sk1fk1fl1.tiff", ("B03", 4)),
        ("B - 03(fld 2 wv DAPI - DAPI).tif", ("B03", 2)),
        ("Well B03_s2.tif", ("B03", 1)),
        ("plate_C05.ome.tif", ("C05", 1)),
        ("no well here.tif", None),
    ],
)
def test_well_from_file_name(name: str, expected: tuple[str, int] | None) -> None:
    assert well_from_name(name, 96) == expected


# --------------------------------------------------------------------------- stats against references


def _groups(seed: int = 5) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    return {
        "ref": rng.normal(1.0, 0.05, 6),
        "a": rng.normal(1.02, 0.05, 5),
        "b": rng.normal(0.8, 0.12, 4),
        "c": np.array([0.5, 0.5, 0.52, 0.6]),  # ties
    }


def test_kruskal_dunn_holm_equals_scikit_posthocs() -> None:
    sp = pytest.importorskip("scikit_posthocs")
    multitest = pytest.importorskip("statsmodels.stats.multitest")
    groups = _groups()
    omnibus, comparisons, _ = stats.compare_to_reference(groups, "ref", "kruskal_dunn")
    assert omnibus is not None
    h, p = sps.kruskal(*groups.values())
    assert omnibus[1] == pytest.approx(h, rel=1e-12) and omnibus[4] == pytest.approx(p, rel=1e-12)
    frame = pd.DataFrame(
        {"v": np.concatenate(list(groups.values())), "g": np.repeat(list(groups), [g.size for g in groups.values()])}
    )
    dunn = sp.posthoc_dunn(frame, val_col="v", group_col="g", p_adjust=None)
    raw = [float(dunn.loc[c.name, "ref"]) for c in comparisons]
    holm = multitest.multipletests(raw, method="holm")[1]
    for comparison, expected_raw, expected_adj in zip(comparisons, raw, holm, strict=True):
        assert comparison.p_value == pytest.approx(expected_raw, rel=1e-9)
        assert comparison.p_adjusted == pytest.approx(expected_adj, rel=1e-9)


def test_welch_games_howell_equals_statsmodels_and_scikit_posthocs() -> None:
    sp = pytest.importorskip("scikit_posthocs")
    oneway = pytest.importorskip("statsmodels.stats.oneway")
    groups = _groups(9)
    omnibus, comparisons, _ = stats.compare_to_reference(groups, "ref", "welch_games_howell")
    assert omnibus is not None and omnibus[0] == "welch_anova"
    frame = pd.DataFrame(
        {"v": np.concatenate(list(groups.values())), "g": np.repeat(list(groups), [g.size for g in groups.values()])}
    )
    welch = oneway.anova_oneway(frame["v"], frame["g"], use_var="unequal", welch_correction=True)
    assert omnibus[1] == pytest.approx(welch.statistic, rel=1e-9)
    assert omnibus[3] == pytest.approx(welch.df[1], rel=1e-9) and omnibus[4] == pytest.approx(welch.pvalue, rel=1e-9)
    gh = sp.posthoc_games_howell(frame, val_col="v", group_col="g")
    for comparison in comparisons:
        assert comparison.p_value == pytest.approx(float(gh.loc[comparison.name, "ref"]), rel=1e-6, abs=1e-12)


def test_cliffs_delta_and_holm() -> None:
    x, y = np.array([3.0, 4.0, 5.0, 5.0]), np.array([1.0, 2.0, 5.0])
    u = sps.mannwhitneyu(x, y).statistic
    assert stats.cliffs_delta(x, y) == pytest.approx(2 * u / (x.size * y.size) - 1)
    assert stats.effect_magnitude(0.1) == "negligible" and stats.effect_magnitude(-0.5) == "large"
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_four_parameter_fit_matches_least_squares_within_one_percent() -> None:
    rng = np.random.default_rng(11)
    doses = np.repeat([0.3, 1, 3, 10, 30, 100, 300], 4).astype(float)
    y = np.array([_response(d) for d in doses]) * (1 + rng.normal(0, 0.03, doses.size))
    fit = stats.fit_four_parameter([stats.Dose(float(d), float(v)) for d, v in zip(doses, y, strict=True)])
    assert fit.ic50 is not None and fit.ci_low is not None and fit.ci_high is not None
    assert fit.ci_low < TRUE_IC50_NM < fit.ci_high

    log_x = np.log10(doses)

    def residual(p: np.ndarray) -> np.ndarray:
        return p[0] + (p[1] - p[0]) / (1 + 10 ** (p[3] * (log_x - p[2]))) - y

    ref = optimize.least_squares(residual, [y.min(), y.max(), 0.0, 1.0], method="trf", xtol=1e-14, ftol=1e-14)
    s2 = float(np.sum(ref.fun**2)) / (y.size - 4)
    se = math.sqrt(np.linalg.pinv(ref.jac.T @ ref.jac)[2, 2] * s2)
    t = sps.t.ppf(0.975, y.size - 4)
    assert fit.ic50 == pytest.approx(10 ** ref.x[2], rel=0.01)
    assert fit.ci_low == pytest.approx(10 ** (ref.x[2] - t * se), rel=0.01)
    assert fit.ci_high == pytest.approx(10 ** (ref.x[2] + t * se), rel=0.01)
    refused = stats.fit_four_parameter([stats.Dose(1, 1), stats.Dose(2, 2), stats.Dose(3, 3)])
    assert refused.ic50 is None and refused.message


def test_qc_outlier_rules() -> None:
    _, _, flagged = stats.robust_low_outliers({f"W{i}": 100.0 + i for i in range(10)} | {"X": 1.0})
    assert flagged == ["X"]
    *_, far = stats.tukey_far_outliers({f"W{i}": 300.0 + i for i in range(10)} | {"Y": 3000.0})
    assert far == ["Y"]


# --------------------------------------------------------------------------- end to end


def _add_plate(catalog: InMemoryCatalog) -> None:
    rng = np.random.default_rng(21)
    for r, row in enumerate("ABCD"):
        for col in range(1, 7):
            dose = 0.0 if col == 1 else DOSES_NM[col - 2]
            nuclei, labels = synthetic_nuclei(seed=100 + r * 10 + col, size=128)
            mask = labels > 0
            cytoplasm = ndimage.binary_dilation(mask, iterations=8) & ~mask
            ratio = _response(dose) * (1 + rng.normal(0, 0.02))
            marker = np.full(mask.shape, 40.0)
            marker[cytoplasm] = 1000.0
            marker[mask] = 1000.0 * ratio
            data = np.stack([nuclei.astype(np.uint16), marker.astype(np.uint16)])[None, :, None]
            name = f"plate_{row}{col:02d}_f1.ome.tif"
            catalog.add(InMemorySource(f"file:plate/{name}", data, pixel_size=PixelSize(x=0.5, y=0.5), name=name))


def _wait(app: App, batch_id: str) -> None:
    info = app.batch(batch_id, "status")
    for _ in range(60):
        if info.state in TERMINAL:
            assert info.state == "succeeded", info
            return
        info = app.batch(batch_id, "wait", 5)
    raise AssertionError("batch did not finish")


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


async def _mcp_stats(app: App, experiment_id: str, key: str) -> tuple[dict[str, Any], int, Any, Any]:
    async with _mcp_client(app) as client:
        result = await client.call_tool("experiment_stats", {"experiment_id": experiment_id})
        block = result.content[0]
        assert isinstance(block, types.TextContent) and not result.is_error
        wire = size(result.model_dump(mode="json", by_alias=True, exclude_none=True)) + ENVELOPE_RESERVE
        base = f"bia://experiments/{experiment_id}/files/{key}"
        svg = await client.read_resource(f"{base}/conditions.svg")
        png = await client.read_resource(f"{base}/heatmap.png")
        (html,) = (await client.read_resource(f"{base}/report.html")).contents
        assert isinstance(html, types.TextResourceContents) and html.mime_type == "text/html"
        assert html.text.startswith("<!doctype html>")
        (pdf,) = (await client.read_resource(f"{base}/report.pdf")).contents
        assert isinstance(pdf, types.BlobResourceContents) and pdf.mime_type == "application/pdf"
        assert pdf.blob.startswith("JVBERi0")  # base64-encoded %PDF-
        return json.loads(block.text), wire, svg, png


def test_plate_experiment_end_to_end(
    make_app: Callable[..., App],
    catalog: InMemoryCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _add_plate(catalog)
    app = make_app()
    doc = app.create_experiment(CreateExperimentRequest(name="Drug X dose response", plate_format=24), "studio")
    doc = app.edit_experiment(
        doc.experiment_id,
        ExperimentEdit.model_validate({"expected_revision": 1, "ops": [{"op": "import_layout", "csv": LAYOUT_CSV}]}),
        "studio",
    )
    preview = app.preview_plate_import(doc.experiment_id, "plate")
    # The catalog also holds the F2 demo image, which has no well: listed with the reason, not mapped.
    assert preview.mapped == 24 and preview.unmapped == 1
    (unmapped,) = [item for item in preview.items if item.well is None]
    assert unmapped.reason and "file name" in unmapped.reason
    assert {item.source for item in preview.items if item.well} == {"filename"}
    images = [WellImage(well=i.well, ref=i.ref, field=i.field or 1, source="filename") for i in preview.items if i.well]
    doc = app.edit_experiment(
        doc.experiment_id,
        ExperimentEdit(expected_revision=doc.revision, ops=[{"op": "set_images", "images": images}]),  # type: ignore[list-item]
        "studio",
    )
    with pytest.raises(BiaError) as stale:
        app.analyze_experiment(
            doc.experiment_id, AnalyzeExperimentRequest(expected_revision=doc.revision - 1, nuclear_channel=0)
        )
    assert stale.value.code is ErrorCode.REVISION_CONFLICT
    batch = app.analyze_experiment(
        doc.experiment_id,
        AnalyzeExperimentRequest(
            expected_revision=doc.revision,
            nuclear_channel=0,
            marker_channel=1,
            params=SegmentationParams(engine="baseline"),
        ),
        "studio",
    )
    _wait(app, batch.batch_id)
    doc = app.get_experiment(doc.experiment_id)
    assert doc.analysis.batch_id == batch.batch_id and doc.analysis.marker_channel == 1
    reason = "Bubble over the well (visual check)"
    doc = app.edit_experiment(
        doc.experiment_id,
        ExperimentEdit.model_validate(
            {"expected_revision": doc.revision, "ops": [{"op": "exclude", "wells": ["D06"], "reason": reason}]}
        ),
        "studio",
    )

    table = app.experiment_wells(doc.experiment_id)
    assert len(table.rows) == 24 and all(r.analysed_images == 1 and r.count for r in table.rows)
    result = app.experiment_stats(doc.experiment_id)
    assert result.metric == "marker_ratio" and result.unit_of_analysis == "well" and result.reference == "dmso"
    assert result.wells_total == 24 and result.wells_analysed == 23
    assert result.omnibus is not None and result.omnibus.test == "kruskal_wallis" and result.omnibus.groups == 6
    assert [c.name for c in result.comparisons] == [f"Drug X {d:g} nM" for d in DOSES_NM]
    assert result.comparisons[-1].cliffs_delta == -1 and result.comparisons[-1].magnitude == "large"
    (fit,) = result.dose_response
    assert fit.compound == "Drug X" and fit.unit == "nM" and fit.n_wells == 19 and fit.n_concentrations == 5
    assert fit.ic50 is not None and 0.6 * TRUE_IC50_NM < fit.ic50 < 1.6 * TRUE_IC50_NM
    assert fit.ci_low is not None and fit.ci_high is not None and fit.ci_low < fit.ic50 < fit.ci_high
    assert {q.id for q in result.qc} == {"focus", "count_outliers", "edge_effect"}
    assert [(e.well, e.reason) for e in result.exclusions] == [("D06", reason)]
    assert reason in result.methods_text and "Kruskal" in result.methods_text and "Holm" in result.methods_text
    assert "well" in result.notes[0].lower()

    # Figures: valid SVG (XML), PNG at 300 dpi; exports read in pandas with the reason.
    files = result.files
    assert set(files.figures) == {
        f"{n}.{t}" for n in ("conditions", "dose_response", "heatmap", "objects") for t in ("svg", "png")
    }
    for name in files.figures:
        path = app.experiment_file(doc.experiment_id, files.key, name)
        if name.endswith(".svg"):
            assert ET.parse(path).getroot().tag.endswith("svg")
        else:
            with Image.open(path) as image:
                assert image.info["dpi"] == pytest.approx((300, 300), abs=0.01)
    tidy = pd.read_csv(app.experiment_file(doc.experiment_id, files.key, "tidy.csv"))
    assert set(tidy["metric"]) >= {"count", "marker_ratio"}
    assert tidy.loc[tidy["well"] == "D06", "exclusion_reason"].iloc[0] == reason
    per_well = pd.read_csv(app.experiment_file(doc.experiment_id, files.key, "per_well.csv"))
    assert len(per_well) == 24 and per_well.loc[per_well["well"] == "D06", "excluded"].iloc[0]
    methods = app.experiment_file(doc.experiment_id, files.key, "methods.txt").read_text("utf-8")
    assert reason in methods
    with pytest.raises(BiaError):
        app.experiment_file(doc.experiment_id, "../../x", "per_well.csv")
    with pytest.raises(BiaError):
        app.experiment_file(doc.experiment_id, files.key, "experiment.json")

    welch = app.experiment_stats(doc.experiment_id, test_family="welch_games_howell")
    assert welch.omnibus is not None and welch.omnibus.test == "welch_anova" and welch.correction == "games_howell"
    count = app.experiment_stats(doc.experiment_id, metric="count")
    assert count.metric == "count" and count.metric_label and len(count.comparisons) == 5
    assert all(f.ic50 is not None or f.message for f in count.dose_response)

    # MCP: the same StatsResult, within the 16 KiB result budget; files as resources.
    payload, wire, svg, png = asyncio.run(_mcp_stats(app, doc.experiment_id, files.key))
    assert payload == json.loads(result.model_dump_json(by_alias=True, exclude_none=True))
    assert wire <= RESULT_BUDGET
    (svg_contents,) = svg.contents
    assert isinstance(svg_contents, types.TextResourceContents) and svg_contents.text.lstrip().startswith("<")
    (png_contents,) = png.contents
    assert isinstance(png_contents, types.BlobResourceContents) and png_contents.mime_type == "image/png"

    # REST: the same document; stale edits are 409; files downloadable.
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url=BASE) as client:
        listed = client.get("/api/experiments").json()
        assert listed[0]["experiment_id"] == doc.experiment_id
        got = client.get(f"/api/experiments/{doc.experiment_id}/stats").json()
        assert got == json.loads(result.model_dump_json(by_alias=True))
        stale_edit = client.post(
            f"/api/experiments/{doc.experiment_id}/edit",
            json={"expected_revision": 1, "ops": [{"op": "rename", "name": "late"}]},
        )
        assert stale_edit.status_code == 409 and stale_edit.json()["code"] == "REVISION_CONFLICT"
        layout = client.get(f"/api/experiments/{doc.experiment_id}/layout.csv")
        assert layout.status_code == 200 and layout.text.startswith("well,condition,compound")
        svg_file = client.get(f"{files.url}conditions.svg", params={"download": "true"})
        assert svg_file.status_code == 200 and svg_file.headers["content-type"].startswith("image/svg+xml")
        assert "attachment" in svg_file.headers["content-disposition"]
        missing = client.get(f"/api/experiments/{doc.experiment_id}/files/{files.key}/secret.txt")
        assert missing.status_code == 422 and missing.json()["field"] == "name"
        wells = client.get(f"/api/experiments/{doc.experiment_id}/wells").json()
        assert len(wells["rows"]) == 24

    # CLI: stats --out writes the files and result.json; the independent parity script agrees.
    monkeypatch.setenv("BIA_HOME", str(tmp_path / "cli-home"))
    monkeypatch.setattr(cli_module, "_build_app", lambda settings, **_: app)
    monkeypatch.setattr(App, "close", lambda self: None)
    out = tmp_path / "stats-out"
    runner = CliRunner()
    shown = runner.invoke(cli_module.cli, ["experiment", "stats", doc.experiment_id, "--out", str(out)])
    assert shown.exit_code == 0, shown.output
    assert "IC50" in shown.output and reason in shown.output
    assert {"per_well.csv", "tidy.csv", "result.json", "conditions.svg", "heatmap.png"} <= {
        p.name for p in out.iterdir()
    }
    pytest.importorskip("scikit_posthocs")
    parity = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "stats_parity.py"), str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert parity.returncode == 0, parity.stdout + parity.stderr
    assert "IC50" in parity.stdout and " 0/" not in parity.stdout


def test_cli_layout_import_reads_utf8_and_exclude_needs_reason(
    make_app: Callable[..., App], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bia_settings: Settings
) -> None:
    app = make_app()
    monkeypatch.setenv("BIA_HOME", str(tmp_path / "cli-home"))
    monkeypatch.setattr(cli_module, "_build_app", lambda settings, **_: app)
    monkeypatch.setattr(App, "close", lambda self: None)
    runner = CliRunner()
    created = runner.invoke(cli_module.cli, ["experiment", "create", "CLI plate", "--plate", "96", "--json"])
    assert created.exit_code == 0, created.output
    experiment_id = json.loads(created.output)["experiment_id"]
    layout = tmp_path / "layout.csv"
    layout.write_text("﻿well,condition,compound,concentration,unit,replicate\nA01,LY 2.5 µM,LY,2.5,µM,1\n", "utf-8")
    imported = runner.invoke(cli_module.cli, ["experiment", "layout", experiment_id, "--import", str(layout), "--json"])
    assert imported.exit_code == 0, imported.output
    doc = json.loads(imported.output)
    assert doc["conditions"][0]["name"] == "LY 2.5 µM" and doc["conditions"][0]["unit"] == "µM"
    no_reason = runner.invoke(cli_module.cli, ["experiment", "exclude", experiment_id, "A01"])
    assert no_reason.exit_code == 2
    excluded = runner.invoke(
        cli_module.cli, ["experiment", "exclude", experiment_id, "A01", "--reason", "Debris", "--json"]
    )
    assert excluded.exit_code == 0 and json.loads(excluded.output)["exclusions"][0]["reason"] == "Debris"
    stale = runner.invoke(
        cli_module.cli,
        ["experiment", "include", experiment_id, "A01", "--expected-revision", "1", "--json"],
    )
    assert stale.exit_code == 3 and json.loads(stale.output)["code"] == "REVISION_CONFLICT"
    exported = tmp_path / "out.csv"
    done = runner.invoke(cli_module.cli, ["experiment", "layout", experiment_id, "--export", str(exported)])
    assert done.exit_code == 0
    rows = list(csv.reader(io.StringIO(exported.read_text("utf-8"))))
    assert rows[1][:2] == ["A01", "LY 2.5 µM"]


# --------------------------------------------------------------------------- review regressions


def test_identical_wells_give_no_test_instead_of_p_zero() -> None:
    same = {"ref": np.zeros(4), "a": np.zeros(3), "b": np.zeros(5)}
    test, comparisons, notes = stats.compare_to_reference(same, "ref", "kruskal_dunn")
    assert test is None and comparisons == [] and "same value" in notes[0]
    test, comparisons, notes = stats.compare_to_reference(same, "ref", "welch_games_howell")
    assert test is None and comparisons == [] and notes
    assert stats.kruskal_wallis(same) is None


def _analyzer(store: ExperimentStore) -> experiments.ExperimentAnalyzer:
    def unused(*_: Any) -> Any:
        raise AssertionError("not called without runs")

    hooks = experiments.ExperimentHooks(
        batch=unused, run=lambda _run_id: None, labels=unused, table=unused, read_plane=unused, version="test"
    )
    return experiments.ExperimentAnalyzer(store, hooks)


def _plate_doc(store: ExperimentStore, n_conditions: int, wells_each: int, plate: int) -> Any:
    from bioimage_agent.projects import plate_wells

    wells = plate_wells(plate)  # type: ignore[arg-type]
    lines = ["well,condition,compound,concentration,unit,replicate"]
    for index in range(n_conditions * wells_each):
        condition = index // wells_each
        name = "Vehicle" if condition == 0 else f"Compound {condition % 3} {condition * 1.25:g} nM"
        compound = "" if condition == 0 else f"Compound {condition % 3}"
        dose = "0" if condition == 0 else f"{condition * 1.25:g}"
        lines.append(f"{wells[index]},{name},{compound},{dose},{'' if condition == 0 else 'nM'},1")
    doc = store.create(CreateExperimentRequest(name="regression", plate_format=plate), "test")
    return _edit(store, doc.experiment_id, 1, {"op": "import_layout", "csv": "\n".join(lines) + "\n"})


def _rows(doc: Any, value: Callable[[int], float]) -> list[Any]:
    from bioimage_agent.domain.types import WellRow

    order = {c.id: i for i, c in enumerate(doc.conditions)}
    return [
        WellRow(well=w.well, condition=w.condition, images=1, analysed_images=1, count=value(order[w.condition]))
        for w in doc.wells
    ]


def test_all_wells_equal_report_no_omnibus_and_no_p_in_methods(store: ExperimentStore, tmp_path: Path) -> None:
    doc = _plate_doc(store, 4, 3, 24)
    analyzer = _analyzer(store)
    objects = experiments._Objects(experiments._empty_objects(), {}, {}, {}, None, None, [], [])
    rows = _rows(doc, lambda _condition: 0.0)
    for family in ("kruskal_dunn", "welch_games_howell"):
        result = analyzer._compute(doc, objects, rows, None, "count", family, "r2-count-x-0", tmp_path / family)
        assert result.omnibus is None and result.comparisons == []
        assert "Kruskal" not in result.methods_text and "p <" not in result.methods_text
        assert "p =" not in result.methods_text
        assert any("same value" in note or "variation" in note for note in result.notes)


def test_many_conditions_full_over_rest_compact_over_mcp(
    make_app: Callable[..., App], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bioimage_agent.mcp_server.server import compact_stats

    app = make_app()
    store: ExperimentStore = app._experiments
    doc = _plate_doc(store, 44, 3, 384)
    objects = experiments._Objects(experiments._empty_objects(), {}, {}, {}, None, None, [], [])
    rows = _rows(doc, lambda condition: 100.0 + 3 * condition + (hash(condition) % 7))
    key = "r2-count-kruskal_dunn-0123456789"
    directory = store.cache_dir(doc.experiment_id) / "stats" / key
    result = _analyzer(store)._compute(doc, objects, rows, None, "count", "kruskal_dunn", key, directory)
    (directory / "result.json").write_text(result.model_dump_json(by_alias=True), "utf-8")
    assert len(result.groups) == 44 and len(result.comparisons) == 43 and not result.truncated
    full = size(result.model_dump(mode="json", by_alias=True, exclude_none=True)) + ENVELOPE_RESERVE
    assert full > RESULT_BUDGET  # REST / CLI / Studio get all of it

    def fits(candidate: Any) -> bool:
        return size(candidate.model_dump(mode="json", by_alias=True, exclude_none=True)) + ENVELOPE_RESERVE <= (
            RESULT_BUDGET
        )

    compact = compact_stats(result, fits)
    assert compact.truncated and fits(compact) and not result.truncated
    assert compact.reference in {g.condition for g in compact.groups}
    assert {c.condition for c in compact.comparisons} <= {g.condition for g in compact.groups}
    assert any("result.json" in note for note in compact.notes)

    monkeypatch.setattr(app, "experiment_stats", lambda *_args: result)

    async def call() -> tuple[dict[str, Any], int, Any]:
        async with _mcp_client(app) as client:
            answer = await client.call_tool("experiment_stats", {"experiment_id": doc.experiment_id})
            block = answer.content[0]
            assert isinstance(block, types.TextContent) and not answer.is_error
            wire = size(answer.model_dump(mode="json", by_alias=True, exclude_none=True)) + ENVELOPE_RESERVE
            whole = await client.read_resource(f"{result.files.uri}result.json")
            return json.loads(block.text), wire, whole

    payload, wire, whole = asyncio.run(call())
    assert wire <= RESULT_BUDGET and payload["truncated"] is True
    (contents,) = whole.contents
    assert isinstance(contents, types.TextResourceContents)
    assert len(json.loads(contents.text)["groups"]) == 44


def test_restore_keeps_the_analysis_with_its_batch(store: ExperimentStore) -> None:
    doc = store.create(CreateExperimentRequest(name="restore", plate_format=24), "test")
    doc = _edit(store, doc.experiment_id, 1, {"op": "import_layout", "csv": LAYOUT_CSV})

    def analyse(document: Any, _history: Any) -> None:
        document.analysis = document.analysis.model_copy(
            update={"nuclear_channel": 1, "marker_channel": 0, "batch_id": "batch_x"}
        )

    analysed = store.update(doc.experiment_id, doc.revision, analyse, "test")
    restored = _edit(store, doc.experiment_id, analysed.revision, {"op": "restore", "revision": 1})
    assert restored.wells == [] and restored.analysis == analysed.analysis


@pytest.mark.parametrize(
    "op",
    [
        '{"op": "upsert_condition", "name": "Drug", "compound": "D", "concentration": Infinity}',
        '{"op": "upsert_condition", "name": "Drug", "compound": "D", "concentration": NaN}',
        '{"op": "set_analysis", "positive_threshold": NaN}',
        '{"op": "set_analysis", "positive_threshold": -Infinity}',
    ],
)
def test_non_finite_numbers_are_refused(make_app: Callable[..., App], op: str) -> None:
    app = make_app()
    doc = app.create_experiment(CreateExperimentRequest(name="finite", plate_format=24), "test")
    with TestClient(create_api(app, app.settings, mount_mcp=False), base_url=BASE) as client:
        response = client.post(
            f"/api/experiments/{doc.experiment_id}/edit",
            content=f'{{"expected_revision": 1, "ops": [{op}]}}',
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 422, response.text
    assert app.get_experiment(doc.experiment_id).revision == 1


def test_qc_counts_excluded_flagged_wells_as_handled(store: ExperimentStore) -> None:
    from bioimage_agent.domain.types import WellRow

    def rows(excluded: set[str]) -> list[Any]:
        return [
            WellRow(
                well=f"A{c:02d}",
                condition="x",
                images=1,
                analysed_images=1,
                count=3000.0 if c == 1 else 300.0 + c,
                focus=1.0,
                excluded=f"A{c:02d}" in excluded,
            )
            for c in range(1, 13)
        ]

    doc = store.create(CreateExperimentRequest(name="qc", plate_format=96), "test")
    check = next(q for q in experiments._qc_checks(doc, rows(set()), "count") if q.id == "count_outliers")
    assert check.status == "warn" and check.wells == ["A01"]
    check = next(q for q in experiments._qc_checks(doc, rows({"A01"}), "count") if q.id == "count_outliers")
    assert check.status == "pass" and check.wells == [] and "Already excluded: A01" in check.detail


def test_figure_labels_keep_units_and_undetermined_ic50_is_not_drawn() -> None:
    from bioimage_agent import report
    from bioimage_agent.domain.types import DoseResponseFit

    labels = report._labels(["Wortmannin 15.63 nM", "Compound with a long name 125.0 nM", "…125.0 µM x"])
    assert labels[0] == "Wortmannin 15.63 nM" and labels[1].endswith("125.0 nM")
    clash = report._labels(
        ["A very long compound name, batch 7 125.0 nM", "A very long compound name, batch 9 125.0 nM"]
    )
    assert len(set(clash)) == 2
    fit = DoseResponseFit(
        compound="Flat", unit="nM", ic50=0.27, hill=-14.0, top=1.0, bottom=0.9, n_wells=12, n_concentrations=4,
        ci_method="Wald", message="The 95 % confidence interval is unbounded: the data do not constrain the IC50.",
    )  # fmt: skip
    points = [report.DosePoint("Flat", d, 1.0 + 0.01 * i) for i, d in enumerate([1.0, 2.0, 4.0, 8.0] * 3)]
    figure: Any = report._dose_figure(points, [fit], "ratio", {"Flat": "#9C4DF4"})
    (ax,) = figure.axes
    assert "not determined" in ax.get_title(loc="left") and "IC50 =" not in ax.get_title(loc="left")
    assert len(ax.lines) == 0 and len(ax.patches) == 0


def test_compound_conditions_share_a_hue_shaded_by_concentration() -> None:
    import colorsys

    conditions, _ = parse_layout_csv(LAYOUT_CSV, 24)
    drug = [c for c in conditions if c.compound == "Drug X"]

    def hls(color: str) -> tuple[float, float, float]:
        return colorsys.rgb_to_hls(*(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)))

    hues = {round(hls(c.color)[0], 2) for c in drug}
    lightness = [hls(c.color)[1] for c in sorted(drug, key=lambda c: c.concentration or 0)]
    assert len(hues) == 1 and lightness == sorted(lightness, reverse=True)
    assert conditions[0].color not in {c.color for c in drug}


def test_analyze_records_its_batch_despite_a_concurrent_edit(
    make_app: Callable[..., App], catalog: InMemoryCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_plate(catalog)
    app = make_app()
    doc = app.create_experiment(CreateExperimentRequest(name="race", plate_format=24), "studio")
    doc = app.edit_experiment(
        doc.experiment_id,
        ExperimentEdit.model_validate({"expected_revision": 1, "ops": [{"op": "import_layout", "csv": LAYOUT_CSV}]}),
    )
    preview = app.preview_plate_import(doc.experiment_id, "plate")
    images = [WellImage(well=i.well, ref=i.ref, field=i.field or 1) for i in preview.items if i.well]
    doc = app.edit_experiment(
        doc.experiment_id,
        ExperimentEdit(expected_revision=doc.revision, ops=[{"op": "set_images", "images": images}]),  # type: ignore[list-item]
    )
    original = App.start_batch
    concurrent: list[dict[str, Any]] = []

    def start_then_edit(self: App, request: Any, client: Any = None, **kwargs: Any) -> Any:
        info = original(self, request, client, **kwargs)
        current = self.get_experiment(doc.experiment_id)
        edit = {"expected_revision": current.revision, "ops": concurrent}
        self.edit_experiment(doc.experiment_id, ExperimentEdit.model_validate(edit), "other-client")
        return info

    monkeypatch.setattr(App, "start_batch", start_then_edit)
    request = AnalyzeExperimentRequest(expected_revision=doc.revision, params=SegmentationParams(engine="baseline"))

    concurrent[:] = [{"op": "rename", "name": "renamed meanwhile"}]
    batch = app.analyze_experiment(doc.experiment_id, request, "studio")
    recorded = app.get_experiment(doc.experiment_id)
    assert recorded.name == "renamed meanwhile" and recorded.analysis.batch_id == batch.batch_id
    _wait(app, batch.batch_id)

    concurrent[:] = [{"op": "set_images", "images": [i.model_dump() for i in images[:-1]]}]
    request = AnalyzeExperimentRequest(
        expected_revision=recorded.revision, params=SegmentationParams(engine="baseline", min_size_px=20)
    )
    with pytest.raises(BiaError) as conflict:
        app.analyze_experiment(doc.experiment_id, request, "studio")
    assert conflict.value.code is ErrorCode.REVISION_CONFLICT
    after = app.get_experiment(doc.experiment_id)
    assert after.analysis.batch_id == batch.batch_id and len(after.images) == len(images) - 1
    (cancelled,) = [b for b in app.list_batches() if b.batch_id != batch.batch_id]
    assert cancelled.cancel_requested or cancelled.state == "cancelled"
