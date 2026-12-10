"""Engines on fixture F2: baseline accuracy and determinism, Cellpose and the bioimage.io model on CPU,
weight pins, tampered caches and the model self-test."""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import numpy as np
import pytest
from skimage.draw import disk

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.ports import CancelToken, SegmentationEngine
from bioimage_agent.domain.types import SegmentationParams, TileProgress
from bioimage_agent.engines import BaselineEngine, BioimageioEngine, CellposeEngine, create_engines
from bioimage_agent.engines import bioimageio as bioimageio_module
from bioimage_agent.engines._common import download_pinned
from bioimage_agent.engines.baseline import min_distance_for
from bioimage_agent.engines.bioimageio import AFFABLE_SHARK, Postprocessing, seeded_watershed
from bioimage_agent.engines.cellpose import (
    NUCLEI_DIAM_MEAN,
    NUCLEI_SIZE_MODEL,
    NUCLEI_WEIGHTS,
    WEIGHT_FILES,
    size_estimate_region,
    tile_grid,
    torch_threads,
)
from bioimage_agent.fixtures import synthetic_nuclei
from bioimage_agent.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]


def _normalise(image: np.ndarray, low: float = 1.0, high: float = 99.8) -> np.ndarray:
    p_low, p_high = np.percentile(image, [low, high])
    return ((image.astype(np.float32) - p_low) / (p_high - p_low)).astype(np.float32)


def _no_progress(_: float) -> None:
    return None


@pytest.fixture(scope="module")
def f2() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    image, truth = synthetic_nuclei()
    return image, truth, _normalise(image)


# --------------------------------------------------------------------------- fixture F2


def test_f2_is_deterministic_with_exact_ground_truth(f2):
    image, truth, _ = f2
    again_image, again_truth = synthetic_nuclei()
    assert np.array_equal(image, again_image) and np.array_equal(truth, again_truth)
    assert image.dtype == np.uint16 and truth.dtype == np.uint16 and image.shape == (256, 256)
    count = int(truth.max())
    assert 25 <= count <= 40
    assert np.array_equal(np.unique(truth), np.arange(count + 1))  # sequential labels
    assert not np.array_equal(synthetic_nuclei(seed=8)[1], truth)


# --------------------------------------------------------------------------- composition


def test_create_engines_keeps_torch_unloaded(tmp_path):
    script = textwrap.dedent(
        f"""
        import sys
        from bioimage_agent.engines import create_engines
        from bioimage_agent.settings import Settings
        engines = create_engines(Settings(home={str(tmp_path)!r}))
        assert list(engines) == ["cellpose", "bioimageio", "baseline"], engines
        for engine in engines.values():
            engine.describe()
        heavy = ("torch", "cellpose", "bioimageio.core", "bioimageio.spec", "xarray", "dask")
        loaded = sorted(m for m in heavy if m in sys.modules)
        assert not loaded, loaded
        """
    )
    subprocess.run([sys.executable, "-B", "-c", script], check=True, timeout=120)


def test_engines_implement_the_port(tmp_path):
    engines = create_engines(Settings(home=tmp_path))
    for name, engine in engines.items():
        assert isinstance(engine, SegmentationEngine)
        assert engine.name == name
        assert engine.describe().name == name


# --------------------------------------------------------------------------- baseline


def test_baseline_counts_f2_nuclei_and_is_deterministic(f2):
    _, truth, plane = f2
    engine = BaselineEngine()
    params = SegmentationParams(engine="baseline")
    first = engine.segment(plane, params, CancelToken(), _no_progress)
    second = engine.segment(plane, params, CancelToken(), _no_progress)

    expected = int(truth.max())
    found = int(first.labels.max())
    assert abs(found - expected) <= 0.2 * expected, (found, expected)
    assert np.array_equal(first.labels, second.labels)
    assert first.labels.dtype == np.uint32 and first.labels.shape == plane.shape
    assert np.array_equal(np.unique(first.labels), np.arange(found + 1))
    assert first.model_id == "otsu-watershed" and first.device == "cpu" and first.model_sha256 is None
    assert first.effective_params["min_distance_px"] == 8
    assert first.effective_params["diameter_source"] == "default"


def test_baseline_splits_touching_nuclei():
    plane = np.zeros((80, 80), dtype=np.float32)
    plane[disk((40, 28), 10)] = 1.0
    plane[disk((40, 46), 10)] = 1.0  # centres 18 px apart: the disks overlap
    out = BaselineEngine().segment(
        plane, SegmentationParams(engine="baseline", diameter_px=20), CancelToken(), _no_progress
    )
    assert int(out.labels.max()) == 2


def test_baseline_removes_small_objects_and_handles_constant_planes():
    plane = np.zeros((60, 60), dtype=np.float32)
    plane[disk((20, 20), 8)] = 1.0
    plane[28:30, 50:52] = 1.0  # 4 px speck
    out = BaselineEngine().segment(
        plane, SegmentationParams(engine="baseline", min_size_px=15), CancelToken(), _no_progress
    )
    assert int(out.labels.max()) == 1 and out.labels[29, 51] == 0

    flat = BaselineEngine().segment(
        np.full((32, 32), 0.5, dtype=np.float32), SegmentationParams(engine="baseline"), CancelToken(), _no_progress
    )
    assert not flat.labels.any()


def test_size_estimate_region_is_central_and_bounded():
    assert size_estimate_region((256, 300)) == (0, 0, 256, 300)
    assert size_estimate_region((4096, 1000)) == (1792, 244, 2304, 756)


def test_min_distance_formula():
    assert min_distance_for(None) == 8
    assert min_distance_for(30) == 15
    assert min_distance_for(3) == 1


@pytest.mark.parametrize(
    ("plane", "params", "field"),
    [
        (np.full((8, 8), np.nan, dtype=np.float32), SegmentationParams(engine="baseline"), "image"),
        (np.zeros((2, 8, 8), dtype=np.float32), SegmentationParams(engine="baseline"), "image"),
        (np.zeros((8, 8), dtype=np.float32), SegmentationParams(engine="baseline", model="other"), "params.model"),
    ],
)
def test_baseline_rejects_invalid_input(plane, params, field):
    with pytest.raises(BiaError) as err:
        BaselineEngine().segment(plane, params, CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT
    assert err.value.field == field


def test_baseline_honours_cancellation(f2):
    token = CancelToken()
    token.cancel()
    with pytest.raises(BiaError) as err:
        BaselineEngine().segment(f2[2], SegmentationParams(engine="baseline"), token, _no_progress)
    assert err.value.code is ErrorCode.CANCELLED


# --------------------------------------------------------------------------- Cellpose weights (no network)


def test_cellpose_offline_without_weights_is_unavailable(tmp_path, f2):
    engine = CellposeEngine(Settings(home=tmp_path, offline=True), model_dir=tmp_path / "models")
    descriptor = engine.describe()
    assert descriptor.available is False and descriptor.weights_cached is False
    assert descriptor.reason
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE


def test_cellpose_describe_ignores_a_torch_module_still_being_imported(tmp_path, monkeypatch):
    import importlib.util
    import types

    import bioimage_agent.engines.cellpose as cellpose_engine

    # What sys.modules holds while another thread is still executing torch/__init__.py:
    # a module with its spec set but without its attributes (no `cuda` yet).
    partial = types.ModuleType("torch")
    partial.__spec__ = importlib.util.find_spec("torch")
    monkeypatch.setattr(cellpose_engine, "_TORCH", None)
    monkeypatch.setitem(sys.modules, "torch", partial)
    descriptor = CellposeEngine(Settings(home=tmp_path), model_dir=tmp_path / "models").describe()
    assert descriptor.devices == ["cpu"]


def test_cellpose_failed_download_is_unavailable_and_leaves_no_partial_file(tmp_path, f2):
    models = tmp_path / "models"
    engine = CellposeEngine(Settings(home=tmp_path), model_dir=models, weights_url="https://127.0.0.1:9/models")
    assert engine.describe().available is True  # online: weights would download on first use
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert "127.0.0.1" in err.value.message
    assert list(models.iterdir()) == []


def test_cellpose_cached_weights_must_match_the_pin(tmp_path, f2):
    models = tmp_path / "models"
    models.mkdir()
    for weight in WEIGHT_FILES:
        (models / weight.name).write_bytes(b"not the pinned weights")
    engine = CellposeEngine(Settings(home=tmp_path, offline=True), model_dir=models)
    assert engine.describe().weights_cached is True
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_INVALID
    assert "Delete" in (err.value.recovery or "")


def test_cellpose_rejects_other_models(tmp_path, f2):
    engine = CellposeEngine(Settings(home=tmp_path, offline=True), model_dir=tmp_path)
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(model="cyto3"), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT
    assert err.value.field == "params.model"


# --------------------------------------------------------------------------- Cellpose inference (real weights)


@pytest.fixture(scope="module")
def cellpose_engine(tmp_path_factory) -> CellposeEngine:
    """Engine on Cellpose's default model directory; downloads the pinned weights once."""
    home = tmp_path_factory.mktemp("bia-home")
    engine = CellposeEngine(Settings(home=home))
    try:
        engine.ensure_weights()
    except BiaError as exc:
        if exc.code is ErrorCode.MODEL_UNAVAILABLE and "Could not download" in exc.message:
            pytest.skip(f"Cellpose weights host unreachable: {exc.message}")
        raise
    return engine


def test_cellpose_f2_on_cpu_is_deterministic(cellpose_engine, f2):
    _, truth, plane = f2
    params = SegmentationParams(device="cpu")
    progress: list[float] = []
    first = cellpose_engine.segment(plane, params, CancelToken(), progress.append)
    second = cellpose_engine.segment(plane, params, CancelToken(), _no_progress)

    assert np.array_equal(first.labels, second.labels)
    assert first.labels.dtype == np.uint32 and first.labels.shape == plane.shape
    expected = int(truth.max())
    found = len(np.unique(first.labels)) - 1
    assert abs(found - expected) <= 0.2 * expected, (found, expected)

    assert first.device == "cpu" and first.model_id == "nuclei"
    assert first.model_sha256 == NUCLEI_WEIGHTS.sha256
    effective = first.effective_params
    assert effective["diameter_source"] == "size_model"
    assert effective["diameter_estimate_region"] == [0, 0, 256, 256]  # F2 fits the estimate window
    assert effective["diameter_px"] == second.effective_params["diameter_px"] > 0
    assert effective["normalize"] is False and effective["channels"] == [0, 0]
    assert effective["torch_threads"] == torch_threads()
    assert effective["size_model_sha256"] == NUCLEI_SIZE_MODEL.sha256
    assert "device_fallback" not in effective
    assert progress[0] == 0.0 and progress[-1] == 1.0 and progress == sorted(progress)
    assert cellpose_engine.describe().weights_cached is True


@pytest.mark.parametrize(("size", "diameter"), [(256, 17.0), (512, 17.0), (512, 25.0)])
def test_cellpose_reports_every_network_tile(cellpose_engine, size, diameter):
    """Tiles counted by the forward hook reach the grid computed as cellpose.core.run_net tiles (task_0011)."""
    image, _ = synthetic_nuclei(seed=7, size=size)
    reports: list[TileProgress] = []
    out = cellpose_engine.segment(
        _normalise(image),
        SegmentationParams(device="cpu", diameter_px=diameter),
        CancelToken(),
        _no_progress,
        reports.append,
    )
    rows, cols = tile_grid(image.shape, diameter, NUCLEI_DIAM_MEAN, 0.1)
    assert reports[0] == TileProgress(done=0, total=rows * cols, rows=rows, cols=cols)
    assert reports[-1] == TileProgress(done=rows * cols, total=rows * cols, rows=rows, cols=cols)
    assert [r.done for r in reports] == sorted(r.done for r in reports)
    assert out.effective_params["tiles"] == {"rows": rows, "cols": cols, "total": rows * cols}


def test_cellpose_estimate_diameter_equals_the_size_model_of_a_run(cellpose_engine, f2):
    _, _, plane = f2
    diameter, region = cellpose_engine.estimate_diameter(plane, CancelToken())
    run = cellpose_engine.segment(plane, SegmentationParams(device="cpu"), CancelToken(), _no_progress)
    assert diameter == pytest.approx(run.effective_params["diameter_px"], rel=1e-6)
    assert list(region) == run.effective_params["diameter_estimate_region"]


def test_cellpose_cuda_request_without_cuda_runs_on_cpu(cellpose_engine, f2, monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    out = cellpose_engine.segment(f2[2], SegmentationParams(device="cuda", diameter_px=17), CancelToken(), _no_progress)
    assert out.device == "cpu"
    assert out.effective_params["device_fallback"]["reason"] == "CUDA is not available to PyTorch."
    assert out.effective_params["diameter_source"] == "params"


def test_cellpose_cuda_failure_retries_on_cpu(cellpose_engine, f2, monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    load = cellpose_engine._load

    def failing_on_cuda(torch_module, device, paths):
        if device == "cuda":
            raise RuntimeError("CUDA error: out of memory")
        return load(torch_module, device, paths)

    monkeypatch.setattr(cellpose_engine, "_load", failing_on_cuda)
    params = SegmentationParams(device="auto", diameter_px=17)
    out = cellpose_engine.segment(f2[2], params, CancelToken(), _no_progress)
    assert out.device == "cpu"
    fallback = out.effective_params["device_fallback"]
    assert fallback["from"] == "cuda" and fallback["to"] == "cpu"
    assert "out of memory" in fallback["reason"]
    reference = cellpose_engine.segment(f2[2], params.model_copy(update={"device": "cpu"}), CancelToken(), _no_progress)
    assert np.array_equal(out.labels, reference.labels)


# --------------------------------------------------------------------------- bioimage.io engine (no network)


def _write_junk_model(engine: BioimageioEngine) -> None:
    directory = engine.model_dir(AFFABLE_SHARK)
    directory.mkdir(parents=True)
    for file in AFFABLE_SHARK.files:
        (directory / file.name).write_bytes(b"not the pinned file")


def test_bioimageio_pins_are_consistent():
    assert AFFABLE_SHARK.weights_format == "torchscript" and AFFABLE_SHARK.licence == "CC-BY-4.0"
    assert [f.name for f in AFFABLE_SHARK.files] == [
        "rdf.yaml",
        "weights-torchscript.pt",
        "test_input_0.npy",
        "test_output_0.npy",
    ]
    identity = AFFABLE_SHARK.identity
    assert (identity.rdf_id, identity.version, identity.sha256) == (
        "affable-shark",
        "1.2",
        AFFABLE_SHARK.weights.sha256,
    )
    assert AFFABLE_SHARK.url(AFFABLE_SHARK.rdf).endswith("/affable-shark/files/rdf.yaml?version=v0")


def test_bioimageio_offline_without_files_is_unavailable(tmp_path, f2):
    engine = BioimageioEngine(Settings(home=tmp_path, offline=True), models_dir=tmp_path / "models")
    descriptor = engine.describe()
    assert descriptor.name == "bioimageio" and descriptor.models == ["affable-shark"]
    assert descriptor.available is False and descriptor.weights_cached is False
    assert "bia models pull" in (descriptor.reason or "")
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(engine="bioimageio"), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert [m.cached for m in engine.pinned_models()] == [False]


def test_bioimageio_failed_download_is_unavailable_and_leaves_no_partial_file(tmp_path, monkeypatch):
    unreachable = dataclasses.replace(AFFABLE_SHARK, source="https://127.0.0.1:9/affable-shark")
    monkeypatch.setitem(bioimageio_module.PINNED_MODELS, "affable-shark", unreachable)
    engine = BioimageioEngine(Settings(home=tmp_path), models_dir=tmp_path / "models")
    with pytest.raises(BiaError) as err:
        engine.pull_model("affable-shark", CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE and "127.0.0.1" in err.value.message
    assert list(engine.model_dir(AFFABLE_SHARK).iterdir()) == []


def test_failed_download_removes_partial_files_left_by_a_killed_process(tmp_path):
    weights, other = AFFABLE_SHARK.weights, AFFABLE_SHARK.rdf
    stale = tmp_path / f".{weights.name}.k1ll3d.part"
    fresh = tmp_path / f".{weights.name}.l1v3.part"  # may belong to a download running in another process
    unrelated = tmp_path / f".{other.name}.k1ll3d.part"
    for path in (stale, fresh, unrelated):
        path.write_bytes(b"partial")
    hour_ago = time.time() - 3600
    for path in (stale, unrelated):
        os.utime(path, (hour_ago, hour_ago))
    with pytest.raises(BiaError) as err:
        download_pinned(
            "https://127.0.0.1:9/weights",
            tmp_path / weights.name,
            weights,
            label="test",
            cancel=CancelToken(),
            report=lambda _: None,
        )
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([fresh.name, unrelated.name])


def test_bioimageio_tampered_cache_is_model_invalid(tmp_path, f2):
    engine = BioimageioEngine(Settings(home=tmp_path, offline=True), models_dir=tmp_path / "models")
    _write_junk_model(engine)
    assert engine.describe().available is True and engine.describe().weights_cached is True
    for call in (
        lambda: engine.segment(f2[2], SegmentationParams(engine="bioimageio"), CancelToken(), _no_progress),
        lambda: engine.pull_model("affable-shark", CancelToken(), _no_progress),
    ):
        with pytest.raises(BiaError) as err:
            call()
        assert err.value.code is ErrorCode.MODEL_INVALID
        assert "rdf.yaml" in err.value.message and "Delete" in (err.value.recovery or "")


def test_bioimageio_rejects_unpinned_models(tmp_path, f2):
    engine = BioimageioEngine(Settings(home=tmp_path, offline=True), models_dir=tmp_path)
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(engine="bioimageio", model="cyto3"), CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT and err.value.field == "params.model"
    with pytest.raises(BiaError) as err:
        engine.pull_model("not-a-model", CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.INVALID_ARGUMENT and err.value.field == "model"


def test_seeded_watershed_splits_touching_objects_along_the_boundary():
    foreground = np.zeros((40, 60), dtype=np.float32)
    for cx in (20, 36):
        rr, cc = disk((20, cx), 9, shape=foreground.shape)
        foreground[rr, cc] = 0.95
    boundary = np.zeros_like(foreground)
    boundary[:, 27:30] = 0.9  # the seam between the two touching discs
    labels = seeded_watershed(foreground, boundary, Postprocessing())
    assert labels.dtype == np.uint32 and int(labels.max()) == 2
    assert labels[20, 15] != labels[20, 40] and labels[20, 15] > 0 and labels[20, 40] > 0
    assert labels[0, 0] == 0


# --------------------------------------------------------------------------- bioimage.io engine (real model)


def _test_models_dir() -> Path:
    """BIA_MODELS_DIR or BIA_CACHE_DIR when set (CI, Docker), else the checkout's git-ignored ``.cache/models``,
    so the suite never fills the user's cache under BIA_HOME."""
    configured = Settings()
    if configured.models_dir is not None or configured.cache_dir is not None:
        return configured.resolved_models_dir
    return REPO_ROOT / ".cache" / "models"


def test_model_cache_of_a_checkout_is_the_ignored_project_cache(monkeypatch):
    for name in ("BIA_MODELS_DIR", "BIA_CACHE_DIR"):
        monkeypatch.delenv(name, raising=False)
    directory = _test_models_dir()
    assert directory == REPO_ROOT / ".cache" / "models"
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    ignored = subprocess.run(["git", "check-ignore", "-q", str(directory / "bioimageio")], cwd=REPO_ROOT, check=False)
    assert ignored.returncode == 0, ".cache/ must stay git-ignored"


@pytest.fixture(scope="module")
def bioimageio_engine(tmp_path_factory) -> BioimageioEngine:
    """Engine on the test model cache (see ``_test_models_dir``); pulls the pinned model once."""
    home = tmp_path_factory.mktemp("bia-home")
    engine = BioimageioEngine(Settings(home=home), models_dir=_test_models_dir())
    try:
        engine.pull_model("affable-shark", CancelToken(), _no_progress)
    except BiaError as exc:
        if exc.code is ErrorCode.MODEL_UNAVAILABLE and "Could not download" in exc.message:
            pytest.skip(f"bioimage.io model host unreachable: {exc.message}")
        raise
    return engine


def test_bioimageio_pull_verifies_files_and_passes_the_self_test(bioimageio_engine):
    report = bioimageio_engine.pull_model("affable-shark", CancelToken(), _no_progress)
    assert report.downloaded == [] and report.model.cached and all(f.cached for f in report.model.files)
    test = report.self_test
    assert test.status == "passed" and test.device == "cpu" and test.output == "output0"
    assert test.elements == 2 * 256 * 256
    assert test.mismatched_ppm <= test.allowed_mismatched_ppm == 100
    assert (test.relative_tolerance, test.absolute_tolerance) == (1e-3, 1e-3)


def test_bioimageio_f2_matches_ground_truth_and_is_deterministic(bioimageio_engine, f2):
    _, truth, plane = f2
    progress: list[float] = []
    params = SegmentationParams(engine="bioimageio")
    first = bioimageio_engine.segment(plane, params, CancelToken(), progress.append)
    second = bioimageio_engine.segment(plane, params, CancelToken(), _no_progress)
    assert np.array_equal(first.labels, second.labels)
    assert first.labels.dtype == np.uint32 and first.labels.shape == plane.shape
    assert _f1_at_half_iou(truth, first.labels) >= 0.9

    assert first.model_id == "affable-shark" and first.device == "cpu"
    assert first.model == AFFABLE_SHARK.identity and first.model_sha256 == AFFABLE_SHARK.weights.sha256
    effective = first.effective_params
    assert effective["self_test"]["status"] == "passed"
    assert effective["preprocessing"] == ["ensure_dtype", "zero_mean_unit_variance", "ensure_dtype"]
    assert effective["postprocessing"]["seed_threshold"] == 0.5 and effective["block_px"] == 512
    assert effective["ignored_params"] == ["diameter_px", "flow_threshold", "cellprob_threshold", "tile_overlap"]
    assert effective["input_scale"] == 1.0 and "device_fallback" not in effective
    assert effective["torch_threads"] == torch_threads()
    assert progress[0] == 0.0 and progress[-1] == 1.0 and progress == sorted(progress)


def test_bioimageio_segments_planes_of_any_size(bioimageio_engine, f2):
    for shape in ((200, 150), (40, 50)):
        out = bioimageio_engine.segment(
            np.ascontiguousarray(f2[2][: shape[0], : shape[1]]),
            SegmentationParams(engine="bioimageio"),
            CancelToken(),
            _no_progress,
        )
        assert out.labels.shape == shape


def test_bioimageio_cuda_failure_retries_on_cpu(bioimageio_engine, f2, monkeypatch):
    """A CUDA error during inference unloads the CUDA pipeline and reruns on the CPU, recorded as for Cellpose.

    This host has no GPU, so the "CUDA" pipeline is a CPU pipeline whose blocked prediction raises."""
    import bioimageio.core
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    create = bioimageio.core.create_prediction_pipeline
    unloaded: list[object] = []

    def create_on_fake_cuda(description, *, devices, **kwargs):
        pipeline = create(description, devices=["cpu"], **kwargs)
        if devices == ["cuda"]:

            def failing_predict(*args, **kwargs):
                raise RuntimeError("CUDA error: an illegal memory access was encountered")

            pipeline.predict_with_blocking = failing_predict
            unload = pipeline.unload
            pipeline.unload = lambda: (unloaded.append(pipeline), unload())[1]
        return pipeline

    monkeypatch.setattr(bioimageio.core, "create_prediction_pipeline", create_on_fake_cuda)
    params = SegmentationParams(engine="bioimageio", device="auto")
    out = bioimageio_engine.segment(f2[2], params, CancelToken(), _no_progress)
    assert out.device == "cpu"
    fallback = out.effective_params["device_fallback"]
    assert fallback["from"] == "cuda" and fallback["to"] == "cpu"
    assert fallback["reason"].startswith("INTERNAL: ") and "illegal memory access" in fallback["reason"]
    assert len(unloaded) == 1 and ("affable-shark", "cuda") not in bioimageio_engine._loaded
    reference = bioimageio_engine.segment(
        f2[2], params.model_copy(update={"device": "cpu"}), CancelToken(), _no_progress
    )
    assert np.array_equal(out.labels, reference.labels)


def test_bioimageio_load_failure_on_cuda_falls_back_and_on_cpu_is_unavailable(
    bioimageio_engine, f2, monkeypatch, tmp_path
):
    import bioimageio.core
    import torch

    def broken_runtime(description, *, devices, **kwargs):
        raise RuntimeError(f"no kernel image is available for execution on {devices[0]}")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(bioimageio.core, "create_prediction_pipeline", broken_runtime)
    engine = BioimageioEngine(Settings(home=tmp_path), models_dir=bioimageio_engine.model_dir(AFFABLE_SHARK).parents[2])
    with pytest.raises(BiaError) as err:
        engine.segment(f2[2], SegmentationParams(engine="bioimageio", device="cuda"), CancelToken(), _no_progress)
    # The CUDA load failed, the CPU retry failed the same way: a runtime problem, not a bad model file.
    assert err.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert "could not be loaded on cpu" in err.value.message and "pinned files are verified" in err.value.recovery


def test_bioimageio_self_test_outside_tolerance_is_model_invalid(bioimageio_engine, monkeypatch, tmp_path):
    engine = BioimageioEngine(Settings(home=tmp_path), models_dir=bioimageio_engine.model_dir(AFFABLE_SHARK).parents[2])
    # Zero tolerance: the reproduced test output differs from the packaged one by about 1e-6.
    monkeypatch.setattr(bioimageio_module, "_tolerance", lambda description, model: (0.0, 0.0, 0.0, "test"))
    with pytest.raises(BiaError) as err:
        engine.pull_model("affable-shark", CancelToken(), _no_progress)
    assert err.value.code is ErrorCode.MODEL_INVALID and "failed its own test" in err.value.message


def _f1_at_half_iou(truth: np.ndarray, labels: np.ndarray) -> float:
    """F1 of one-to-one matches with IoU > 0.5 (such matches are unique)."""
    t, p = truth.ravel().astype(np.int64), labels.ravel().astype(np.int64)
    counts = np.zeros((int(t.max()) + 1, int(p.max()) + 1), dtype=np.int64)
    np.add.at(counts, (t, p), 1)
    inter = counts[1:, 1:]
    union = counts.sum(1)[1:, None] + counts.sum(0)[None, 1:] - inter
    tp = int((inter / np.maximum(union, 1) > 0.5).sum())
    return 2 * tp / max(int(t.max()) + int(p.max()), 1)
