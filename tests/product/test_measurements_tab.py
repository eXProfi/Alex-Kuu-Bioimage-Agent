"""Measurements tab backend (task_0012) on a real baseline run of F2.

Filter check with clause spans, server-side summary (histogram and scatter
sample), offset pages for the virtualised table, the streamed filtered CSV,
saved filters outside the immutable run, and the acceptance parity: the same
``bia.filter/1`` text gives the same count through MCP ``measurements``, the
REST endpoints the Studio uses, and pandas on the run's CSV.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
import mcp_types as types
import numpy as np
import pandas as pd
import pytest
from conftest import F2_REF
from fastapi.testclient import TestClient
from mcp import Client
from mcp.shared.memory import create_client_server_memory_streams

from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import MEASUREMENT_COLUMNS, RunManifest, SegmentationParams, SegmentRequest
from bioimage_agent.fixtures import dense_synthetic_nuclei
from bioimage_agent.mcp_server import build_mcp_server
from bioimage_agent.settings import Settings

ACCEPTANCE_FILTER = "area_um2 > 30 AND solidity > 0.9"
BASE = "http://127.0.0.1:8765"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def f2_run(make_app: Any) -> tuple[App, RunManifest]:
    app = make_app()
    job = app.start_segmentation(SegmentRequest(ref=F2_REF, params=SegmentationParams(engine="baseline")), "cli")
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "succeeded", finished
    return app, app.get_run(finished.run_id)


def _csv(app: App, run: RunManifest) -> pd.DataFrame:
    return pd.read_csv(app.artifact_path(run.run_id, "measurements.csv"))


def _pandas_count(table: pd.DataFrame) -> int:
    return int(((table["area_um2"] > 30) & (table["solidity"] > 0.9)).sum())


def _rest(app: App, settings: Settings) -> TestClient:
    return TestClient(create_api(app, settings, mount_mcp=False), base_url=BASE)


# --------------------------------------------------------------------------- filter check


def test_check_filter_gives_canonical_text_clauses_and_count(f2_run: Any) -> None:
    app, run = f2_run
    table = _csv(app, run)
    check = app.check_filter(run.run_id, ACCEPTANCE_FILTER)
    assert check.ok and check.error is None and check.span is None
    assert check.filter == "area_um2 > 30 and solidity > 0.9"
    assert [(c.column, c.op, c.value) for c in check.clauses] == [("area_um2", ">", 30.0), ("solidity", ">", 0.9)]
    assert check.total == len(table) and check.matched == _pandas_count(table) > 0
    empty = app.check_filter(run.run_id, "  ")
    assert empty.ok and empty.filter is None and empty.matched == empty.total == len(table)


@pytest.mark.parametrize(
    ("text", "code", "span"),
    [
        ("area_um2 > 30 and solidity >> 0.9", ErrorCode.INVALID_ARGUMENT, (18, 33)),
        ("area_um2 > 30 AND bogus < 1", ErrorCode.INVALID_ARGUMENT, (18, 27)),
        ("  area_px = 3", ErrorCode.INVALID_ARGUMENT, (2, 13)),
        ("area_px > 3 and ", ErrorCode.INVALID_ARGUMENT, (16, 16)),
        ("x" * 1100, ErrorCode.INVALID_ARGUMENT, None),
    ],
)
def test_check_filter_reports_the_offending_clause(f2_run: Any, text: str, code: ErrorCode, span: Any) -> None:
    app, run = f2_run
    check = app.check_filter(run.run_id, text)
    assert not check.ok and check.matched is None and check.clauses == []
    assert check.error is not None and check.error.code is code and check.error.field == "filter"
    assert check.error.recovery
    assert check.span == span


def test_check_filter_names_units_errors_and_unknown_runs(make_app: Any, catalog: Any, f2_arrays: Any) -> None:
    from conftest import InMemorySource

    catalog.add(InMemorySource("file:demo/no_units.tif", f2_arrays[0], pixel_size=None))
    app = make_app()
    job = app.start_segmentation(
        SegmentRequest(ref="file:demo/no_units.tif", params=SegmentationParams(engine="baseline")), "cli"
    )
    run_id = app.job(job.job_id, "wait", 30).run_id
    check = app.check_filter(run_id, "area_px > 3 and area_um2 > 30")
    assert check.error is not None and check.error.code is ErrorCode.UNITS_UNAVAILABLE and check.span == (16, 29)
    with pytest.raises(BiaError) as caught:
        app.check_filter("run_20261209T000000Z_00000000", "area_px > 3")
    assert caught.value.code is ErrorCode.RUN_NOT_FOUND


# --------------------------------------------------------------------------- summary and pages


def test_summary_histogram_and_scatter_match_pandas(f2_run: Any) -> None:
    app, run = f2_run
    table = _csv(app, run)
    keep = (table["area_um2"] > 30) & (table["solidity"] > 0.9)
    summary = app.measurement_summary(run.run_id, filter=ACCEPTANCE_FILTER, bins=12, sample=5)
    assert (summary.total, summary.matched) == (len(table), int(keep.sum()))
    assert summary.filter == "area_um2 > 30 and solidity > 0.9" and summary.units_available
    hist = summary.histogram
    assert hist.column == "area_um2" and len(hist.edges) == 13 and len(hist.all) == len(hist.matched) == 12
    expected_all, edges = np.histogram(table["area_um2"], bins=12)
    np.testing.assert_allclose(hist.edges, edges)
    assert hist.all == expected_all.tolist()
    assert hist.matched == np.histogram(table["area_um2"][keep], bins=edges)[0].tolist()
    scatter = summary.scatter
    assert (scatter.x, scatter.y, scatter.available) == ("area_um2", "mean_intensity", int(keep.sum()))
    assert scatter.sampled and len(scatter.points) == 5
    by_label = table.set_index("label")
    for x, y, label in scatter.points:
        assert keep[table["label"] == label].all()
        assert (x, y) == (by_label.at[label, "area_um2"], by_label.at[label, "mean_intensity"])
    assert app.measurement_summary(run.run_id, filter=ACCEPTANCE_FILTER, bins=12, sample=5) == summary  # seeded
    stats = {s.column: s for s in summary.stats}
    assert stats["area_um2"].median == pytest.approx(float(table["area_um2"][keep].median()))
    assert stats["touches_border"].mean == pytest.approx(float(table["touches_border"][keep].mean()))
    full = app.measurement_summary(run.run_id, histogram="solidity", x="centroid_x_px", y="centroid_y_px")
    assert full.matched == len(table) and not full.scatter.sampled and len(full.scatter.points) == len(table)
    assert sum(full.histogram.matched) == sum(full.histogram.all) == len(table)
    for kwargs, field in (({"x": "volume"}, "x"), ({"bins": 0}, "bins"), ({"sample": 10_001}, "sample")):
        with pytest.raises(BiaError) as caught:
            app.measurement_summary(run.run_id, **kwargs)
        assert (caught.value.code, caught.value.field) == (ErrorCode.INVALID_ARGUMENT, field)


def test_offset_pages_tile_the_sorted_filtered_table(f2_run: Any) -> None:
    app, run = f2_run
    table = _csv(app, run)
    expected = table[table["area_um2"] > 20].sort_values(["solidity", "label"], ascending=[False, True])
    labels: list[int] = []
    for offset in range(0, len(expected), 7):
        page = app.measurements(
            run.run_id,
            filter="area_um2 > 20",
            sort="solidity",
            descending=True,
            columns=["label"],
            limit=7,
            offset=offset,
        )
        labels += [row[0] for row in page.rows]
    assert labels == expected["label"].tolist()
    with pytest.raises(BiaError) as caught:
        app.measurements(run.run_id, limit=5, offset=3, cursor=app.measurements(run.run_id, limit=2).next_cursor)
    assert (caught.value.code, caught.value.field) == (ErrorCode.INVALID_ARGUMENT, "offset")


# --------------------------------------------------------------------------- export


def test_filtered_csv_export_streams_the_same_rows_as_pandas(f2_run: Any, bia_settings: Settings) -> None:
    app, run = f2_run
    table = _csv(app, run)
    expected = table[(table["area_um2"] > 30) & (table["solidity"] > 0.9)]
    with _rest(app, bia_settings) as client:
        response = client.get(f"/api/runs/{run.run_id}/measurements.csv", params={"filter": ACCEPTANCE_FILTER})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        assert response.headers["content-disposition"] == (
            f'attachment; filename="{run.run_id}_measurements_filtered.csv"'
        )
        assert response.headers["x-bia-rows"] == str(len(expected))
        assert response.headers["x-bia-filter"] == "area_um2 > 30 and solidity > 0.9"
        exported = pd.read_csv(io.BytesIO(response.content))
        assert tuple(exported.columns) == MEASUREMENT_COLUMNS
        pd.testing.assert_frame_equal(exported.reset_index(drop=True), expected.reset_index(drop=True))

        narrow = client.get(
            f"/api/runs/{run.run_id}/measurements.csv",
            params={"filter": "area_px > 1e9", "columns": "label,area_px"},
        )
        assert narrow.status_code == 200 and narrow.text == "label,area_px\n"
        bad = client.get(f"/api/runs/{run.run_id}/measurements.csv", params={"filter": "area_px >> 3"})
        assert bad.status_code == 422 and bad.json()["field"] == "filter"


@pytest.mark.parametrize("text", ["label > 1 and " * 85 + "label > 1", "area_px > \uff13\uff10"])
def test_every_route_reports_the_grammar_error_of_the_same_text(f2_run: Any, bia_settings: Settings, text: str) -> None:
    """Over-long text (1111 characters) and non-ASCII digits: one validator, identical errors on every route."""
    app, run = f2_run
    expected = app.check_filter(run.run_id, text).error
    assert expected is not None and expected.field == "filter"
    base = f"/api/runs/{run.run_id}/measurements"
    with _rest(app, bia_settings) as client:
        check = client.get(f"{base}/check", params={"filter": text}).json()
        assert check["ok"] is False and check["error"]["message"] == expected.message
        for path in (base, f"{base}/summary", f"{base}.csv"):
            response = client.get(path, params={"filter": text})
            assert response.status_code == 422, path
            body = response.json()
            assert (body["code"], body["field"], body["message"]) == ("INVALID_ARGUMENT", "filter", expected.message)


def test_csv_chunks_keep_the_contract_format(make_app: Any) -> None:
    from bioimage_agent import filters

    frame = pd.DataFrame({"label": np.arange(1, 25_002), "solidity": np.linspace(0.5, 1.0, 25_001)})
    frame.loc[3, "solidity"] = np.nan
    chunks = list(filters.csv_chunks(frame, ["label", "solidity"]))
    assert (
        len(chunks) == -(-len(frame) // filters.CSV_CHUNK_ROWS) > 1
        and chunks[0].startswith(b"label,solidity\n")
        and not chunks[1].startswith(b"label")
    )
    back = pd.read_csv(io.BytesIO(b"".join(chunks)))
    pd.testing.assert_frame_equal(back, frame)
    assert b"\n4,\n" in chunks[0]  # missing value is an empty field


# --------------------------------------------------------------------------- saved filters


def test_saved_filters_live_outside_the_immutable_run(f2_run: Any, make_app: Any, bia_settings: Settings) -> None:
    app, run = f2_run
    run_dir = bia_settings.resolved_runs_dir / run.run_id
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in run_dir.iterdir()}
    assert app.saved_filters(run.run_id).items == []
    saved = app.save_filter(run.run_id, "  Large  solid ", ACCEPTANCE_FILTER)
    assert [(i.name, i.filter) for i in saved.items] == [("Large solid", "area_um2 > 30 and solidity > 0.9")]
    app.save_filter(run.run_id, "Округлые", "circularity >= 0.8")
    updated = app.save_filter(run.run_id, "Large solid", "area_um2 > 40")
    assert [(i.name, i.filter) for i in updated.items] == [
        ("Large solid", "area_um2 > 40"),
        ("Округлые", "circularity >= 0.8"),
    ]
    assert updated.items[0].created_at == saved.items[0].created_at < updated.items[0].updated_at

    document = bia_settings.resolved_runs_dir / ".filters" / f"{run.run_id}.json"
    assert json.loads(document.read_text(encoding="utf-8"))["schema"] == "bia.saved-filters/1"
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in run_dir.iterdir()} == before
    assert app.get_run(run.run_id) == run

    with _rest(app, bia_settings) as client:
        listed = client.get(f"/api/runs/{run.run_id}/filters").json()
        assert [i["name"] for i in listed["items"]] == ["Large solid", "Округлые"]
        put = client.put(f"/api/runs/{run.run_id}/filters/Tiny", json={"filter": "area_px < 60"})
        assert put.status_code == 200 and put.json()["items"][-1]["filter"] == "area_px < 60"
        bad = client.put(f"/api/runs/{run.run_id}/filters/Bad", json={"filter": "area_px >> 60"})
        assert bad.status_code == 422 and bad.json()["field"] == "filter"
        deleted = client.delete(f"/api/runs/{run.run_id}/filters/Tiny")
        assert [i["name"] for i in deleted.json()["items"]] == ["Large solid", "Округлые"]
        assert client.delete(f"/api/runs/{run.run_id}/filters/Tiny").status_code == 200  # idempotent

    for name in ("big/round", "a\\b", ".", ".."):  # each name must be one URL path segment
        with pytest.raises(BiaError) as caught:
            app.save_filter(run.run_id, name, "label > 1")
        assert (caught.value.code, caught.value.field) == (ErrorCode.INVALID_ARGUMENT, "name")
    with _rest(app, bia_settings) as client:
        bad_name = client.put(f"/api/runs/{run.run_id}/filters/a%5Cb", json={"filter": "label > 1"})
        assert bad_name.status_code == 422 and bad_name.json()["field"] == "name"

    for name, field in (("", "name"), ("x" * 61, "name"), ("ok", "filter")):
        with pytest.raises(BiaError) as caught:
            app.save_filter(run.run_id, name, "" if field == "filter" else "label > 1")
        assert (caught.value.code, caught.value.field) == (ErrorCode.INVALID_ARGUMENT, field)

    app.close()
    reopened = make_app(start_worker=False)
    assert [i.name for i in reopened.saved_filters(run.run_id).items] == ["Large solid", "Округлые"]


# --------------------------------------------------------------------------- acceptance parity


@asynccontextmanager
async def _mcp_client(app: App) -> AsyncIterator[Client]:
    @asynccontextmanager
    async def streams(pair: Any) -> AsyncIterator[Any]:
        yield pair

    handle = build_mcp_server(app)
    async with (
        create_client_server_memory_streams() as (client_streams, server_streams),
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(handle.serve_streams, *server_streams)
        client = Client(
            streams(client_streams),
            mode="legacy",
            cache=None,
            client_info=types.Implementation(name="parity", version="1.0"),
        )
        async with client:
            yield client
        with anyio.fail_after(5):
            await server_streams[0].aclose()


@pytest.mark.anyio
async def test_same_filter_same_count_through_mcp_rest_and_pandas(f2_run: Any, bia_settings: Settings) -> None:
    app, run = f2_run
    expected = _pandas_count(_csv(app, run))
    assert expected > 0
    async with _mcp_client(app) as client:
        result = await client.call_tool("measurements", {"run_id": run.run_id, "filter": ACCEPTANCE_FILTER})
    block = result.content[0]
    assert isinstance(block, types.TextContent) and result.is_error is False
    mcp_page = json.loads(block.text)
    assert mcp_page["filter"] == "area_um2 > 30 and solidity > 0.9"

    with _rest(app, bia_settings) as rest:
        params = {"filter": ACCEPTANCE_FILTER}
        check = rest.get(f"/api/runs/{run.run_id}/measurements/check", params=params).json()
        summary = rest.get(f"/api/runs/{run.run_id}/measurements/summary", params=params).json()
        page = rest.get(f"/api/runs/{run.run_id}/measurements", params={**params, "offset": 0, "limit": 5000}).json()
        exported = pd.read_csv(io.BytesIO(rest.get(f"/api/runs/{run.run_id}/measurements.csv", params=params).content))
    assert mcp_page["matched"] == check["matched"] == summary["matched"] == page["matched"] == expected
    assert len(page["rows"]) == len(exported) == expected
    assert sum(summary["histogram"]["matched"]) == expected
    assert sorted(r[0] for r in page["rows"]) == exported["label"].tolist()


def test_dense_fixture_is_separated_and_deterministic() -> None:
    """F2-XL (the 50 000-row proof image) at a small size: one separated nucleus per grid cell."""
    from scipy import ndimage

    image, labels = dense_synthetic_nuclei(seed=11, size=512)
    cells = int(512 // 18.35)
    assert image.dtype == np.uint16 and labels.dtype == np.uint32 and image.shape == labels.shape == (512, 512)
    assert np.array_equal(np.unique(labels[labels > 0]), np.arange(1, cells * cells + 1))
    # Every nucleus is its own foreground component: no two touch, none is split.
    _, components = ndimage.label(labels > 0)
    assert components == cells * cells
    # Nuclei are brighter than the background around them.
    assert image[labels > 0].mean() > image[labels == 0].mean() + 300
    again_image, again_labels = dense_synthetic_nuclei(seed=11, size=512)
    assert np.array_equal(image, again_image) and np.array_equal(labels, again_labels)
    with pytest.raises(ValueError, match="pitch"):
        dense_synthetic_nuclei(size=128, pitch=12.0)
