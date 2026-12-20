"""Evaluation metrics, ground-truth sets, evaluation reports, run comparison and lineage (task_0005)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from conftest import InMemoryCatalog, InMemorySource
from PIL import Image

from bioimage_agent import evaluation, groundtruth
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import IOU_THRESHOLDS, EvalReport, EvaluateRequest, FrozenGate, SegmentRequest
from bioimage_agent.settings import Settings

# --------------------------------------------------------------------------- metrics


def _disk(shape: tuple[int, int], cy: int, cx: int, r: int) -> np.ndarray:
    yy, xx = np.ogrid[: shape[0], : shape[1]]
    return (yy - cy) ** 2 + (xx - cx) ** 2 <= r * r


def _labels(*masks: np.ndarray) -> np.ndarray:
    out = np.zeros(masks[0].shape, dtype=np.int32)
    for index, mask in enumerate(masks, start=1):
        out[mask] = index
    return out


def test_identical_labels_score_one_at_every_threshold() -> None:
    shape = (64, 64)
    gt = _labels(_disk(shape, 16, 16, 8), _disk(shape, 40, 40, 10))
    score = evaluation.score_image(gt, gt.copy())
    assert (score.gt_objects, score.pred_objects) == (2, 2)
    for threshold, counts in zip(IOU_THRESHOLDS, score.counts, strict=True):
        point = evaluation.metrics(threshold, counts)
        assert (point.tp, point.fp, point.fn) == (2, 0, 0)
        assert point.f1 == point.ap == point.precision == point.recall == 1.0
    assert evaluation.mean_iou(score.counts[0]) == 1.0


def test_split_object_counts_two_false_positives_and_one_false_negative() -> None:
    shape = (40, 40)
    whole = np.zeros(shape, dtype=bool)
    whole[10:30, 10:30] = True
    left, right = whole.copy(), whole.copy()
    left[:, 20:] = False
    right[:, :20] = False
    score = evaluation.score_image(_labels(whole), _labels(left, right))
    first = evaluation.metrics(0.5, score.counts[0])
    # Each half covers exactly half of the object: IoU 0.5 matches one half, the other stays unmatched.
    assert (first.tp, first.fp, first.fn) == (1, 1, 0)
    strict = evaluation.metrics(0.55, score.counts[1])
    assert (strict.tp, strict.fp, strict.fn) == (0, 2, 1)
    assert strict.f1 == 0.0 and strict.ap == 0.0


def test_metric_formulas_and_empty_denominators() -> None:
    point = evaluation.metrics(0.5, evaluation.Counts(tp=8, fp=2, fn=4))
    assert point.precision == pytest.approx(0.8)
    assert point.recall == pytest.approx(8 / 12)
    assert point.f1 == pytest.approx(16 / 22)
    assert point.ap == pytest.approx(8 / 14)
    empty = evaluation.metrics(0.5, evaluation.Counts(0, 0, 0))
    assert empty.precision is empty.recall is empty.f1 is empty.ap is None


def test_matching_is_one_to_one_on_ties() -> None:
    # Two predictions overlap the same ground-truth object with IoU exactly 0.5: only one may match.
    gt = np.zeros((10, 20), dtype=np.int32)
    gt[:, 5:15] = 1
    pred = np.zeros_like(gt)
    pred[:, 0:10] = 1
    pred2 = np.zeros_like(gt)
    pred2[:, 10:20] = 1
    ov = evaluation.overlaps(gt, pred + 2 * pred2)
    assert (ov.gt_ids.tolist(), ov.pred_ids.tolist()) == ([1], [1, 2])
    assert (ov.rows.tolist(), ov.cols.tolist()) == ([0, 0], [0, 1])
    assert ov.iou.tolist() == [pytest.approx(1 / 3), pytest.approx(1 / 3)]
    square = np.zeros((10, 10), dtype=np.int32)
    square[:, :] = 1
    half = np.zeros_like(square)
    half[:, :5] = 1
    other = np.zeros_like(square)
    other[:, 5:] = 2
    pairs = evaluation.match(evaluation.overlaps(square, half + other), 0.5)
    assert len(pairs) == 1 and pairs[0][2] == pytest.approx(0.5)


def test_matching_agrees_with_dense_hungarian_on_random_labels() -> None:
    from scipy.optimize import linear_sum_assignment

    rng = np.random.default_rng(5)
    for _ in range(60):
        shape = (24, 24)
        gt = rng.integers(0, 6, size=shape // np.array([4, 4])).repeat(4, 0).repeat(4, 1).astype(np.int32)
        pred = np.roll(gt, int(rng.integers(-2, 3)), axis=int(rng.integers(0, 2)))
        pred = np.where(rng.random(shape) < 0.1, rng.integers(0, 8, size=shape), pred).astype(np.int32)
        ov = evaluation.overlaps(gt, pred)
        dense = np.zeros((len(ov.gt_ids), len(ov.pred_ids)))
        dense[ov.rows, ov.cols] = ov.iou
        for threshold in (0.5, 0.75):
            candidate = np.where(dense >= threshold, dense, 0.0)
            r, c = linear_sum_assignment(candidate, maximize=True)
            expected = [(int(i), int(j)) for i, j in zip(r, c, strict=True) if candidate[i, j] >= threshold]
            got = evaluation.match(ov, threshold)
            assert len(got) == len(expected)
            assert sum(x for _, _, x in got) == pytest.approx(
                candidate[tuple(np.array(expected).T)].sum() if expected else 0
            )


def test_matching_ten_thousand_objects_stays_small() -> None:
    import time
    import tracemalloc

    # 100 × 100 grid of 8 × 8 squares (10 000 objects); the prediction is shifted by one pixel.
    cell = np.arange(1, 10_001, dtype=np.int32).reshape(100, 100)
    gt = np.zeros((1000, 1000), dtype=np.int32)
    gt.reshape(100, 10, 100, 10)[:, 1:9, :, 1:9] = cell[:, None, :, None]
    pred = np.roll(gt, 1, axis=1)
    tracemalloc.start()
    start = time.perf_counter()
    try:
        stats = evaluation.match_stats(gt, pred)
        score = evaluation.score_image(gt, pred)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert (stats.matched, stats.only_a, stats.only_b) == (10_000, 0, 0)
    assert stats.mean_iou == pytest.approx(56 / 72)  # 8×7 overlap over 8×9 union
    assert score.counts[0].tp == 10_000 and score.counts[-1].tp == 0
    assert peak < 200 * 2**20  # the dense n_gt × n_pred table alone would take 800 MB
    assert time.perf_counter() - start < 60


def test_shape_mismatch_is_an_invalid_argument() -> None:
    with pytest.raises(BiaError) as info:
        evaluation.overlaps(np.zeros((4, 4), np.int32), np.zeros((4, 5), np.int32))
    assert info.value.code is ErrorCode.INVALID_ARGUMENT


def test_area_comparison_wasserstein_and_histogram() -> None:
    a = np.array([10.0, 20.0, 30.0, 40.0])
    same = evaluation.area_comparison(a, a.copy(), "px")
    assert same.wasserstein == 0.0
    shifted = evaluation.area_comparison(a, a + 5.0, "µm²")
    assert shifted.wasserstein == pytest.approx(5.0)
    assert sum(shifted.counts_a) == sum(shifted.counts_b) == 4
    assert len(shifted.bin_edges) == len(shifted.counts_a) + 1
    assert shifted.a.mean == 25.0 and shifted.b.median == 30.0
    assert evaluation.area_comparison(np.array([]), a, "px").wasserstein is None


def test_match_stats_between_runs() -> None:
    shape = (64, 64)
    a = _labels(_disk(shape, 16, 16, 8), _disk(shape, 40, 40, 10))
    b = _labels(_disk(shape, 16, 17, 8), _disk(shape, 50, 12, 6))
    stats = evaluation.match_stats(a, b)
    assert (stats.matched, stats.only_a, stats.only_b) == (1, 1, 1)
    assert stats.mean_iou is not None and 0.5 < stats.mean_iou < 1.0


def test_error_overlay_colours_tp_fp_fn() -> None:
    shape = (48, 48)
    gt = _labels(_disk(shape, 12, 12, 6), _disk(shape, 34, 34, 6))
    pred = _labels(_disk(shape, 12, 12, 6), _disk(shape, 12, 36, 5))
    score = evaluation.score_image(gt, pred)
    png = evaluation.error_overlay(np.zeros(shape, np.uint16), gt, pred, score.matched_gt, score.matched_pred)
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)
    assert tuple(rgb[12, 12]) != (0, 0, 0) and rgb[12, 12, 1] > rgb[12, 12, 0]  # TP interior: green tint
    assert tuple(rgb[12, 36]) == tuple(int(0.45 * c) for c in evaluation.FP_COLOR)  # FP interior: magenta
    assert tuple(rgb[34, 34]) == tuple(int(0.45 * c) for c in evaluation.FN_COLOR)  # FN interior: amber
    assert tuple(rgb[0, 0]) == (0, 0, 0)


# --------------------------------------------------------------------------- ground-truth sets


def test_f3_pin_file_is_complete() -> None:
    gt = groundtruth.load_set("f3")
    assert gt.id == "f3" and "CC0" in gt.licence
    assert len(gt.items) == 10 and len({i.name for i in gt.items}) == 10
    for item in gt.items:
        assert len(item.image_sha256) == len(item.mask_sha256) == 64
        assert item.image_member == f"images/{item.name}.tif" and item.mask_member == f"masks/{item.name}.png"
        assert gt.ref(item) == f"file:f3/images/{item.name}.tif"
    assert gt.image_archive.startswith("https://data.broadinstitute.org/") and gt.mask_archive.endswith("masks.zip")
    with pytest.raises(BiaError) as info:
        groundtruth.load_set("nope")
    assert info.value.field == "ground_truth"


def test_read_mask_separates_touching_nuclei_by_value(tmp_path: Path) -> None:
    red = np.zeros((10, 12), dtype=np.uint8)
    red[2:6, 2:6] = 1
    red[2:6, 6:9] = 2  # touches the first object, different value
    red[8:10, 0:2] = 1  # same value, not connected
    rgba = np.zeros((10, 12, 4), dtype=np.uint8)
    rgba[..., 0] = red
    rgba[..., 3] = 255
    path = tmp_path / "mask.png"
    Image.fromarray(rgba, mode="RGBA").save(path)
    labels = groundtruth.read_mask(path)
    assert labels.dtype == np.int32 and labels.max() == 3
    assert labels[3, 3] != labels[3, 7] and labels[3, 3] != labels[9, 0]


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in members.items():
            bundle.writestr(name, data)
    return buffer.getvalue()


def _range_transport(files: dict[str, bytes], log: list[str]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        data = files[str(request.url)]
        headers = {"content-length": str(len(data)), "accept-ranges": "bytes"}
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        spec = request.headers["range"].removeprefix("bytes=")
        start, end = (int(v) for v in spec.split("-"))
        log.append(spec)
        chunk = data[start : end + 1]
        return httpx.Response(206, content=chunk, headers={"content-range": f"bytes {start}-{end}/{len(data)}"})

    return httpx.MockTransport(handler)


def _tiny_set(images: dict[str, bytes], masks: dict[str, bytes]) -> groundtruth.GroundTruthSet:
    items = tuple(
        groundtruth.GroundTruthItem(
            name=name,
            image_member=f"images/{name}.tif",
            image_bytes=len(images[name]),
            image_sha256=hashlib.sha256(images[name]).hexdigest(),
            mask_member=f"masks/{name}.png",
            mask_bytes=len(masks[name]),
            mask_sha256=hashlib.sha256(masks[name]).hexdigest(),
        )
        for name in images
    )
    return replace(
        groundtruth.load_set("f3"),
        id="t3",
        directory="t3",
        image_archive="https://pinned.example/images.zip",
        mask_archive="https://pinned.example/masks.zip",
        items=items,
    )


def test_fetch_reads_pinned_members_by_range_and_verifies_hashes(
    bia_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    images = {"a": b"image-a" * 1000, "b": b"image-b" * 900}
    masks = {"a": b"mask-a" * 50, "b": b"mask-b" * 40}
    gt = _tiny_set(images, masks)
    archives = {
        gt.image_archive: _zip_bytes({f"images/{k}.tif": v for k, v in images.items()} | {"images/other.tif": b"x"}),
        gt.mask_archive: _zip_bytes({f"masks/{k}.png": v for k, v in masks.items()}),
    }
    log: list[str] = []
    real_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real_client(transport=_range_transport(archives, log), timeout=kw.get("timeout"))
    )
    online = bia_settings.model_copy(update={"offline": False})
    progress: list[str] = []
    info = groundtruth.fetch(gt, online, progress.append)
    assert info.ready and info.present == 2 and log
    root = online.resolved_data_root / "t3"
    assert (root / "images" / "a.tif").read_bytes() == images["a"]
    assert (root / "ground_truth" / "b.png").read_bytes() == masks["b"]
    assert groundtruth.verify_item(gt, gt.items[0], online)[0] == root / "images" / "a.tif"
    # A second fetch downloads nothing.
    log.clear()
    assert groundtruth.fetch(gt, online).ready and log == []
    # A tampered upstream file is rejected and nothing is written for it.
    (root / "images" / "a.tif").unlink()
    tampered = replace(gt, items=(replace(gt.items[0], image_sha256="0" * 64), gt.items[1]))
    with pytest.raises(BiaError) as bad:
        groundtruth.fetch(tampered, online)
    assert bad.value.code is ErrorCode.SOURCE_INVALID
    assert not (root / "images" / "a.tif").exists()
    assert not [p for p in (root / "images").iterdir() if p.name.endswith(".part")]
    # A changed local file fails verification on use.
    (root / "ground_truth" / "b.png").write_bytes(b"changed")
    with pytest.raises(BiaError) as changed:
        groundtruth.verify_item(gt, gt.items[1], online)
    assert changed.value.code is ErrorCode.SOURCE_INVALID and "fetch t3" in (changed.value.recovery or "")


def test_fetch_offline_is_unreachable(bia_settings: Settings) -> None:
    with pytest.raises(BiaError) as info:
        groundtruth.fetch(groundtruth.load_set("f3"), bia_settings)
    assert info.value.code is ErrorCode.SOURCE_UNREACHABLE


# --------------------------------------------------------------------------- App: evaluation, comparison, lineage

T3_NAMES = ("img_a", "img_b")


@pytest.fixture
def t3_ground_truth(
    catalog: InMemoryCatalog,
    bia_settings: Settings,
    f2_arrays: tuple[np.ndarray, np.ndarray],
    monkeypatch: pytest.MonkeyPatch,
) -> groundtruth.GroundTruthSet:
    """A two-image ground-truth set "t3" built from F2 (image in the catalog, mask on disk)."""
    image, labels = f2_arrays
    root = bia_settings.resolved_data_root / "t3"
    (root / "images").mkdir(parents=True)
    (root / "ground_truth").mkdir(parents=True)
    images: dict[str, bytes] = {}
    masks: dict[str, bytes] = {}
    for name in T3_NAMES:
        # F2 nuclei are separated by background, so one red value decodes into the same instances.
        rgba = np.zeros((*labels.shape, 4), dtype=np.uint8)
        rgba[..., 0] = (labels > 0).astype(np.uint8)
        rgba[..., 3] = 255
        buffer = io.BytesIO()
        Image.fromarray(rgba, mode="RGBA").save(buffer, format="PNG")
        masks[name] = buffer.getvalue()
        images[name] = f"tiff stand-in {name}".encode()
        (root / "images" / f"{name}.tif").write_bytes(images[name])
        (root / "ground_truth" / f"{name}.png").write_bytes(masks[name])
    gt = _tiny_set(images, masks)
    for item in gt.items:
        catalog.add(InMemorySource(gt.ref(item), image, pixel_size=None, name=item.name))
    monkeypatch.setitem(groundtruth.GROUND_TRUTH_SETS, "t3", "unused")
    original = groundtruth.load_set
    monkeypatch.setattr(groundtruth, "load_set", lambda set_id: gt if set_id == "t3" else original(set_id))
    return gt


@pytest.fixture
def t3_app(make_app: Callable[..., App], t3_ground_truth: groundtruth.GroundTruthSet) -> App:
    return make_app()


def _segment(app: App, request: SegmentRequest, client: str = "test") -> str:
    job = app.start_segmentation(request, client=client)
    while job.state not in ("succeeded", "failed", "cancelled"):
        job = app.job(job.job_id, "wait", 30)
    assert job.state == "succeeded", job.error
    return job.run_id


def test_evaluate_writes_report_csv_and_overlays(t3_app: App) -> None:
    assert [g.id for g in t3_app.ground_truth_sets()] == ["f3", "b20", "f4", "f3b", "f3h", "t3"]
    pending = t3_app.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"]))
    assert [(r.params.engine, r.ref) for r in pending] == [
        ("baseline", "file:t3/images/img_a.tif"),
        ("baseline", "file:t3/images/img_b.tif"),
    ]
    with pytest.raises(BiaError) as none_yet:
        t3_app.evaluate(EvaluateRequest(ground_truth="t3"))
    assert none_yet.value.field == "runs" and "--segment-missing" in (none_yet.value.recovery or "")
    run_ids = [_segment(t3_app, request) for request in pending]
    assert t3_app.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"])) == []

    report = t3_app.evaluate(EvaluateRequest(ground_truth="t3"), client="test")
    assert report.schema_ == "bia.eval/1" and report.ground_truth == "t3"
    assert [e.engine for e in report.engines] == ["baseline"]
    baseline = report.engines[0]
    assert baseline.images == 2 and sorted(baseline.runs) == sorted(run_ids)
    assert baseline.f1_at_50 is not None and baseline.f1_at_50 > 0.8  # baseline is near-exact on F2
    assert [t.iou for t in baseline.thresholds] == list(IOU_THRESHOLDS)
    assert report.gate.passed is None and report.gate.floor_f1 == baseline.f1_at_50
    assert report.tracking is None  # BIA_MLFLOW_URI unset
    names = {a.name for a in report.artifacts}
    assert "report.csv" in names and {i.overlay for i in report.images} <= names

    rows = list(csv.DictReader(io.StringIO(t3_app.evaluation_artifact_path(report.eval_id, "report.csv").read_text())))
    assert len(rows) == 10 + 2 * 10
    engine_row = next(r for r in rows if r["scope"] == "engine" and r["iou_threshold"] == "0.50")
    assert float(engine_row["f1"]) == pytest.approx(baseline.f1_at_50, abs=1e-6)
    stored = json.loads(t3_app.evaluation_artifact_path(report.eval_id, "report.json").read_text())
    assert stored["eval_id"] == report.eval_id and stored["schema"] == "bia.eval/1"
    overlay = t3_app.evaluation_artifact_path(report.eval_id, report.images[0].overlay).read_bytes()
    assert overlay.startswith(b"\x89PNG")

    listed = t3_app.list_evaluations()
    assert listed[0].eval_id == report.eval_id and listed[0].engines == {"baseline": baseline.f1_at_50}
    assert t3_app.get_evaluation(report.eval_id).engines[0].f1_at_50 == baseline.f1_at_50
    with pytest.raises(BiaError):
        t3_app.evaluation_artifact_path(report.eval_id, "../manifest.json")

    explicit = t3_app.evaluate(EvaluateRequest(ground_truth="t3", runs=[run_ids[0]]))
    assert explicit.engines[0].images == 1
    assert [(m.image, m.engine) for m in explicit.missing] == [("img_b", "baseline")]
    with pytest.raises(BiaError) as twice:
        t3_app.evaluate(EvaluateRequest(ground_truth="t3", runs=[run_ids[0], run_ids[0]]))
    assert twice.value.field == "runs"


def test_default_evaluation_takes_engine_default_runs_only(t3_app: App) -> None:
    a, b = (f"file:t3/images/{name}.tif" for name in T3_NAMES)
    parent_a = _segment(t3_app, SegmentRequest(ref=a, params={"engine": "baseline"}))
    parent_b = _segment(t3_app, SegmentRequest(ref=b, params={"engine": "baseline"}))
    child = _segment(
        t3_app, SegmentRequest(ref=a, params={"engine": "baseline", "diameter_px": 25}, parent_run=parent_a)
    )
    # A reproduction of the child has no parent but the child's changed parameters; it is the newest run of img_a.
    job = t3_app.reproduce(child, client="test")
    while job.state not in ("succeeded", "failed", "cancelled"):
        job = t3_app.job(job.job_id, "wait", 30)
    reproduction = t3_app.get_run(job.run_id)
    assert reproduction.parent_run is None and reproduction.params.diameter_px == 25

    report = t3_app.evaluate(EvaluateRequest(ground_truth="t3"))
    baseline = report.engines[0]
    assert sorted(baseline.runs) == sorted([parent_a, parent_b])
    assert baseline.params is not None and baseline.params.diameter_px is None and baseline.params.min_size_px == 15
    assert t3_app.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"])) == []

    # Explicit runs must share one parameter set per engine.
    with pytest.raises(BiaError) as mixed:
        t3_app.evaluate(EvaluateRequest(ground_truth="t3", runs=[reproduction.run_id, parent_b]))
    assert mixed.value.code is ErrorCode.INVALID_ARGUMENT and mixed.value.field == "runs"
    assert "diameter_px" in mixed.value.message
    tuned_b = _segment(t3_app, SegmentRequest(ref=b, params={"engine": "baseline", "diameter_px": 25}))
    tuned = t3_app.evaluate(EvaluateRequest(ground_truth="t3", runs=[reproduction.run_id, tuned_b]))
    assert tuned.engines[0].params is not None and tuned.engines[0].params.diameter_px == 25
    # The newer tuned run of img_b does not displace the default run either.
    assert sorted(t3_app.evaluate(EvaluateRequest(ground_truth="t3")).engines[0].runs) == sorted([parent_a, parent_b])


def test_evaluate_rejects_runs_of_other_images_and_missing_ground_truth(t3_app: App, f2_source: InMemorySource) -> None:
    other = _segment(t3_app, SegmentRequest(ref=f2_source.ref, params={"engine": "baseline"}))
    with pytest.raises(BiaError) as wrong:
        t3_app.evaluate(EvaluateRequest(ground_truth="t3", runs=[other]))
    assert wrong.value.code is ErrorCode.INVALID_ARGUMENT and wrong.value.field == "runs"
    with pytest.raises(BiaError) as absent:
        t3_app.evaluate(EvaluateRequest(ground_truth="f3"))
    assert absent.value.field == "ground_truth" and absent.value.recovery == "Run bia fixtures fetch f3."


def test_compare_lineage_and_history_for_parent_and_child(t3_app: App, f2_source: InMemorySource) -> None:
    parent = _segment(t3_app, SegmentRequest(ref=f2_source.ref, params={"engine": "baseline"}))
    child = _segment(
        t3_app,
        SegmentRequest(ref=f2_source.ref, params={"engine": "baseline", "diameter_px": 30}, parent_run=parent),
        client="mcp:other-client",
    )
    unrelated = _segment(t3_app, SegmentRequest(ref=f2_source.ref, params={"engine": "baseline", "min_size_px": 40}))

    report = t3_app.compare_runs(parent, child)
    assert report.schema_ == "bia.compare/1" and report.relation == "a-parent-of-b" and report.same_input
    a, b = t3_app.get_run(parent), t3_app.get_run(child)
    assert report.object_count_delta == (b.object_count or 0) - (a.object_count or 0)
    assert report.area is not None and report.area.unit == "µm²" and report.area.wasserstein is not None
    assert report.matching is not None and report.matching.iou_threshold == 0.5
    keys = [c.key for c in report.manifest_diff]
    assert keys[0] == "params.diameter_px" and "parent_run" in keys and "edit_source" in keys
    assert not any(k.startswith(("timings", "artifacts", "created_at", "run_id", "client")) for k in keys)
    assert t3_app.compare_runs(child, parent).relation == "b-parent-of-a"
    assert t3_app.compare_runs(parent, unrelated).relation == "unrelated"
    with pytest.raises(BiaError) as same:
        t3_app.compare_runs(parent, parent)
    assert same.value.code is ErrorCode.INVALID_ARGUMENT and same.value.field == "run_b"

    lineage = t3_app.lineage(child)
    assert lineage.roots == [parent] and [n.run_id for n in lineage.nodes] == [parent, child]
    assert len(lineage.edges) == 1 and lineage.edges[0].child == child
    # The parent's automatic diameter is shown with the value the engine used.
    change = lineage.edges[0].change
    assert change.startswith("diameter_px ") and change.split(",")[0].endswith("→30") and "—" not in change

    history = t3_app.run_history()
    assert [h.run_id for h in history][:3] == [unrelated, child, parent]
    assert history[1].params is not None and history[1].params.diameter_px == 30 and history[1].device == "cpu"
    with pytest.raises(BiaError) as missing:
        t3_app.compare_runs(parent, "run_20990101T000000Z_00000000")
    assert missing.value.code is ErrorCode.RUN_NOT_FOUND and missing.value.field == "run_b"


def test_tracking_status_disabled_without_uri(t3_app: App) -> None:
    status = t3_app.tracking_status()
    assert status.enabled is False and status.available is False and "BIA_MLFLOW_URI" in (status.reason or "")


# --------------------------------------------------------------------------- REST and CLI consumers of the same App


def test_rest_routes_for_history_compare_lineage_and_evaluations(t3_app: App, f2_source: InMemorySource) -> None:
    from fastapi.testclient import TestClient

    from bioimage_agent.api import create_api

    base = "http://127.0.0.1:8765"
    with TestClient(create_api(t3_app, t3_app.settings, mount_mcp=False), base_url=base) as client:
        sets = {g["id"]: g for g in client.get("/api/ground-truth").json()}
        assert sets["t3"]["ready"] is True and sets["f3"]["ready"] is False
        assert sets["f3"]["fetch_command"] == "bia fixtures fetch f3"

        not_ready = client.post("/api/evaluations", json={"ground_truth": "t3"}, headers={"Origin": base})
        assert not_ready.status_code == 422 and not_ready.json()["field"] == "runs"

        parent = _segment(t3_app, SegmentRequest(ref=f2_source.ref, params={"engine": "baseline"}))
        child = _segment(
            t3_app,
            SegmentRequest(ref=f2_source.ref, params={"engine": "baseline", "diameter_px": 30}, parent_run=parent),
        )
        history = client.get("/api/runs/history").json()
        assert [h["run_id"] for h in history][:2] == [child, parent]
        compared = client.get("/api/runs/compare", params={"a": parent, "b": child}).json()
        assert compared["schema"] == "bia.compare/1" and compared["relation"] == "a-parent-of-b"
        lineage = client.get(f"/api/runs/{child}/lineage").json()
        assert lineage["roots"] == [parent] and lineage["edges"][0]["child"] == child
        missing = client.get("/api/runs/compare", params={"a": parent, "b": "run_20990101T000000Z_00000000"})
        assert missing.status_code == 404 and missing.json()["code"] == "RUN_NOT_FOUND"

        for request in t3_app.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"])):
            _segment(t3_app, request)
        created = client.post(
            "/api/evaluations",
            json={"ground_truth": "t3", "engines": ["baseline"]},
            headers={"Origin": base, "X-BIA-Client": "studio"},
        )
        assert created.status_code == 201, created.text
        report = created.json()
        assert report["schema"] == "bia.eval/1" and report["client"] == "studio"
        eval_id = report["eval_id"]
        assert [e["eval_id"] for e in client.get("/api/evaluations").json()] == [eval_id]
        assert client.get(f"/api/evaluations/{eval_id}").json()["engines"] == report["engines"]
        csv_response = client.get(f"/api/evaluations/{eval_id}/artifacts/report.csv")
        assert csv_response.status_code == 200 and csv_response.headers["content-type"].startswith("text/csv")
        assert csv_response.headers["content-disposition"] == f'attachment; filename="{eval_id}_report.csv"'
        overlay = client.get(f"/api/evaluations/{eval_id}/artifacts/{report['images'][0]['overlay']}")
        assert overlay.headers["content-type"] == "image/png" and overlay.content.startswith(b"\x89PNG")
        assert client.get(f"/api/evaluations/{eval_id}/artifacts/..%2Fx").status_code in (404, 422)
        unknown = client.get("/api/evaluations/eval_20990101T000000Z_00000000")
        assert unknown.status_code == 422 and unknown.json()["field"] == "eval_id"
        assert client.get("/api/tracking").json()["enabled"] is False


def test_cli_fixtures_eval_and_compare(
    t3_app: App, f2_source: InMemorySource, bia_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import logging

    from typer.testing import CliRunner

    from bioimage_agent import cli as cli_module

    monkeypatch.setenv("BIA_HOME", str(bia_settings.home))
    monkeypatch.setenv("BIA_OFFLINE", "1")
    monkeypatch.setattr(cli_module, "_build_app", lambda settings, *, start_worker, watch_store=False: t3_app)
    monkeypatch.setattr(t3_app, "close", lambda: None)  # the fixture closes the shared App
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    runner = CliRunner()
    try:
        listed = runner.invoke(cli_module.cli, ["fixtures", "list", "--json"])
        assert listed.exit_code == 0, listed.output
        sets = {g["id"]: g for g in json.loads(listed.stdout)}
        assert sets["t3"]["ready"] is True and sets["f3"]["fetch_command"] == "bia fixtures fetch f3"

        evaluated = runner.invoke(
            cli_module.cli, ["eval", "--gt", "t3", "--engine", "baseline", "--segment-missing", "--json"]
        )
        assert evaluated.exit_code == 0, evaluated.output
        report = json.loads(evaluated.stdout)
        assert report["schema"] == "bia.eval/1" and report["engines"][0]["images"] == 2

        human = runner.invoke(cli_module.cli, ["eval", "--list"])
        assert human.exit_code == 0 and report["eval_id"] in human.stdout

        parent = report["engines"][0]["runs"][0]
        child = _segment(
            t3_app,
            SegmentRequest(
                ref=t3_app.get_run(parent).input.ref,
                params={"engine": "baseline", "diameter_px": 30},
                parent_run=parent,
            ),
        )
        compared = runner.invoke(cli_module.cli, ["compare", parent, child])
        assert compared.exit_code == 0, compared.output
        assert "a-parent-of-b" in compared.stdout and "Wasserstein distance" in compared.stdout
        assert "params.diameter_px" in compared.stdout

        absent = runner.invoke(cli_module.cli, ["eval", "--gt", "f3", "--json"])
        assert absent.exit_code != 0 and "bia fixtures fetch f3" in absent.stdout + absent.stderr
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)


# --------------------------------------------------------------------------- MLflow tracking (optional extra)


def test_mlflow_tracking_logs_runs_and_evaluations(
    make_app: Callable[..., App], t3_ground_truth: groundtruth.GroundTruthSet, bia_settings: Settings, tmp_path: Path
) -> None:
    pytest.importorskip("mlflow")
    from mlflow.tracking import MlflowClient

    from bioimage_agent.tracking import MlflowTracker

    uri = f"sqlite:///{(tmp_path / 'mlflow' / 'mlflow.db').as_posix()}"
    (tmp_path / "mlflow").mkdir()
    settings = bia_settings.model_copy(update={"mlflow_uri": uri})
    tracker = MlflowTracker(uri, ui_url="http://127.0.0.1:5000")
    app = make_app(settings=settings, tracker=tracker)
    run_ids = [
        _segment(app, request)
        for request in app.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"]))
    ]
    report = app.evaluate(EvaluateRequest(ground_truth="t3"))
    assert report.tracking is not None and report.tracking.logged, report.tracking

    status = app.tracking_status()
    assert status.enabled and status.available and status.experiment == "bioimage-agent"
    assert status.ui_url == (
        f"http://127.0.0.1:5000/#/experiments/{status.experiment_id}/runs?workflowType=machine_learning"
    )
    by_kind = {(r.kind, r.run_id) for r in status.runs}
    assert {("run", run_id) for run_id in run_ids} <= by_kind and ("evaluation", None) in by_kind
    logged = next(r for r in status.runs if r.run_id == run_ids[0])
    assert logged.engine == "baseline" and logged.params["params.engine"] == "baseline"
    assert logged.metrics["f1_iou50"] == pytest.approx(
        next(i.f1_at_50 for i in report.images if i.run_id == run_ids[0])
    )
    assert "object_count" in logged.metrics
    aggregate = next(r for r in status.runs if r.kind == "evaluation")
    assert aggregate.name == report.eval_id
    assert aggregate.metrics["baseline.f1_iou50"] == pytest.approx(report.engines[0].f1_at_50)

    client = MlflowClient(tracking_uri=uri)
    files = {f.path for f in client.list_artifacts(logged.mlflow_run_id)}
    assert {"overlay.png", "manifest.json", "evaluation"} <= files
    assert any(
        f.path.startswith("evaluation/overlay_") for f in client.list_artifacts(logged.mlflow_run_id, "evaluation")
    )
    assert {"report.csv", "report.json"} <= {f.path for f in client.list_artifacts(aggregate.mlflow_run_id)}
    assert (tmp_path / "mlflow" / "mlartifacts").is_dir()


def test_mlflow_unusable_store_reports_the_reason(tmp_path: Path) -> None:
    pytest.importorskip("mlflow")
    from bioimage_agent.tracking import MlflowTracker

    tracker = MlflowTracker((tmp_path / "store").as_uri())  # MLflow 3.18 refuses the legacy file store
    try:
        status = tracker.status(5)
        assert status.enabled and not status.available and status.reason
    finally:
        tracker.close()
    assert tracker.status(5).available is False  # closed: no work is queued


def test_mlflow_backlog_interleaves_with_status_and_evaluations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import threading
    import time

    from bioimage_agent import tracking

    tracker = tracking.MlflowTracker("sqlite:///unused.db")
    order: list[str] = []
    tracker._experiment_id = "1"
    monkeypatch.setattr(tracker, "_connect", lambda: (None, "1"))
    monkeypatch.setattr(tracker, "_logged_run_ids", lambda client, experiment_id: set())
    monkeypatch.setattr(
        tracker, "_log_run", lambda manifest, run_dir: (order.append(manifest.run_id), time.sleep(0.01))
    )
    monkeypatch.setattr(tracker, "_recent", lambda limit: order.append("status") or [])
    backlog = [(SimpleNamespace(run_id=f"run_{i}"), tmp_path) for i in range(3 * tracking.SYNC_BATCH + 5)]
    try:
        tracker.sync(lambda: backlog)  # type: ignore[arg-type,return-value]
        assert tracker.status(5).available
        # The read waited for one batch, not for the whole backlog.
        assert order.index("status") <= tracking.SYNC_BATCH
    finally:
        tracker.close()
    assert [m for m in order if m != "status"] == [m.run_id for m, _ in backlog]  # close flushed every batch

    # An evaluation that MLflow does not take in time is withdrawn, not logged behind the report's back.
    gate = threading.Event()
    slow = tracking.MlflowTracker("sqlite:///unused.db")
    logged: list[str] = []
    monkeypatch.setattr(tracking, "FLUSH_TIMEOUT_S", 0.2)
    monkeypatch.setattr(slow, "_log_evaluation", lambda report, eval_dir: logged.append(report.eval_id) or "m1")
    try:
        slow._submit(gate.wait, 10)
        record = slow.log_evaluation(_stub_report(), tmp_path)
        assert record.logged is False and "not logged" in (record.error or "")
    finally:
        gate.set()
        slow.close()
    assert logged == []


def _stub_report() -> EvalReport:
    return EvalReport(
        eval_id="eval_20261210T000000Z_00000000",
        created_at=datetime.now(UTC),
        ground_truth="t3",
        ground_truth_name="t3",
        licence="CC0",
        matching=evaluation.MATCHING_RULES,
        thresholds=list(IOU_THRESHOLDS),
        engines=[],
        images=[],
        gate=FrozenGate(rule="", floor_engine="baseline", candidate_engine="cellpose"),
    )


def test_mlflow_reconciles_runs_a_killed_process_did_not_log(
    make_app: Callable[..., App], t3_ground_truth: groundtruth.GroundTruthSet, bia_settings: Settings, tmp_path: Path
) -> None:
    pytest.importorskip("mlflow")
    from bioimage_agent.tracking import MlflowTracker

    # Runs finished while no tracker flushed (as when a stdio MCP server is killed with its queue pending).
    first = make_app()
    run_ids = [
        _segment(first, request)
        for request in first.missing_segmentations(EvaluateRequest(ground_truth="t3", engines=["baseline"]))
    ]
    first.close()

    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    settings = bia_settings.model_copy(update={"mlflow_uri": uri})
    server = make_app(settings=settings, tracker=MlflowTracker(uri), watch_store=True)
    logged = [r.run_id for r in server.tracking_status().runs if r.kind == "run"]
    assert sorted(logged) == sorted(run_ids)
    server.close()

    again = make_app(settings=settings, tracker=MlflowTracker(uri), watch_store=True)
    assert sorted(r.run_id for r in again.tracking_status().runs if r.kind == "run") == sorted(run_ids)  # no duplicates
