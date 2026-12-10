"""Engines on fixture F2: baseline accuracy and determinism, Cellpose on CPU, weight handling."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import numpy as np
import pytest
from skimage.draw import disk

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.ports import CancelToken, SegmentationEngine
from bioimage_agent.domain.types import SegmentationParams
from bioimage_agent.engines import BaselineEngine, CellposeEngine, create_engines
from bioimage_agent.engines.baseline import min_distance_for
from bioimage_agent.engines.cellpose import (
    NUCLEI_SIZE_MODEL,
    NUCLEI_WEIGHTS,
    WEIGHT_FILES,
    size_estimate_region,
    torch_threads,
)
from bioimage_agent.fixtures import synthetic_nuclei
from bioimage_agent.settings import Settings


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
        assert sorted(engines) == ["baseline", "cellpose"], engines
        for engine in engines.values():
            engine.describe()
        loaded = sorted(m for m in ("torch", "cellpose") if m in sys.modules)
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
