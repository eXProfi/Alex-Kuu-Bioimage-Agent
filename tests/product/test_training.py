"""Training, model registry, active learning and the object classifier (task_0015).

Unit tests cover the frozen promotion gate, registry revisions, ranking, the classifier
file rules and the cross-thread process lock. The smoke tests run the real training
worker for two CPU epochs on F2 (three synthetic images corrected with their ground
truth), pause, resume and stop a second run, promote, roll back and export through the
App, REST, CLI and MCP surfaces.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import pickle
import shutil
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
import numpy as np
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.shared.memory import create_client_server_memory_streams
from typer.testing import CliRunner

from bioimage_agent import active, classifier
from bioimage_agent.api import create_api
from bioimage_agent.app import App, build_app
from bioimage_agent.cli import cli
from bioimage_agent.domain.errors import EXIT_CODE, BiaError, ErrorCode
from bioimage_agent.domain.types import (
    BASE_VERSION,
    CLASSIFIER_MIN_EXAMPLES,
    ClassifierApplyRequest,
    ClassifierExample,
    ClassifierTrainRequest,
    ImageDelta,
    ModelMetrics,
    ModelStatusRequest,
    ModelVersion,
    ModelWeights,
    SegmentationParams,
    SegmentRequest,
    TrainingJob,
    TrainingRequest,
)
from bioimage_agent.engines.cellpose import CellposeEngine
from bioimage_agent.fixtures import synthetic_nuclei, write_synthetic
from bioimage_agent.mcp_server import build_mcp_server
from bioimage_agent.registry import (
    GATE_MAX_IMAGE_DROP,
    GATE_MIN_IMPROVEMENT,
    ModelRegistry,
    promotion_gate,
    sha256_file,
)
from bioimage_agent.settings import Settings
from bioimage_agent.store import ProcessLock

PROJECT = "f2set"
SEEDS = (7, 8, 9)  # three corrected images: two train, one validation
BASELINE = SegmentationParams(engine="baseline")
TERMINAL = ("succeeded", "stopped", "failed")
TRAINING_DEADLINE_S = 900.0
API = "http://127.0.0.1:8765"
runner = CliRunner()


# --------------------------------------------------------------------------- helpers


def metrics(f1: float | None) -> ModelMetrics:
    return ModelMetrics(f1_at_50=f1, ap_at_50=f1, f1_curve=[f1] * 10, tp=0, fp=0, fn=0, false_splits=0, false_merges=0)


def delta(name: str, production: float, candidate: float) -> ImageDelta:
    return ImageDelta(
        key=f"file:p/{name}#t0c0zmidl0",
        image_name=name,
        ref=f"file:p/{name}",
        correction_run="run_20261210T100000Z_0123abcd",
        f1_production=production,
        f1_candidate=candidate,
        delta=round(candidate - production, 6),
    )


def base_version() -> ModelVersion:
    return ModelVersion(
        version=BASE_VERSION,
        status="production",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        base_model="Cellpose nuclei (pretrained)",
        cellpose_version="3.1.1.3",
        diam_mean=17.0,
        weights=ModelWeights(file="nucleitorch_0", bytes=0, sha256="0" * 64),
    )


def candidate_builder(weights: Path, production: float, candidate: float, images: list[ImageDelta]) -> Any:
    def build(version: str) -> ModelVersion:
        prod, cand = metrics(production), metrics(candidate)
        return ModelVersion(
            version=version,
            status="candidate",
            created_at=datetime.now(UTC),
            base_version=BASE_VERSION,
            base_model="Cellpose nuclei (pretrained)",
            cellpose_version="3.1.1.3",
            diam_mean=17.0,
            diam_labels=17.0,
            weights=ModelWeights(file="weights.pt", bytes=weights.stat().st_size, sha256=sha256_file(weights)),
            production_metrics=prod,
            candidate_metrics=cand,
            per_image=images,
            gate=promotion_gate(prod, cand, images),
        )

    return build


def error_of(call: Any, *args: Any, **kwargs: Any) -> BiaError:
    with pytest.raises(BiaError) as caught:
        call(*args, **kwargs)
    return caught.value


def npy(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, array)
    return buffer.getvalue()


def wait_until(predicate: Any, timeout_s: float, what: str) -> None:
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.2)


def finish(app: App, job: TrainingJob) -> TrainingJob:
    deadline = time.monotonic() + TRAINING_DEADLINE_S
    while job.state not in TERMINAL:
        assert time.monotonic() < deadline, f"training did not finish: {job.state} epoch {job.epoch}"
        job = app.wait_training(job.training_id, 30)
    return job


def segment(app: App, ref: str, params: SegmentationParams = BASELINE) -> str:
    job = app.start_segmentation(SegmentRequest(ref=ref, params=params), client="pytest")
    finished = app.job(job.job_id, "wait", 30)
    while finished.state not in ("succeeded", "failed", "cancelled"):
        finished = app.job(job.job_id, "wait", 30)
    assert finished.state == "succeeded", finished
    assert finished.run_id is not None
    return finished.run_id


def corrected_project(settings: Settings, seeds: tuple[int, ...] = SEEDS) -> App:
    """App over ``settings`` with one baseline run per F2 seed, each corrected with its ground truth."""
    for seed in seeds:
        write_synthetic(settings.resolved_data_root / PROJECT / f"f2_s{seed}.ome.tif", seed=seed)
    app = build_app(settings)
    for seed in seeds:
        run_id = segment(app, f"file:{PROJECT}/f2_s{seed}.ome.tif")
        _, truth = synthetic_nuclei(seed)
        child = app.import_labels(run_id, npy(truth.astype(np.uint16)), f"f2_s{seed}_truth.npy", client="pytest")
        assert child.edit_source == "manual-edit"
    return app


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)


# --------------------------------------------------------------------------- promotion gate (frozen)


def test_gate_needs_the_frozen_improvement_and_no_image_drop() -> None:
    images = [delta("a.png", 0.50, 0.56), delta("b.png", 0.60, 0.62)]
    passed = promotion_gate(metrics(0.55), metrics(0.55 + GATE_MIN_IMPROVEMENT), images)
    assert passed.passed and passed.reasons == [] and passed.images_better == 2 and passed.images_total == 2
    assert (passed.min_improvement, passed.max_image_drop) == (0.03, 0.02)

    short = promotion_gate(metrics(0.55), metrics(0.579), images)
    assert not short.passed and "improves by +0.029" in short.reasons[0]

    at_tolerance = [*images, delta("c.png", 0.70, 0.70 - GATE_MAX_IMAGE_DROP)]
    assert promotion_gate(metrics(0.5), metrics(0.6), at_tolerance).passed

    dropped = [*images, delta("c.png", 0.70, 0.679)]
    gate = promotion_gate(metrics(0.5), metrics(0.6), dropped)
    assert not gate.passed and gate.worst_image == "file:p/c.png#t0c0zmidl0" and gate.worst_delta == -0.021
    assert gate.reasons == ["Worse on image c.png by -0.021 (tolerance -0.02)."]

    assert not promotion_gate(metrics(0.5), metrics(0.9), []).passed
    assert not promotion_gate(metrics(None), metrics(None), images).passed


# --------------------------------------------------------------------------- registry revisions


def test_registry_revisions_promotion_rejection_and_rollback(tmp_path: Path) -> None:
    weights = tmp_path / "weights.pt"
    weights.write_bytes(b"weights")
    registry = ModelRegistry(tmp_path / "runs", base_factory=base_version)
    assert registry.state().revision == 0 and registry.state().production == BASE_VERSION
    assert registry.resolve("nuclei").version == BASE_VERSION and registry.resolve("nuclei").path is None

    worse = registry.register(
        candidate_builder(weights, 0.5, 0.6, [delta("a.png", 0.6, 0.7), delta("b.png", 0.8, 0.7)]), weights, "t"
    )
    better = registry.register(candidate_builder(weights, 0.5, 0.6, [delta("a.png", 0.5, 0.6)]), weights, "t")
    assert (worse.version, better.version) == ("v1", "v2")
    assert registry.weights_path("v2").read_bytes() == b"weights"
    state = registry.state()
    assert state.revision == 2 and state.statuses == {"base": "production", "v1": "candidate", "v2": "candidate"}

    refused = error_of(registry.set_status, "promote", "v1", state.revision, "t")
    assert refused.code is ErrorCode.INVALID_ARGUMENT
    assert "does not pass the promotion gate" in refused.message
    assert "Inspect image b.png (correction run run_20261210T100000Z_0123abcd)." in refused.message
    assert registry.state().revision == 2  # a refused change is not written

    stale = error_of(registry.set_status, "promote", "v2", 1, "t")
    assert stale.code is ErrorCode.REVISION_CONFLICT and stale.field == "expected_revision"
    assert EXIT_CODE[ErrorCode.REVISION_CONFLICT] == 3

    promoted = registry.set_status("promote", "v2", 2, "t")
    assert promoted.revision == 3 and promoted.production == "v2"
    assert promoted.statuses["v2"] == "production" and promoted.statuses["base"] == "archived"
    assert registry.resolve("nuclei").version == "v2" and registry.resolve("nuclei@base").path is None
    assert registry.resolve("nuclei@v1").path == registry.weights_path("v1")

    rejected = registry.set_status("reject", "v1", 3, "t")
    assert rejected.statuses["v1"] == "rejected"
    assert error_of(registry.set_status, "reject", "v2", 4, "t").code is ErrorCode.INVALID_ARGUMENT

    newer = registry.register(candidate_builder(weights, 0.6, 0.7, [delta("a.png", 0.6, 0.7)]), weights, "t")
    assert registry.set_status("promote", newer.version, 5, "t").production == "v3"

    # Rollback walks back through the promotions: v3 -> v2 -> base, then there is nothing earlier.
    rolled = registry.set_status("rollback", None, 6, "t")
    assert rolled.production == "v2" and rolled.statuses["v3"] == "archived" and rolled.statuses["v2"] == "production"
    rolled = registry.set_status("rollback", None, 7, "t")
    assert rolled.production == BASE_VERSION and rolled.statuses["v2"] == "archived"
    assert error_of(registry.set_status, "rollback", None, 8, "t").code is ErrorCode.INVALID_ARGUMENT
    assert [e.action for e in registry.state().history] == [
        "register",
        "register",
        "promote",
        "reject",
        "register",
        "promote",
        "rollback",
        "rollback",
    ]
    assert [v.version for v in registry.versions()] == ["base", "v1", "v2", "v3"]
    assert error_of(registry.get, "v9").code is ErrorCode.INVALID_ARGUMENT

    automatic = registry.set_auto_train(10, 8, "t")
    assert automatic.auto_train_after == 10 and automatic.revision == 9
    assert error_of(registry.set_auto_train, None, 8, "t").code is ErrorCode.REVISION_CONFLICT


def test_registry_writers_on_one_revision_cannot_both_win(tmp_path: Path) -> None:
    weights = tmp_path / "weights.pt"
    weights.write_bytes(b"w")
    registry = ModelRegistry(tmp_path / "runs", base_factory=base_version)
    registry.register(candidate_builder(weights, 0.5, 0.6, [delta("a.png", 0.5, 0.6)]), weights, "t")
    registry.register(candidate_builder(weights, 0.5, 0.7, [delta("a.png", 0.5, 0.7)]), weights, "t")
    outcomes: list[str] = []

    def promote(version: str) -> None:
        try:
            registry.set_status("promote", version, 2, version)
            outcomes.append("ok")
        except BiaError as exc:
            outcomes.append(exc.code.value)

    threads = [threading.Thread(target=promote, args=(v,)) for v in ("v1", "v2")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["REVISION_CONFLICT", "ok"]
    assert registry.state().revision == 3


# --------------------------------------------------------------------------- active learning ranking


def test_active_learning_ranks_by_uncertainty_with_reasons() -> None:
    sure = active.Candidate("run_b", "file:p/b.png", "b.png", "base", 0.95, 0.05, 0.95, (100.0,) * 10, 0)
    unsure = active.Candidate("run_a", "file:p/a.png", "a.png", "base", 0.55, 0.5, 0.3, (100.0,) * 9 + (900.0,), 3)
    empty = active.Candidate("run_c", "file:p/c.png", "c.png", None)
    ranked = active.rank([sure, empty, unsure], limit=2)
    assert [s.run_id for s in ranked] == ["run_a", "run_b"] and [s.rank for s in ranked] == [1, 2]
    top = ranked[0]
    assert top.reasons[:2] == ["flow_error", "qc_flags"] and "models_disagree" in top.reasons
    assert top.signals["flow_error"] == 1.0 and top.signals["low_cell_probability"] == 0.9
    assert 0 < ranked[1].uncertainty < top.uncertainty <= 1
    assert active.size_outlier_fraction([1.0, 2.0]) is None


# --------------------------------------------------------------------------- classifier files


def _fitted(tmp_path: Path) -> tuple[Any, Path, str]:
    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(0, 1, (20, 3)), rng.normal(5, 1, (20, 3))])
    y = np.asarray([0] * 20 + [1] * 20)
    result = classifier.fit(x, y, ["small", "large"], ["a", "b", "c"])
    assert result.accuracy == 1.0 and result.held_out == 12
    assert result.confusion == [[6, 0], [0, 6]]
    path = tmp_path / "model.skops"
    size, digest = classifier.save(result.model, path)
    assert size == path.stat().st_size
    return result.model, path, digest


def test_classifier_needs_five_examples_per_class() -> None:
    classifier.check_examples(["a", "b"], {"a": CLASSIFIER_MIN_EXAMPLES, "b": CLASSIFIER_MIN_EXAMPLES})
    error = error_of(classifier.check_examples, ["a", "b"], {"a": 5, "b": 4})
    assert error.code is ErrorCode.INVALID_ARGUMENT and "b (4)" in error.message and "a (" not in error.message


def test_classifier_can_learn_separate_groups_in_a_rare_class() -> None:
    features = np.asarray([0.0] * 100 + [-2.0] * 5 + [2.0] * 5).reshape(-1, 1)
    labels = np.asarray([0] * 100 + [1] * 10)

    result = classifier.fit(features, labels, ["common", "rare"], ["distance"])

    assert result.confusion == [[30, 0], [0, 3]]


def test_classifier_scores_a_given_held_out_set_and_trains_on_the_rest() -> None:
    rng = np.random.default_rng(1)
    x = np.concatenate([rng.normal(0, 1, (30, 2)), rng.normal(6, 1, (30, 2))])
    y = np.asarray([0] * 30 + [1] * 30)
    held = np.zeros(60, dtype=bool)
    held[[0, 1, 2, 30, 31]] = True

    result = classifier.fit(x, y, ["a", "b"], ["u", "v"], held_out=held)

    assert result.held_out == 5 and result.confusion == [[3, 0], [0, 2]] and result.accuracy == 1.0
    assert classifier.stratified_held_out(y, 2).sum() == 18  # the default split is unchanged: 30 % per class


def test_classifier_descriptors_separate_merged_from_single_objects() -> None:
    from bioimage_agent.measure import measure

    yy, xx = np.mgrid[:80, :120]
    labels = np.zeros((80, 120), dtype=np.int32)
    labels[(yy - 20) ** 2 + (xx - 20) ** 2 <= 100] = 1  # single disc, radius 10
    labels[(yy - 20) ** 2 + (xx - 60) ** 2 <= 100] = 2  # second single disc
    labels[((yy - 55) ** 2 + (xx - 40) ** 2 <= 100) | ((yy - 55) ** 2 + (xx - 57) ** 2 <= 100)] = 3  # two merged
    plane = np.full(labels.shape, 10.0)
    plane[labels > 0] = 100.0
    plane[(labels == 1) & ((yy - 20) ** 2 + (xx - 20) ** 2 >= 64)] = 50.0  # dim rim on object 1
    table = measure(labels, plane, None)

    names = list(classifier.DEFAULT_FEATURES)
    x = classifier.feature_matrix(table, names, labels=labels, plane=plane)
    got = {name: x[:, i] for i, name in enumerate(names)}

    assert x.shape == (3, len(names)) and not np.isnan(x).any()
    assert got["area_to_median"][1] == 1.0 and got["area_to_median"][2] > 1.5
    assert got["concavity_depth"][2] > 2 * max(got["concavity_depth"][0], got["concavity_depth"][1], 0.01)
    assert got["inscribed_ratio"][2] < 0.85 < got["inscribed_ratio"][1]
    assert got["rim_ratio"][0] < 1.0 == got["rim_ratio"][1] and got["intensity_cv"][1] == 0.0
    assert got["contrast_ratio"][1] == 10.0
    assert 0.7 < got["extent"][1] < 0.8  # a disc fills pi/4 of its box
    # rows= picks objects by label; medians still come from every object of the run.
    picked = classifier.feature_matrix(table, names, rows=[3, 1], labels=labels, plane=plane)
    assert np.array_equal(picked, x[[2, 0]])
    assert not classifier.needs_image(classifier.MEASUREMENT_FEATURES)
    plain = classifier.feature_matrix(table, [*classifier.MEASUREMENT_FEATURES, *classifier.TABLE_DESCRIPTORS])
    assert plain.shape == (3, len(classifier.MEASUREMENT_FEATURES) + len(classifier.TABLE_DESCRIPTORS))


_FIRST_IMAGE_DESCRIPTORS = ("inscribed_ratio", "concavity_depth", "intensity_cv", "rim_ratio", "contrast_ratio")


def test_classifier_protrusion_and_contact_descriptors() -> None:
    from bioimage_agent.measure import measure

    yy, xx = np.mgrid[:60, :120]
    labels = np.zeros((60, 120), dtype=np.int32)
    labels[(yy - 30) ** 2 + (xx - 20) ** 2 <= 144] = 1  # plain disc, radius 12
    labels[((yy - 30) ** 2 + (xx - 60) ** 2 <= 144) | ((yy - 30) ** 2 + (xx - 74) ** 2 <= 9)] = 2  # with a blob
    labels[(yy - 30) ** 2 + (xx - 88) ** 2 <= 100] = 3  # touches the blob of object 2
    plane = np.where(labels > 0, 100.0, 10.0)
    plane[28:33, 18:23] = 300.0  # one bright spot in object 1
    table = measure(labels, plane, None)
    names = [name for name in classifier.IMAGE_DESCRIPTORS if name not in _FIRST_IMAGE_DESCRIPTORS]
    x = classifier.feature_matrix(table, names, labels=labels, plane=plane)
    got = {name: x[:, i] for i, name in enumerate(names)}

    assert got["protrusion_ratio"][0] < 0.01 < got["protrusion_ratio"][1] < 0.1
    assert got["opening_loss"][1] > got["opening_loss"][0] and got["protrusion_count"][1] >= 1
    assert got["defect_count"][0] == 0 and got["defect_count"][1] >= 1
    assert got["neighbour_contact"][0] == 0 and got["neighbour_contact"][2] > 0
    assert got["dim_share"][1] == 0 and got["peak_count"][0] == 1 and got["bright_spot_ratio"][0] > 1.5
    # Groups that are not asked for are not computed.
    only = classifier.feature_matrix(table, ["protrusion_ratio"], labels=labels, plane=plane)
    assert np.array_equal(only[:, 0], got["protrusion_ratio"])


def test_classifier_skops_round_trip_and_refusals(tmp_path: Path) -> None:
    model, path, digest = _fitted(tmp_path)
    loaded = classifier.load(path, digest)
    probe = np.asarray([[0.0, 0.0, 0.0], [5.0, 5.0, 5.0]])
    assert classifier.predict(loaded, probe).tolist() == classifier.predict(model, probe).tolist() == [0, 1]

    tampered = path.read_bytes() + b"\0"
    path.write_bytes(tampered)
    assert error_of(classifier.load, path, digest).code is ErrorCode.MODEL_INVALID

    pickled = tmp_path / "model.pkl"
    pickled.write_bytes(pickle.dumps(model))
    refused = error_of(classifier.load, pickled, sha256_file(pickled))
    assert refused.code is ErrorCode.MODEL_INVALID and "pickle" in refused.message


def test_classifier_refuses_untrusted_types(tmp_path: Path) -> None:
    import skops.io as sio

    path = tmp_path / "odd.skops"
    sio.dump({"dangerous": threading.Event}, path)  # a type outside the trusted list
    error = error_of(classifier.load, path, sha256_file(path))
    assert error.code is ErrorCode.MODEL_INVALID and "untrusted" in error.message


# --------------------------------------------------------------------------- process lock


def test_process_lock_is_released_by_another_thread(tmp_path: Path) -> None:
    lock = ProcessLock(tmp_path / ".active.lock")
    other = ProcessLock(tmp_path / ".active.lock")
    assert lock.try_acquire()
    assert not lock.try_acquire() and not other.try_acquire()
    released = threading.Thread(target=lock.release)
    released.start()
    released.join()
    assert other.try_acquire()
    other.release()
    other.release()  # releasing twice is harmless


# --------------------------------------------------------------------------- training set (App)


def test_training_set_split_by_image_with_fixed_seed(tmp_path: Path, clean_env: None) -> None:
    settings = Settings(home=tmp_path / "home", offline=True)
    app = corrected_project(settings, seeds=(7, 8))
    try:
        two = app.training_set(PROJECT)
        assert not two.ready and two.val_count == 0 and "needs at least 3" in (two.reason or "")
        refused = error_of(app.start_training, TrainingRequest(project=PROJECT))
        assert refused.code is ErrorCode.INVALID_ARGUMENT and refused.field == "project"

        write_synthetic(settings.resolved_data_root / PROJECT / "f2_s9.ome.tif", seed=9)
        write_synthetic(settings.resolved_data_root / "other" / "f2_s10.ome.tif", seed=10)
        for ref, seed in ((f"file:{PROJECT}/f2_s9.ome.tif", 9), ("file:other/f2_s10.ome.tif", 10)):
            run_id = segment(app, ref)
            app.import_labels(run_id, npy(synthetic_nuclei(seed)[1].astype(np.uint16)), "t.npy", client="pytest")
        ready = app.training_set(PROJECT)
        assert ready.ready and (ready.train_count, ready.val_count) == (2, 1) and ready.seed == 0
        assert {i.ref for i in ready.images} == {f"file:{PROJECT}/f2_s{seed}.ome.tif" for seed in SEEDS}
        assert app.training_set(PROJECT.upper()).hash == ready.hash  # folder names match case-insensitively
        assert app.training_set(PROJECT).hash == ready.hash  # same corrections, same split
        everything = app.training_set()
        assert len(everything.images) == 4 and everything.val_count == 1
        # The order depends only on the image key (SHA-256 of "<seed>:<key>"); the first round(0.2 n) validate.
        for subset in (ready, everything):
            first = min(subset.images, key=lambda i: hashlib.sha256(f"0:{i.key}".encode()).hexdigest())
            assert [i.key for i in subset.images if i.split == "val"] == [first.key]

        plan = app.plan_training(TrainingRequest(project=PROJECT))
        assert plan.base_version == BASE_VERSION and plan.cellpose_version == "3.1.1.3"
        assert plan.training_set.hash == ready.hash and len(plan.steps) == 5
    finally:
        app.close()


# --------------------------------------------------------------------------- real worker smoke (CPU, F2)


@pytest.fixture(scope="module")
def trained(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[App, Settings, TrainingJob]]:
    """F2 project with three corrections and one finished 2-epoch CPU training run (version v1)."""
    home = tmp_path_factory.mktemp("bia-training")
    with pytest.MonkeyPatch.context() as patch:
        for key in [k for k in os.environ if k.startswith("BIA_")]:
            patch.delenv(key)
        settings = Settings(home=home)
        try:
            CellposeEngine(settings).ensure_weights()
        except BiaError as exc:
            if exc.code is ErrorCode.MODEL_UNAVAILABLE and "Could not download" in exc.message:
                pytest.skip(f"Cellpose weights host unreachable: {exc.message}")
            raise
        app = corrected_project(settings)
        try:
            request = TrainingRequest.model_validate(
                {"project": PROJECT, "device": "cpu", "hyperparameters": {"epochs": 2, "batch_size": 2}}
            )
            job = finish(app, app.start_training(request, client="pytest"))
            yield app, settings, job
        finally:
            app.close()


def test_two_epoch_cpu_training_registers_a_candidate(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, settings, job = trained
    assert job.state == "succeeded", job.error
    assert job.version == "v1" and job.epoch == 2 and [e.epoch for e in job.history] == [1, 2]
    assert job.device == "cpu" and (job.train_images, job.val_images) == (2, 1)
    assert all(e.val_loss is not None and e.train_loss > 0 for e in job.history)
    assert any("epoch" in line for line in job.log)

    version = app.model_version("v1")
    assert version.status == "candidate" and version.epochs_done == 2 and version.training_id == job.training_id
    assert version.training_set is not None and version.training_set.hash == job.training_set_hash
    assert version.production_metrics is not None and version.candidate_metrics is not None
    assert len(version.per_image) == 1 and version.gate is not None
    assert len(version.candidate_metrics.f1_curve) == 10
    weights = settings.resolved_runs_dir / ".models" / "versions" / "v1" / "weights.pt"
    assert sha256_file(weights) == version.weights.sha256

    page = app.models()
    assert page.production == BASE_VERSION and [v.version for v in page.versions][:2] == ["base", "v1"]
    assert page.training is not None and page.training.training_id == job.training_id
    if not version.gate.passed:
        refused = error_of(
            app.set_model_status, ModelStatusRequest(action="promote", version="v1", expected_revision=page.revision)
        )
        assert "does not pass the promotion gate" in refused.message


def test_pause_resume_and_stop_leave_a_stopped_candidate(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, _, _ = trained
    request = TrainingRequest.model_validate(
        {"project": PROJECT, "device": "cpu", "hyperparameters": {"epochs": 200, "batch_size": 2}}
    )
    job = app.start_training(request, client="pytest")
    busy = error_of(app.start_training, request)
    assert busy.code is ErrorCode.BUSY  # one training run at a time
    wait_until(lambda: app.training(job.training_id).epoch >= 1, 300, "the first epoch")
    paused = app.training_control(job.training_id, "pause")
    assert paused.pause_requested
    wait_until(lambda: app.training(job.training_id).state == "paused", 120, "the paused state")
    epoch = app.training(job.training_id).epoch
    time.sleep(2.0)
    assert app.training(job.training_id).epoch == epoch  # no epochs while paused
    app.training_control(job.training_id, "resume")
    wait_until(lambda: app.training(job.training_id).state == "running", 120, "the running state")
    app.training_control(job.training_id, "stop")
    stopped = finish(app, app.training(job.training_id))
    assert stopped.state == "stopped" and stopped.version is not None and stopped.epoch < 200
    record = app.model_version(stopped.version)
    assert record.status == "stopped" and record.epochs_done == stopped.epoch and record.gate is not None
    assert error_of(app.training_control, stopped.training_id, "pause").code is ErrorCode.INVALID_ARGUMENT


def test_promotion_records_the_version_and_rollback_affects_new_runs_only(
    trained: tuple[App, Settings, TrainingJob],
) -> None:
    app, settings, job = trained
    assert job.version is not None
    # A version that passes the gate, with the real weights of the trained candidate.
    registry = ModelRegistry(settings.resolved_runs_dir, base_factory=base_version)
    weights = registry.weights_path(job.version)
    passing = registry.register(
        candidate_builder(weights, 0.5, 0.6, [delta("f2_s9.ome.tif", 0.5, 0.6)]), weights, "pytest"
    )
    revision = app.registry_state().revision
    stale = error_of(
        app.set_model_status, ModelStatusRequest(action="promote", version=passing.version, expected_revision=0)
    )
    assert stale.code is ErrorCode.REVISION_CONFLICT
    promoted = app.set_model_status(
        ModelStatusRequest(action="promote", version=passing.version, expected_revision=revision), client="pytest"
    )
    assert promoted.production == passing.version

    cellpose = SegmentationParams(engine="cellpose", device="cpu", diameter_px=17)
    ref = f"file:{PROJECT}/f2_s7.ome.tif"
    with_candidate = app.get_run(segment(app, ref, cellpose))
    assert with_candidate.engine is not None and with_candidate.engine.model_version == passing.version
    assert app.models().versions[-1].runs >= 1

    rolled = app.set_model_status(
        ModelStatusRequest(action="rollback", expected_revision=promoted.revision), client="pytest"
    )
    assert rolled.production == BASE_VERSION
    after = app.get_run(segment(app, ref, cellpose))
    assert after.engine is not None and after.engine.model_version == BASE_VERSION
    old = app.get_run(with_candidate.run_id)
    assert old.engine is not None and old.engine.model_version == passing.version  # stored runs keep theirs


def test_bioimageio_export_validates_and_passes_its_self_test(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, settings, job = trained
    assert job.version is not None
    info = app.export_model(job.version)
    package = settings.resolved_runs_dir / ".models" / "versions" / job.version / "bioimageio" / info.file
    assert package.is_file() and package.stat().st_size == info.bytes and sha256_file(package) == info.sha256
    assert info.validation == "valid-format"
    assert info.self_test.status == "passed" and info.self_test.mismatched_elements == 0
    assert app.model_version(job.version).export == info
    assert error_of(app.export_model, BASE_VERSION).code is ErrorCode.INVALID_ARGUMENT


def test_classifier_on_f2_objects_adds_the_class_column(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, _, _ = trained
    run_id = segment(app, f"file:{PROJECT}/f2_s8.ome.tif")
    table = app.measurements(run_id, columns=["label", "area_px"], limit=500)
    rows = sorted(table.rows, key=lambda r: float(r[1] or 0))
    assert len(rows) >= 2 * CLASSIFIER_MIN_EXAMPLES
    half = len(rows) // 2
    examples = [
        ClassifierExample(run_id=run_id, label=int(r[0] or 0), class_name="small" if i < half else "large")
        for i, r in enumerate(rows)
    ]
    too_few = ClassifierTrainRequest(name="size", classes=["small", "large"], examples=examples[:4] + examples[-9:])
    assert error_of(app.train_classifier, too_few).code is ErrorCode.INVALID_ARGUMENT

    version = app.train_classifier(
        ClassifierTrainRequest(name="size", classes=["small", "large"], examples=examples), client="pytest"
    )
    assert version.file.file == "model.skops" and version.threshold == 0.8
    assert sum(map(sum, version.confusion)) == version.held_out
    assert version.passed == (version.accuracy >= 0.8)
    assert app.classifiers()[0].classifier_id == version.classifier_id

    applied = app.apply_classifier(ClassifierApplyRequest(classifier_id=version.classifier_id, run_ids=[run_id]))
    fractions = applied.runs[0]
    assert fractions.total == len(rows) and sum(fractions.counts) == len(rows)
    assert abs(sum(fractions.fractions) - 1.0) < 1e-6
    page = app.measurements(run_id, columns=["label"], limit=500)
    assert page.classes is not None and page.classes.class_names == ["small", "large"]
    assert len(page.classes.values) == len(page.rows) and None not in page.classes.values
    assert app.class_fractions([run_id]) == [fractions]


def test_classifier_image_descriptors_need_the_analysed_image(
    trained: tuple[App, Settings, TrainingJob], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, _ = trained
    run_id = segment(app, f"file:{PROJECT}/f2_s8.ome.tif")
    table = app.measurements(run_id, columns=["label", "area_px"], limit=500)
    rows = sorted(table.rows, key=lambda r: float(r[1] or 0))
    half = len(rows) // 2
    examples = [
        ClassifierExample(run_id=run_id, label=int(r[0] or 0), class_name="small" if i < half else "large")
        for i, r in enumerate(rows)
    ]
    unknown = ClassifierTrainRequest(name="x", classes=["small", "large"], examples=examples, features=["roundness"])
    assert error_of(app.train_classifier, unknown).code is ErrorCode.INVALID_ARGUMENT
    full = app.train_classifier(ClassifierTrainRequest(name="all", classes=["small", "large"], examples=examples))
    assert full.features == list(classifier.DEFAULT_FEATURES)
    plain = app.train_classifier(
        ClassifierTrainRequest(
            name="table", classes=["small", "large"], examples=examples, features=["AREA_PX", "area_to_median"]
        )
    )
    assert plain.features == ["area_px", "area_to_median"]

    def missing(manifest: Any) -> Any:
        raise BiaError(ErrorCode.SOURCE_INVALID, "The source image is gone.", field="ref")

    monkeypatch.setattr(app, "_cached_plane", missing)
    refused = error_of(app.apply_classifier, ClassifierApplyRequest(classifier_id=full.classifier_id, run_ids=[run_id]))
    assert refused.code is ErrorCode.SOURCE_INVALID and refused.field == "run_ids"
    assert (
        "inscribed_ratio" in refused.message
        and run_id in refused.message
        and "measurement columns" in (refused.recovery or "")
    )
    retrain = ClassifierTrainRequest(name="all", classes=["small", "large"], examples=examples)
    assert error_of(app.train_classifier, retrain).field == "examples"
    # Classifiers on measurement columns and table descriptors do not read the image.
    applied = app.apply_classifier(ClassifierApplyRequest(classifier_id=plain.classifier_id, run_ids=[run_id]))
    assert applied.runs[0].total == len(rows)


def _size_examples(app: App, run_id: str) -> list[ClassifierExample]:
    table = app.measurements(run_id, columns=["label", "area_px"], limit=500)
    rows = sorted(table.rows, key=lambda r: float(r[1] or 0))
    half = len(rows) // 2
    return [
        ClassifierExample(run_id=run_id, label=int(r[0] or 0), class_name="small" if i < half else "large")
        for i, r in enumerate(rows)
    ]


def test_classifier_with_a_separate_held_out_set(trained: tuple[App, Settings, TrainingJob], tmp_path: Path) -> None:
    app, settings, _ = trained
    train_run = segment(app, f"file:{PROJECT}/f2_s8.ome.tif")
    held_run = segment(app, f"file:{PROJECT}/f2_s9.ome.tif")
    examples, held = _size_examples(app, train_run), _size_examples(app, held_run)
    features = ["area_px", "area_to_median"]

    version = app.train_classifier(
        ClassifierTrainRequest(
            name="split", classes=["small", "large"], examples=examples, held_out_examples=held, features=features
        )
    )
    assert version.held_out == len(held) == sum(map(sum, version.confusion))
    assert version.held_out_examples == held and version.examples == examples
    assert sum(version.examples_per_class.values()) == len(examples)
    assert app.classifier_version(version.classifier_id) == version
    default = app.train_classifier(
        ClassifierTrainRequest(name="share", classes=["small", "large"], examples=examples, features=features)
    )
    assert default.held_out_examples is None and default.held_out < len(examples)

    same_run = ClassifierTrainRequest(
        name="leak", classes=["small", "large"], examples=examples[1:], held_out_examples=examples[:1]
    )
    refused = error_of(app.train_classifier, same_run)
    assert refused.code is ErrorCode.INVALID_ARGUMENT and refused.field == "held_out_examples"
    assert train_run in refused.message
    other_class = [held[0].model_copy(update={"class_name": "huge"})]
    bad = ClassifierTrainRequest(name="x", classes=["small", "large"], examples=examples, held_out_examples=other_class)
    assert error_of(app.train_classifier, bad).field == "held_out_examples"
    with pytest.raises(ValueError):
        ClassifierTrainRequest(name="x", classes=["small", "large"], examples=examples, held_out_examples=[])

    def write(path: Path, items: list[ClassifierExample]) -> Path:
        lines = ["run_id,label,class,image"] + [f"{e.run_id},{e.label},{e.class_name},x" for e in items]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    env = {"BIA_HOME": str(settings.home)}
    args = ["classify", "train", str(write(tmp_path / "train.csv", examples)), "--name", "cli-split"]
    args += ["--features", ",".join(features), "--held-out", str(write(tmp_path / "held.csv", held))]
    result = runner.invoke(cli, [*args, "--json"], env=env)
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["held_out"] == len(held) and len(payload["held_out_examples"]) == len(held)
    human = runner.invoke(cli, args, env=env)
    assert human.exit_code == 0 and "separate held-out set" in human.stdout


# --------------------------------------------------------------------------- REST, CLI and MCP surfaces


def test_rest_routes_and_revision_conflict(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, settings, job = trained
    api = create_api(app, Settings(home=settings.home, web_dir=settings.home / "no-web"), mount_mcp=False)
    with TestClient(api, base_url=API) as client:
        training_set = client.get("/api/training/set", params={"project": PROJECT})
        assert training_set.status_code == 200 and training_set.json()["ready"] is True
        plan = client.post("/api/training/plan", json={"project": PROJECT})
        assert plan.status_code == 200 and plan.json()["training_set"]["val_count"] == 1
        assert client.get(f"/api/training/{job.training_id}").json()["state"] == "succeeded"
        models = client.get("/api/models").json()
        assert models["revision"] == app.registry_state().revision
        conflict = client.post(
            "/api/models/status",
            json={"action": "rollback", "expected_revision": models["revision"] - 1},
            headers={"Origin": API},
        )
        assert conflict.status_code == 409 and conflict.json()["code"] == "REVISION_CONFLICT"
        assert client.get("/api/models/v1").json()["version"] == "v1"
        unknown = client.get("/api/models/v99")
        assert unknown.status_code == 422 and unknown.json()["code"] == "INVALID_ARGUMENT"
        assert client.get("/api/active-learning").status_code == 200
        assert client.get("/api/training").json()[0]["training_id"].startswith("train_")


def test_cli_dry_run_and_registry_commands(trained: tuple[App, Settings, TrainingJob], tmp_path: Path) -> None:
    _, settings, _ = trained
    env = {"BIA_HOME": str(settings.home)}
    dry = runner.invoke(cli, ["train", "--project", PROJECT, "--dry-run", "--json"], env=env)
    assert dry.exit_code == 0, dry.output
    plan = json.loads(dry.stdout)
    assert plan["training_set"]["train_count"] == 2 and plan["base_version"]

    human = runner.invoke(cli, ["train", "--project", PROJECT, "--dry-run"], env=env)
    assert human.exit_code == 0 and "validation" in human.stdout

    registry = runner.invoke(cli, ["models", "registry", "--json"], env=env)
    assert registry.exit_code == 0 and json.loads(registry.stdout)["versions"][0]["version"] == "base"
    stale = runner.invoke(cli, ["models", "rollback", "--expected-revision", "0", "--json"], env=env)
    assert stale.exit_code == EXIT_CODE[ErrorCode.REVISION_CONFLICT] == 3
    assert json.loads(stale.stdout)["code"] == "REVISION_CONFLICT"

    empty = tmp_path / "empty-home"
    not_ready = runner.invoke(cli, ["train", "--json"], env={"BIA_HOME": str(empty)})
    assert not_ready.exit_code == EXIT_CODE[ErrorCode.INVALID_ARGUMENT] == 2
    shutil.rmtree(empty, ignore_errors=True)


@asynccontextmanager
async def _streams(pair: Any) -> AsyncIterator[Any]:
    yield pair


@asynccontextmanager
async def mcp_client(app: App) -> AsyncIterator[Client]:
    handle = build_mcp_server(app)
    async with (
        create_client_server_memory_streams() as (client_streams, server_streams),
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(handle.serve_streams, *server_streams)
        client = Client(
            _streams(client_streams),
            mode="legacy",
            cache=None,
            client_info=types.Implementation(name="pytest", version="1.0"),
        )
        async with client:
            yield client
        with anyio.fail_after(5):
            await server_streams[0].aclose()


def _text(result: types.CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    return block.text


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_mcp_models_tool_and_training_jobs(trained: tuple[App, Settings, TrainingJob]) -> None:
    app, _, job = trained
    async with mcp_client(app) as client:
        listed = await client.call_tool("models", {})
        assert not listed.is_error
        page = json.loads(_text(listed))
        assert page["production"] and page["versions"][0]["version"] == "base"
        print(f"\nmodels list result: {len(_text(listed).encode())} bytes")

        described = await client.call_tool("models", {"action": "describe", "version": "v1"})
        assert not described.is_error and json.loads(_text(described))["gate"]["rule"].startswith("Frozen")
        missing = await client.call_tool("models", {"action": "describe"})
        assert missing.is_error and "needs version" in _text(missing)

        status = await client.call_tool("job", {"job_id": job.training_id})
        assert not status.is_error and json.loads(_text(status))["state"] == "succeeded"
        cancel = await client.call_tool("job", {"job_id": job.training_id, "action": "cancel"})
        assert cancel.is_error and "stopped by their owner" in _text(cancel)
