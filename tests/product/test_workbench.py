"""task_0011: segmentation workbench backend.

Difference categories of two runs (matched, split, merged, added, removed at IoU 0.5),
QC rules with suggested actions on F2, stage timings and tile progress of jobs, the
``edits`` summary of manual-edit children, the diameter estimate and the shared
diameter range over REST, MCP and the domain model. Real App, store, baseline engine
and measurement on the in-memory F2 source.
"""

from __future__ import annotations

import io
import json
import math

import numpy as np
import pytest
from conftest import F2_REF
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from bioimage_agent import evaluation, measure, qc
from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    DIAMETER_MAX_PX,
    DIAMETER_MIN_PX,
    DiameterRequest,
    EditSummary,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
)
from bioimage_agent.engines.baseline import BaselineEngine
from bioimage_agent.mcp_server.catalog import SegmentArgs
from bioimage_agent.mcp_server.server import _invalid_argument
from bioimage_agent.settings import Settings

BASE = "http://127.0.0.1:8765"


def segment(app: App, request: SegmentRequest) -> RunManifest:
    job = app.start_segmentation(request, client="cli")
    finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "succeeded", finished
    return app.get_run(finished.run_id)


def baseline(diameter: float | None = None, parent: str | None = None) -> SegmentRequest:
    params = SegmentationParams(engine="baseline", diameter_px=diameter)
    return SegmentRequest(ref=F2_REF, params=params, parent_run=parent)


def npy(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, array)
    return buffer.getvalue()


def strips(labels: np.ndarray, label: int, parts: int, first_new: int) -> np.ndarray:
    """Cut object ``label`` into ``parts`` vertical strips of equal width (new labels from ``first_new``).

    Neighbouring strips of a convex nucleus form a convex union, the over-split pattern QC looks for.
    """
    out = labels.copy()
    ys, xs = np.nonzero(labels == label)
    edges = np.linspace(xs.min(), xs.max() + 1, parts + 1)
    strip = np.minimum(np.searchsorted(edges, xs, side="right") - 1, parts - 1)
    for k in range(1, parts):
        out[ys[strip == k], xs[strip == k]] = first_new + k - 1
    return out


# --------------------------------------------------------------------------- Difference categories


def test_categories_of_constructed_labels() -> None:
    a = np.zeros((20, 40), np.uint16)
    b = np.zeros_like(a)
    a[2:8, 2:8] = 1
    b[2:8, 2:8] = 1  # matched
    a[2:8, 10:22] = 2
    b[2:8, 10:14], b[2:8, 14:18], b[2:8, 18:22] = 5, 6, 10  # A 2 split into three
    a[10:16, 2:5], a[10:16, 5:8], a[10:16, 8:11] = 3, 4, 11
    b[10:16, 2:11] = 7  # three A objects merged
    a[10:16, 20:26] = 8  # removed
    b[10:16, 30:36] = 9  # added

    cat = evaluation.categorize(a, b)
    assert [(x, y) for x, y, _ in cat.matched] == [(1, 1)]
    assert cat.split == [(2, [5, 6, 10])]
    assert cat.merged == [(7, [3, 4, 11])]
    assert (cat.added, cat.removed) == ([9], [8])
    stats = evaluation.stats_of(cat)
    assert (stats.matched, stats.split, stats.merged, stats.added, stats.removed) == (1, 1, 1, 1, 1)
    assert stats.only_a == stats.removed + stats.split + 3
    assert stats.only_b == stats.added + stats.merged + 3


def test_categories_on_f2_edits(f2_arrays) -> None:
    """F2 ground truth against an edited copy: one split, one merge, one removal, one addition."""
    _, truth = f2_arrays
    truth = truth.astype(np.uint32)
    top = int(truth.max())
    edited = strips(truth, 5, 3, top + 1)  # object 5 split into three
    ids = [12, 13, 14]  # three separate nuclei relabelled as one object
    edited[np.isin(edited, ids[1:])] = ids[0]
    edited[edited == 9] = 0  # removed
    edited[0:6, 0:6] = top + 10  # added in a free corner
    assert not truth[0:6, 0:6].any()

    cat = evaluation.categorize(truth, edited)
    assert cat.split == [(5, [5, top + 1, top + 2])]
    assert cat.merged == [(ids[0], ids)]
    assert cat.removed == [9]
    assert cat.added == [top + 10]
    stats = evaluation.match_stats(truth, edited)
    assert stats.matched == len(cat.matched) == top - 1 - len(ids) - 1  # all others match exactly
    assert (stats.split, stats.merged, stats.added, stats.removed) == (1, 1, 1, 1)
    assert stats.matched + stats.only_a == top and stats.matched + stats.only_b == len(np.unique(edited)) - 1


# --------------------------------------------------------------------------- QC rules on F2


def test_qc_flags_an_over_split_cluster_on_f2_with_merge_action(f2_arrays) -> None:
    image, truth = f2_arrays
    truth = truth.astype(np.uint32)
    areas = np.bincount(truth.ravel())[1:]
    big = int(np.argmin(np.abs(areas - np.median(areas)))) + 1  # a median nucleus: its thirds are small parts
    top = int(truth.max())
    split = strips(truth, big, 3, top + 1)
    table = measure.measure(split, image, None)

    findings = qc.qc_findings(split, table, downsample=1.0, intensity=image)
    over = [f for f in findings if f.flag == "over_split_candidate"]
    assert len(over) == 1, over
    assert sorted(over[0].labels) == sorted([big, top + 1, top + 2])
    assert over[0].action == "merge" and over[0].severity == "warning" and over[0].metric == "3 labels"
    ys, xs = np.nonzero(truth == big)
    assert over[0].bbox == (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    expected = {
        "over_split_candidate": "merge",
        "under_merge_candidate": "split",
        "tiny": "delete",
        "low_contrast": "ignore",
        "border": "ignore",
    }
    assert all(f.action == expected[f.flag] for f in findings)


def test_qc_under_merge_and_tiny_actions_on_f2(f2_arrays) -> None:
    image, truth = f2_arrays
    labels = truth.astype(np.uint32)
    # Two neighbouring nuclei joined by a one-pixel bridge: large and non-convex.
    a, b = 1, 2
    ya, xa = np.argwhere(labels == a).mean(axis=0).round().astype(int)
    yb, xb = np.argwhere(labels == b).mean(axis=0).round().astype(int)
    steps = max(abs(ya - yb), abs(xa - xb)) + 1
    line_y = np.linspace(ya, yb, steps).round().astype(int)
    line_x = np.linspace(xa, xb, steps).round().astype(int)
    for y, x in zip(line_y, line_x, strict=True):
        if labels[y, x] in (0, b):
            labels[y, x] = a
    labels[labels == b] = a
    top = int(labels.max())
    labels[100:102, 120:122] = top + 1  # a 4 px fragment
    table = measure.measure(labels, image, None)
    findings = qc.qc_findings(labels, table, downsample=1.0)
    tiny = [f for f in findings if f.flag == "tiny"]
    assert [f.labels for f in tiny] == [[top + 1]] and tiny[0].action == "delete" and tiny[0].metric == "4 px"
    merged = [f for f in findings if f.flag == "under_merge_candidate"]
    assert all(f.action == "split" for f in merged)


# --------------------------------------------------------------------------- App: compare, QC thumbnails, plane, labels


def test_compare_objects_counts_equal_the_compare_report(make_app) -> None:
    app = make_app()
    parent = segment(app, baseline(17))
    child = segment(app, baseline(5, parent=parent.run_id))
    assert child.parent_run == parent.run_id and child.edit_source == "parameters"
    assert child.object_count != parent.object_count

    report = app.compare_runs(parent.run_id, child.run_id)
    objects = app.compare_objects(parent.run_id, child.run_id)
    m = report.matching
    assert m is not None and report.relation == "a-parent-of-b"
    assert (
        len(objects.matched),
        len(objects.split),
        len(objects.merged),
        len(objects.added),
        len(objects.removed),
    ) == (
        m.matched,
        m.split,
        m.merged,
        m.added,
        m.removed,
    )
    assert m.split >= 1  # diameter 5 splits one F2 nucleus into three
    assert m.only_a == m.removed + m.split + sum(len(g.a) for g in objects.merged)
    assert m.only_b == m.added + m.merged + sum(len(g.b) for g in objects.split)
    assert json.dumps(report.model_dump(mode="json", by_alias=True)).__len__() <= 8192

    with pytest.raises(BiaError) as caught:
        app.compare_objects(parent.run_id, parent.run_id)
    assert caught.value.code is ErrorCode.INVALID_ARGUMENT


def test_qc_thumbnail_plane_png_and_labels_npy(make_app, f2_arrays) -> None:
    app = make_app()
    run = segment(app, baseline(5))
    findings = app.qc_findings(run.run_id)
    assert findings, "a small diameter produces QC findings"
    png = app.qc_thumbnail(run.run_id, 0)
    assert Image.open(io.BytesIO(png)).size == (96, 96)
    with pytest.raises(BiaError) as caught:
        app.qc_thumbnail(run.run_id, len(findings))
    assert caught.value.field == "index"

    plane = Image.open(io.BytesIO(app.plane_png(run.run_id)))
    assert plane.mode == "L" and plane.size == (256, 256)
    labels = np.load(io.BytesIO(app.labels_npy(run.run_id)), allow_pickle=False)
    assert labels.dtype.str in ("<u2", "<u4") and labels.shape == (256, 256)
    assert int(labels.max()) == run.object_count


# --------------------------------------------------------------------------- jobs: timings and tiles


def test_job_timings_are_published_live_and_equal_the_manifest(make_app) -> None:
    app = make_app()
    job = app.start_segmentation(baseline(17), client="cli")
    finished = app.job(job.job_id, "wait", 30)
    manifest = app.get_run(finished.run_id)
    assert [t.model_dump() for t in finished.timings] == [t.model_dump() for t in manifest.timings]
    assert [t.stage for t in finished.timings] == ["fetch", "normalize", "segment", "postprocess", "measure", "write"]
    assert finished.tiles is None  # the baseline engine segments the whole plane at once
    updates = [e.data for e in app.events.replay(0) if e.type == "job.updated" and e.data["job_id"] == job.job_id]
    grown = [len(u["timings"]) for u in updates]
    assert grown == sorted(grown) and grown[-1] == 6  # one more timing per finished stage, live
    for update in updates:  # each published timing is the manifest's, never revised
        assert update["timings"] == [t.model_dump(mode="json") for t in manifest.timings[: len(update["timings"])]]


# --------------------------------------------------------------------------- manual edits: edits summary and lineage


def test_manual_edit_child_records_edits_and_lineage_edge(make_app) -> None:
    app = make_app()
    parent = segment(app, baseline(5))
    over = next(f for f in app.qc_findings(parent.run_id) if f.flag == "over_split_candidate")
    labels = np.load(io.BytesIO(app.labels_npy(parent.run_id)), allow_pickle=False).copy()
    keep = min(over.labels)
    labels[np.isin(labels, over.labels)] = keep
    before = app.get_run(parent.run_id).model_dump(mode="json")

    child = app.import_labels(
        parent.run_id, npy(labels), "labels.npy", client="studio", edit_counts=EditSummary(merge=1)
    )
    assert child.edits == EditSummary(merge=1, split=0, paint=0, erase=0)
    assert child.object_count == parent.object_count - (len(over.labels) - 1)
    assert child.edit is not None and child.edit.removed_count == len(over.labels) - 1
    assert app.get_run(parent.run_id).model_dump(mode="json") == before  # parent unchanged
    edge = next(e for e in app.lineage(child.run_id).edges if e.child == child.run_id)
    assert (edge.parent, edge.edit_source, edge.change) == (parent.run_id, "manual-edit", "manual-edit 1 merge")
    rows = app.measurements(child.run_id, filter=f"label == {keep}", limit=5)
    assert rows.matched == 1
    area = rows.rows[0][rows.columns.index("area_px")]
    assert area == int(np.count_nonzero(labels == keep))

    with pytest.raises(ValidationError):
        RunManifest.model_validate({**parent.model_dump(mode="json", by_alias=True), "edits": {"merge": 1}})


def test_rest_import_with_edits_query_and_bad_edits(make_app, bia_settings: Settings) -> None:
    app = make_app()
    parent = segment(app, baseline(5))
    labels = np.load(io.BytesIO(app.labels_npy(parent.run_id)), allow_pickle=False).copy()
    labels[labels == 1] = 0
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web"})
    with TestClient(create_api(app, settings, mount_mcp=False), base_url=BASE) as client:
        bad = client.post(
            f"/api/runs/{parent.run_id}/import-labels",
            params={"filename": "labels.npy", "edits": '{"merge": -1}'},
            content=npy(labels),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert bad.status_code in (400, 422), bad.text
        assert bad.json()["field"] == "edits"
        ok = client.post(
            f"/api/runs/{parent.run_id}/import-labels",
            params={"filename": "labels.npy", "edits": json.dumps({"erase": 1})},
            content=npy(labels),
            headers={"Content-Type": "application/octet-stream", "X-BIA-Client": "studio"},
        )
        assert ok.status_code == 201, ok.text
        assert ok.json()["edits"] == {"merge": 0, "split": 0, "paint": 0, "erase": 1}
        objects = client.get("/api/runs/compare/objects", params={"a": parent.run_id, "b": ok.json()["run_id"]})
        assert objects.status_code == 200 and objects.json()["removed"] == [1]
        thumb = client.get(f"/api/runs/{parent.run_id}/qc/0/thumbnail")
        assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/png"
        assert client.get(f"/api/runs/{parent.run_id}/labels.npy").content[:6] == b"\x93NUMPY"


# --------------------------------------------------------------------------- diameter: range and estimate


def test_diameter_zero_is_rejected_with_the_range_over_rest_and_mcp(make_app, bia_settings: Settings) -> None:
    app = make_app()
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web"})
    with TestClient(create_api(app, settings, mount_mcp=False), base_url=BASE) as client:
        response = client.post("/api/segment", json={"ref": F2_REF, "params": {"engine": "baseline", "diameter_px": 0}})
        body = response.json()
        assert response.status_code in (400, 422)
        assert (body["code"], body["field"]) == ("INVALID_ARGUMENT", "params.diameter_px")
        assert body["message"] == "Invalid diameter_px: must be between 3 and 300 px, got 0."
        rest_body = body
        limits = client.get("/api/segment/params").json()
        assert limits["ranges"]["diameter_px"] == {
            "min": DIAMETER_MIN_PX,
            "max": DIAMETER_MAX_PX,
            "exclusive_min": False,
            "exclusive_max": False,
        }
        assert limits["ranges"]["cellprob_threshold"]["min"] == -6 and limits["ranges"]["flow_threshold"]["max"] == 3
        assert limits["max_edit_side_px"] == 4096
    with pytest.raises(ValidationError) as caught:
        SegmentArgs(ref=F2_REF, diameter_px=0)
    mcp = _invalid_argument(caught.value)
    assert (mcp.code, mcp.field) == (ErrorCode.INVALID_ARGUMENT, "diameter_px")
    assert mcp.message == rest_body["message"]  # one rejection, whichever adapter receives it
    assert mcp.recovery == rest_body["recovery"]
    for value in (float("nan"), 2.99, 300.5):
        with pytest.raises(ValidationError):
            SegmentationParams(diameter_px=value)


def test_estimate_diameter_without_cellpose_uses_otsu_components(make_app, f2_arrays) -> None:
    app = make_app(engines={"baseline": BaselineEngine()})
    estimate = app.estimate_diameter(DiameterRequest(ref=F2_REF))
    _, truth = f2_arrays
    areas = np.bincount(truth.ravel())[1:]
    expected = float(np.median(2 * np.sqrt(areas / math.pi)))
    assert estimate.method == "otsu-components"
    assert abs(estimate.diameter_px - expected) <= 0.25 * expected, (estimate.diameter_px, expected)
    assert estimate.diameter_um == pytest.approx(estimate.diameter_px * 0.5, rel=1e-3)
    assert DIAMETER_MIN_PX <= estimate.suggested_px <= DIAMETER_MAX_PX
    assert estimate.objects is not None and estimate.objects > 20
