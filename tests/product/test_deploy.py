"""Deploy & CI (task_0008): telemetry, compute targets, GitHub Actions status, run-store prune and logs.

GitHub responses are real recordings of public repositories
(``tests/fixtures/github_actions``) served through ``httpx.MockTransport``;
run-store tests use the real :class:`FsRunStore` on a temporary directory; API
and CLI tests run the real App.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from conftest import F2_REF, write_fake_run
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from bioimage_agent import logging_setup
from bioimage_agent.api import create_api
from bioimage_agent.app import App
from bioimage_agent.cli import cli
from bioimage_agent.deploy import K8S_COMMAND, detect_targets, environment_kind
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import PruneRequest, QueueStatus, SavedFilter, SegmentationParams, SegmentRequest
from bioimage_agent.engines.cellpose import CellposeEngine
from bioimage_agent.github_ci import GitHubCi, parse_run
from bioimage_agent.settings import Settings
from bioimage_agent.store import FsRunStore, FsSavedFilterStore
from bioimage_agent.telemetry import NvidiaSmi, TelemetrySampler, parse_nvidia_smi

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "github_actions"
BASE = "http://127.0.0.1:8765"
TOKEN = "ghp_test-token-never-logged"
MIB = 1024 * 1024
DAY = timedelta(days=1)

runner = CliRunner()


# ---------------------------------------------------------------------------- telemetry


SMI_3090 = "NVIDIA GeForce RTX 3090, 591.86, 24576, 1234, 41\n"


def test_parse_nvidia_smi_reads_the_first_gpu_in_mib_and_percent() -> None:
    sample = parse_nvidia_smi(SMI_3090 + "NVIDIA RTX A4000, 591.86, 16376, 0, 0\n")
    assert sample is not None
    assert sample.info.name == "NVIDIA GeForce RTX 3090"
    assert sample.info.driver_version == "591.86"
    assert sample.info.memory_total_bytes == 24576 * MIB
    assert sample.memory_used_bytes == 1234 * MIB and sample.percent == 41.0

    unsupported = parse_nvidia_smi("NVIDIA T4, 535.1, 15360, [N/A], [Not Supported]\n")
    assert unsupported is not None and unsupported.percent is None and unsupported.memory_used_bytes is None
    assert parse_nvidia_smi("") is None
    assert parse_nvidia_smi("No devices were found\n") is None


def test_nvidia_smi_reports_why_and_backs_off_after_a_failure() -> None:
    calls: list[list[str]] = []

    def failing(argv: list[str]) -> str:
        calls.append(argv)
        raise subprocess.TimeoutExpired(argv, 5)

    smi = NvidiaSmi("nvidia-smi", run=failing)
    assert smi.sample() is None and smi.reason == "nvidia-smi failed: TimeoutExpired"
    assert smi.sample() is None and len(calls) == 1  # retried only after GPU_RETRY_S
    assert calls[0][1].startswith("--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu")

    ok = NvidiaSmi("nvidia-smi", run=lambda argv: SMI_3090)
    sample = ok.sample()
    assert sample is not None and ok.reason is None

    empty = NvidiaSmi("nvidia-smi", run=lambda argv: "")
    assert empty.sample() is None and empty.reason == "nvidia-smi reported no GPU"


class FakeHost:
    """Host counters with fixed values (psutil itself is exercised by the App tests below)."""

    cpu_count = 24
    memory_total_bytes = 64 * 1024 * MIB

    def __init__(self) -> None:
        self.calls = 0

    def sample(self) -> tuple[float | None, int | None, float | None, float | None, float | None]:
        self.calls += 1
        return 10.0 + self.calls, 8 * 1024 * MIB, 1.0 * MIB, 2.0 * MIB, None


def _queue() -> QueueStatus:
    return QueueStatus(running=1, queued=3, capacity=8)


def test_sampler_keeps_a_bounded_history_and_columns() -> None:
    host = FakeHost()
    sampler = TelemetrySampler(
        queue=_queue,
        store_bytes=lambda: 4096,
        interval_s=1.0,
        history_s=5,
        gpu=NvidiaSmi("nvidia-smi", run=lambda argv: SMI_3090),
        host=host,  # type: ignore[arg-type]
    )
    for _ in range(20):
        sampler.sample_now()
    series = sampler.series(3600)
    assert len(series.t) == 6  # history_s / interval_s + 1
    assert series.cpu_percent == [25.0, 26.0, 27.0, 28.0, 29.0, 30.0]
    assert series.gpu_percent[-1] == 41.0 and series.gpu_memory_used_bytes[-1] == 1234 * MIB
    assert series.queue_running[-1] == 1 and series.queue_queued[-1] == 3 and series.store_bytes[-1] == 4096
    assert series.net_recv_bps[-1] is None
    info, reason = sampler.gpu
    assert info is not None and info.name == "NVIDIA GeForce RTX 3090" and reason is None
    assert sampler.cpu_count == 24


def test_sampler_without_gpu_gives_null_columns_and_a_reason() -> None:
    sampler = TelemetrySampler(
        queue=_queue,
        store_bytes=lambda: 0,
        gpu=NvidiaSmi(executable=""),
        host=FakeHost(),  # type: ignore[arg-type]
    )
    sampler.sample_now()
    series = sampler.series(300)
    assert series.gpu_percent == [None] and series.gpu_memory_used_bytes == [None]
    info, reason = sampler.gpu
    assert info is None and reason is not None and "nvidia-smi" in reason


def test_sampler_thread_samples_and_stops() -> None:
    sampler = TelemetrySampler(
        queue=_queue,
        store_bytes=lambda: 0,
        interval_s=1.0,
        gpu=NvidiaSmi(executable=""),
        host=FakeHost(),  # type: ignore[arg-type]
    )
    sampler.start()
    try:
        deadline = time.monotonic() + 5
        while not sampler.series(300).t and time.monotonic() < deadline:
            time.sleep(0.05)
        assert sampler.series(300).t
    finally:
        sampler.close()
    assert sampler._thread is None


# ---------------------------------------------------------------------------- compute targets


def _no_file(path: str) -> bool:
    return False


def _detect(environ: dict[str, str], exists: Callable[[str], bool] = _no_file, variant: str | None = None):
    return detect_targets(
        environ, exists=exists, read_text=lambda path: None, image_variant=variant, gpu_name="NVIDIA GeForce RTX 3090"
    )


def test_environment_kind_detection_order() -> None:
    assert environment_kind({}, _no_file) == "local"
    assert environment_kind({}, lambda p: p == "/.dockerenv") == "docker"
    assert environment_kind({}, lambda p: p == "/run/.containerenv") == "docker"
    assert environment_kind({"SLURM_JOB_ID": "42"}, lambda p: True) == "slurm"
    assert environment_kind({"KUBERNETES_SERVICE_HOST": "10.0.0.1", "SLURM_JOB_ID": "42"}, _no_file) == "kubernetes"


def test_detect_targets_marks_exactly_the_running_target_with_its_facts() -> None:
    local = _detect({})
    assert [t.kind for t in local.targets] == ["local", "docker", "kubernetes", "slurm"]
    assert [t.active for t in local.targets] == [True, False, False, False]
    assert local.targets[0].facts["gpu"] == "NVIDIA GeForce RTX 3090"
    assert local.targets[2].command == K8S_COMMAND
    assert "deploy/k8s/job.yaml" in local.targets[2].artifacts

    pod = _detect(
        {"KUBERNETES_SERVICE_HOST": "10.0.0.1", "POD_NAME": "bia-segment-x", "POD_NAMESPACE": "bia", "NODE_NAME": "n1"},
        variant="cpu",
    )
    assert pod.environment == "kubernetes" and pod.image_variant == "cpu"
    k8s = next(t for t in pod.targets if t.kind == "kubernetes")
    assert k8s.active and k8s.facts == {"pod": "bia-segment-x", "namespace": "bia", "node": "n1"}
    assert next(t for t in pod.targets if t.kind == "docker").facts == {"image": "bioimage-agent:cpu"}

    hpc = _detect(
        {
            "SLURM_JOB_ID": "77",
            "SLURM_JOB_PARTITION": "gpu",
            "SLURM_GPUS_ON_NODE": "1",
            "APPTAINER_CONTAINER": "/scratch/bia-cuda.sif",
        },
        variant="cuda",
    )
    slurm = next(t for t in hpc.targets if t.kind == "slurm")
    assert slurm.active and slurm.facts == {
        "job": "77",
        "partition": "gpu",
        "gpus": "1",
        "sif": "/scratch/bia-cuda.sif",
    }

    docker = _detect({}, exists=lambda p: p == "/.dockerenv", variant="weird")
    assert docker.image_variant is None
    assert next(t for t in docker.targets if t.kind == "docker").facts == {"image": "container"}


# ---------------------------------------------------------------------------- GitHub Actions


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Recorded:
    """Serves one recorded run (runs, jobs, artifacts) and remembers every request."""

    def __init__(self, fixture: dict[str, Any], *, status: int = 200) -> None:
        self.fixture = fixture
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "Bad credentials"})
        repo, path = self.fixture["repository"], request.url.path
        run_id = self.fixture["runs"]["workflow_runs"][0]["id"] if self.fixture["runs"]["workflow_runs"] else None
        if path == f"/repos/{repo}/actions/workflows/{self.fixture['workflow']}/runs":
            return httpx.Response(200, json=self.fixture["runs"])
        if path == f"/repos/{repo}/actions/runs/{run_id}/jobs":
            return httpx.Response(200, json=self.fixture["jobs"])
        if path == f"/repos/{repo}/actions/runs/{run_id}/artifacts":
            return httpx.Response(200, json=self.fixture["artifacts"])
        return httpx.Response(404, json={"message": "Not Found"})


def _ci(handler: Callable[[httpx.Request], httpx.Response], fixture: dict[str, Any], **kwargs: Any) -> GitHubCi:
    return GitHubCi(
        fixture["repository"],
        TOKEN,
        fixture["workflow"],
        offline=False,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_ci_status_from_a_recorded_run_with_matrix_jobs_and_an_artifact() -> None:
    fixture = _fixture("actions_upload_artifact_test.json")
    served = Recorded(fixture)
    status = _ci(served, fixture).status()
    assert status.state == "ok" and status.message is None and status.fetched_at is not None
    run = status.run
    assert run is not None
    assert (run.id, run.number, run.workflow, run.branch, run.event) == (37604537230, 607, "Test", "main", "push")
    assert run.status == "completed" and run.conclusion == "success"
    assert run.sha == "cf430e030ddbb5b0abf93d22962f4752f3646cd9"
    assert len(run.jobs) == 6 and all(j.conclusion == "success" for j in run.jobs)
    starts = [j.started_at for j in run.jobs]
    assert starts == sorted(starts)  # pipeline order is start order
    assert {j.name for j in run.jobs} >= {"Build (ubuntu-latest)", "Build (windows-latest)", "Merge"}
    assert all(j.duration_s is not None and j.duration_s >= 0 for j in run.jobs)
    assert [(a.name, a.size_bytes) for a in run.artifacts] == [("report.html", 1359)]

    first = served.requests[0]
    assert first.url.path == "/repos/actions/upload-artifact/actions/workflows/test.yml/runs"
    assert first.url.params["per_page"] == "1" and first.url.params["exclude_pull_requests"] == "true"
    assert first.headers["authorization"] == f"Bearer {TOKEN}"
    assert first.headers["x-github-api-version"] == "2022-11-28"
    assert first.headers["accept"] == "application/vnd.github+json"
    assert len(served.requests) == 3
    assert TOKEN not in status.model_dump_json()


def test_ci_status_is_cached_and_refreshable() -> None:
    fixture = _fixture("helm_kind_action_test.json")
    served = Recorded(fixture)
    ci = _ci(served, fixture)
    first = ci.status()
    assert first.run is not None and len(first.run.jobs) == 20 and first.run.artifacts == []
    assert ci.status() is first and len(served.requests) == 3
    ci.status(refresh=True)
    assert len(served.requests) == 6


def test_parse_run_handles_a_run_without_jobs() -> None:
    fixture = _fixture("helm_kind_action_test.json")
    run = parse_run(fixture["runs"]["workflow_runs"][0], {"jobs": []}, {"artifacts": []})
    assert run.jobs == [] and run.workflow == "Test"


def test_ci_not_configured_and_offline_make_no_request() -> None:
    fixture = _fixture("helm_kind_action_test.json")
    served = Recorded(fixture)
    missing_token = GitHubCi("helm/kind-action", None, "ci.yml", offline=False, transport=httpx.MockTransport(served))
    status = missing_token.status()
    assert status.state == "not_configured" and status.message is not None
    assert "BIA_GITHUB_TOKEN" in status.message and "BIA_GITHUB_REPO" not in status.message
    assert GitHubCi(None, None, "ci.yml", offline=False).status().message == (
        "Set BIA_GITHUB_REPO and BIA_GITHUB_TOKEN to show the latest GitHub Actions run."
    )
    offline = GitHubCi("helm/kind-action", TOKEN, "ci.yml", offline=True, transport=httpx.MockTransport(served))
    assert offline.status().state == "offline"
    assert served.requests == []


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, "GitHub refused the token (HTTP 401); it needs read access to Actions."),
        (403, "GitHub refused the token (HTTP 403); it needs read access to Actions."),
        (404, "GitHub has no repository helm/kind-action or no workflow test.yaml (HTTP 404)."),
        (502, "GitHub answered HTTP 502."),
    ],
)
def test_ci_http_errors_become_an_error_state_without_the_token(status_code: int, expected: str) -> None:
    fixture = _fixture("helm_kind_action_test.json")
    status = _ci(Recorded(fixture, status=status_code), fixture).status()
    assert status.state == "error" and status.message == expected and status.run is None
    assert TOKEN not in status.model_dump_json()


def test_ci_unreachable_and_empty_workflow(caplog: pytest.LogCaptureFixture) -> None:
    fixture = _fixture("helm_kind_action_test.json")

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with caplog.at_level(logging.WARNING, logger="bioimage_agent.github_ci"):
        status = _ci(refuse, fixture).status()
    assert status.state == "error" and status.message == "GitHub is unreachable (ConnectError)."
    assert TOKEN not in caplog.text

    empty = dict(fixture, runs={"total_count": 0, "workflow_runs": []})
    assert _ci(Recorded(empty), empty).status().message == "The workflow has no runs yet."


# ---------------------------------------------------------------------------- run store usage and prune


@pytest.fixture
def store(tmp_path: Path) -> Any:
    store = FsRunStore(tmp_path / "runs")
    yield store
    store.close()


def test_usage_splits_runs_logs_and_other_bytes(store: FsRunStore) -> None:
    run = write_fake_run(store)
    (store.root / "notes.txt").write_bytes(b"x" * 100)
    usage = store.usage()
    run_dir = store.root / run.run_id
    log = (run_dir / "run.log.jsonl").stat().st_size
    files = sum(p.stat().st_size for p in run_dir.rglob("*") if p.is_file())
    assert usage.run_count == 1 and usage.logs_bytes == log and usage.runs_bytes == files - log
    assert usage.other_bytes >= 100
    assert usage.total_bytes == usage.runs_bytes + usage.logs_bytes + usage.other_bytes
    assert usage.disk_total_bytes >= usage.disk_free_bytes > 0
    assert usage.oldest_run_at == run.created_at and usage.runs_dir == str(store.root)


def test_prune_keeps_parents_of_newer_runs_unless_forced(store: FsRunStore) -> None:
    now = datetime.now(UTC)
    old = write_fake_run(store, created_at=now - 10 * DAY)
    parent = write_fake_run(store, created_at=now - 9 * DAY)
    child = write_fake_run(store, created_at=now - DAY, parent_run=parent.run_id)
    grandparent = write_fake_run(store, created_at=now - 8 * DAY)
    old_child = write_fake_run(store, created_at=now - 7 * DAY, parent_run=grandparent.run_id)
    newest_child = write_fake_run(store, created_at=now, parent_run=old_child.run_id)
    cutoff = now - 5 * DAY

    r = store.prune(cutoff, dry_run=True, force=False)
    delete, kept, done, errors = r.delete, r.kept_parents, r.done, r.errors
    assert [c.run_id for c in delete] == [old.run_id]
    assert [c.run_id for c in kept] == [parent.run_id, grandparent.run_id, old_child.run_id]
    assert kept[0].children == [child.run_id] and kept[2].children == [newest_child.run_id]
    assert kept[1].children == [old_child.run_id]  # its child is old too, but kept by a newer grandchild
    assert done == [] and errors == []
    assert (store.root / old.run_id).is_dir()  # a dry run deletes nothing

    r = store.prune(cutoff, dry_run=False, force=False)
    delete, kept, done, errors = r.delete, r.kept_parents, r.done, r.errors
    assert done == [old.run_id] and errors == []
    assert not (store.root / old.run_id).exists()
    assert all((store.root / r.run_id).is_dir() for r in (parent, child, grandparent, old_child, newest_child))
    with pytest.raises(BiaError):
        store.get(old.run_id)
    assert not any(store.partial_dir.glob(".prune-*"))

    r = store.prune(cutoff, dry_run=False, force=True)
    delete, kept, done, errors = r.delete, r.kept_parents, r.done, r.errors
    assert sorted(done) == sorted([parent.run_id, grandparent.run_id, old_child.run_id]) and kept == []
    assert sorted(p.name for p in store.root.iterdir() if p.name.startswith("run_")) == sorted(
        [child.run_id, newest_child.run_id]
    )


def test_prune_never_touches_protected_runs_or_anything_but_run_directories(store: FsRunStore) -> None:
    now = datetime.now(UTC)
    protected = write_fake_run(store, created_at=now - 10 * DAY)
    other = write_fake_run(store, created_at=now - 10 * DAY)
    (store.root / "keep-me").mkdir()
    (store.root / "keep-me" / "file.txt").write_text("not a run", encoding="utf-8")
    r = store.prune(now, dry_run=False, force=True, protected=frozenset({protected.run_id}))
    assert r.done == [other.run_id] and [c.run_id for c in r.delete] == [other.run_id] and r.kept_parents == []
    assert [c.run_id for c in r.kept_active] == [protected.run_id]  # reported, so the UI can say why
    assert (store.root / protected.run_id).is_dir()
    assert (store.root / "keep-me" / "file.txt").is_file()
    assert (store.root / ".jobs").is_dir() and (store.root / ".owners").is_dir()


def test_prune_removes_the_saved_filters_of_deleted_runs_only(store: FsRunStore) -> None:
    now = datetime.now(UTC)
    old = write_fake_run(store, created_at=now - 10 * DAY)
    new = write_fake_run(store, created_at=now)
    filters = FsSavedFilterStore(store.root)
    saved = SavedFilter(name="big", filter="area_um2 > 30", created_at=now, updated_at=now)
    for run in (old, new):
        filters.update(run.run_id, lambda items: [*items, saved])
    assert store.prune(now - 5 * DAY, dry_run=False, force=False).done == [old.run_id]
    assert not (filters.root / f"{old.run_id}.json").exists()
    assert filters.get(new.run_id).items == [saved]


def test_prune_refuses_a_run_directory_that_is_a_link(store: FsRunStore, tmp_path: Path) -> None:
    run = write_fake_run(store, created_at=datetime.now(UTC) - 10 * DAY)
    outside = tmp_path / "outside"
    run_dir = store.root / run.run_id
    run_dir.rename(outside)
    try:
        os.symlink(outside, run_dir, target_is_directory=True)
    except OSError:
        outside.rename(run_dir)
        pytest.skip("creating directory symlinks needs a privilege on this machine")
    r = store.prune(datetime.now(UTC), dry_run=False, force=True)
    assert run.run_id not in [c.run_id for c in r.delete] and r.done == []  # a link is not a run directory
    assert (outside / "manifest.json").is_file()  # the link target outside the store is untouched


def test_prune_leaves_a_junction_out_of_the_preview_and_the_deletion(store: FsRunStore, tmp_path: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("directory junctions exist only on Windows")
    run = write_fake_run(store, created_at=datetime.now(UTC) - 10 * DAY)
    outside = tmp_path / "outside"
    run_dir = store.root / run.run_id
    run_dir.rename(outside)
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(run_dir), str(outside)], capture_output=True, check=False)
    assert made.returncode == 0, made.stderr
    try:
        store.refresh()
        preview = store.prune(datetime.now(UTC), dry_run=True, force=True)
        assert preview.delete == [] and preview.errors == []  # not listed as "would delete"
        applied = store.prune(datetime.now(UTC), dry_run=False, force=True)
        assert applied.done == [] and applied.errors == []
        assert (outside / "manifest.json").is_file()
    finally:
        os.rmdir(run_dir)  # removes the junction itself, never its target


def test_prune_with_run_ids_deletes_only_the_previewed_runs(store: FsRunStore) -> None:
    now = datetime.now(UTC)
    a = write_fake_run(store, created_at=now - 3 * DAY)
    b = write_fake_run(store, created_at=now - 2 * DAY)
    preview = store.prune(now - DAY, dry_run=True, force=False)
    assert [c.run_id for c in preview.delete] == [a.run_id, b.run_id]
    # After the preview: a run that now also qualifies, and a child of a previewed run that is not.
    late = write_fake_run(store, created_at=now - 2 * DAY)
    child = write_fake_run(store, created_at=now - 2 * DAY, parent_run=b.run_id)
    applied = store.prune(now, dry_run=False, force=False, only=frozenset({a.run_id, b.run_id}))
    assert applied.done == [a.run_id]  # late was never shown; b is the parent of the unlisted child
    assert [c.run_id for c in applied.kept_parents] == [b.run_id] and applied.kept_parents[0].children == [child.run_id]
    assert all((store.root / r.run_id).is_dir() for r in (b, late, child))


# ---------------------------------------------------------------------------- App, REST and CLI


def _child_request(parent_run: str) -> SegmentRequest:
    return SegmentRequest(ref=F2_REF, params=SegmentationParams(engine="baseline"), parent_run=parent_run)


def test_prune_keeps_parents_of_jobs_queued_by_another_process(
    make_app: Callable[..., App], bia_settings: Settings
) -> None:
    server = make_app(start_worker=False)  # its jobs stay queued
    cli_app = make_app(start_worker=False)  # a second App on the same store, as `bia runs prune` builds
    parent = write_fake_run(server._store, created_at=datetime.now(UTC) - 10 * DAY)
    job = server.start_segmentation(_child_request(parent.run_id))
    assert job.state == "queued"

    report = cli_app.prune_runs(PruneRequest(older_than_days=1, dry_run=False))
    assert report.deleted == [] and report.would_delete_count == 0
    assert [c.run_id for c in report.kept_active] == [parent.run_id]
    assert (server._store.root / parent.run_id).is_dir()
    assert server.prune_runs(PruneRequest(older_than_days=1)).kept_active[0].run_id == parent.run_id

    server.job(job.job_id, "cancel")
    assert cli_app.prune_runs(PruneRequest(older_than_days=1, dry_run=False)).deleted == [parent.run_id]


def test_a_child_job_is_refused_when_another_process_pruned_its_parent(make_app: Callable[..., App]) -> None:
    server = make_app(start_worker=False)
    cli_app = make_app(start_worker=False)
    parent = write_fake_run(server._store, created_at=datetime.now(UTC) - 10 * DAY)
    assert server._store.exists(parent.run_id)  # indexed by the server
    assert cli_app.prune_runs(PruneRequest(older_than_days=1, dry_run=False)).deleted == [parent.run_id]
    with pytest.raises(BiaError) as gone:
        server.start_segmentation(_child_request(parent.run_id))
    assert gone.value.code is ErrorCode.RUN_NOT_FOUND and gone.value.field == "parent_run"
    assert server.list_jobs() == []


def test_prune_publishes_run_deleted_here_and_in_other_processes(make_app: Callable[..., App]) -> None:
    server = make_app(start_worker=False)
    cli_app = make_app(start_worker=False)
    old = [write_fake_run(server._store, created_at=datetime.now(UTC) - 10 * DAY) for _ in range(2)]
    server._store.refresh()
    cli_app._store.refresh()
    since = server.events.last_seq

    deleted = cli_app.prune_runs(PruneRequest(older_than_days=1, dry_run=False, run_ids=[old[0].run_id])).deleted
    assert deleted == [old[0].run_id]
    local = [e for e in cli_app.events.replay(0) if e.type == "run.deleted"]
    assert [e.data["run_ids"] for e in local] == [[old[0].run_id]]
    server._store.refresh()  # one tick of the server's store watcher
    seen = [e for e in server.events.replay(since) if e.type == "run.deleted"]
    assert [e.data["run_ids"] for e in seen] == [[old[0].run_id]]
    assert [r.run_id for r in server.list_runs().items] == [old[1].run_id]


def test_cuda_runs_record_the_gpu_driver_and_cuda_libraries(bia_settings: Settings) -> None:
    cuda = SimpleNamespace(
        current_device=lambda: 0,
        get_device_capability=lambda index: (8, 6),
        get_device_name=lambda index: "NVIDIA GeForce RTX 3090",
    )
    torch = SimpleNamespace(
        cuda=cuda,
        version=SimpleNamespace(cuda="13.2"),
        backends=SimpleNamespace(cudnn=SimpleNamespace(version=lambda: 92600)),
    )
    calls: list[int] = []

    def driver() -> str:
        calls.append(1)
        return "591.86"

    engine = CellposeEngine(bia_settings, gpu_driver=driver)
    expected = {
        "name": "NVIDIA GeForce RTX 3090",
        "compute_capability": "8.6",
        "driver_version": "591.86",
        "cuda_runtime": "13.2",
        "cudnn": 92600,
    }
    assert engine._gpu(torch) == expected and engine._gpu(torch) == expected
    assert calls == [1]  # nvidia-smi runs once per process, not per run


def test_app_deploy_telemetry_prune_and_ci(make_app: Callable[..., App]) -> None:
    app = make_app(start_worker=False)
    telemetry = app.telemetry(300)
    assert telemetry.window_s == 300 and len(telemetry.series.t) == 1
    assert telemetry.cpu_count >= 1 and telemetry.memory_total_bytes > 0
    assert telemetry.series.memory_used_bytes[0] is not None
    assert telemetry.queue.running == 0 and telemetry.queue.est_clear_s == 0.0
    assert (telemetry.gpu is None) == (telemetry.gpu_reason is not None)
    with pytest.raises(BiaError) as invalid:
        app.telemetry(60)
    assert invalid.value.code is ErrorCode.INVALID_ARGUMENT and invalid.value.field == "window_s"

    info = app.deploy_info()
    assert sum(t.active for t in info.targets) == 1
    assert app.ci_status().state == "not_configured"

    now = datetime.now(UTC)
    old = write_fake_run(app._store, created_at=now - 40 * DAY)
    new = write_fake_run(app._store, created_at=now)
    preview = app.prune_runs(PruneRequest(older_than_days=30))
    assert preview.dry_run and preview.would_delete_count == 1 and preview.deleted == []
    assert preview.bytes_freed > 0 and preview.runs_dir == str(app._store.root)
    assert app.store_usage().run_count == 2
    applied = app.prune_runs(PruneRequest(older_than_days=30, dry_run=False))
    assert applied.deleted == [old.run_id] and applied.would_delete_count == 1
    assert app.store_usage().run_count == 1  # the usage cache is dropped after a real prune
    assert [r.run_id for r in app.list_runs().items] == [new.run_id]


def test_app_environment_comes_from_the_composition_root(make_app: Callable[..., App]) -> None:
    app = make_app(start_worker=False, environ={"KUBERNETES_SERVICE_HOST": "10.0.0.1", "POD_NAME": "bia-0"})
    info = app.deploy_info()
    assert info.environment == "kubernetes"
    assert next(t for t in info.targets if t.active).facts["pod"] == "bia-0"


def test_rest_routes_of_the_deploy_tab(make_app: Callable[..., App], bia_settings: Settings) -> None:
    app = make_app(start_worker=False)
    write_fake_run(app._store, created_at=datetime.now(UTC) - 3 * DAY)
    logging_setup.configure_logging("INFO")
    logging.getLogger("bioimage_agent.test_deploy").warning("ring check", extra={"run_id": "run_x"})
    with TestClient(create_api(app, bia_settings, mount_mcp=False), base_url=BASE) as client:
        deploy = client.get("/api/deploy")
        assert deploy.status_code == 200 and len(deploy.json()["targets"]) == 4

        telemetry = client.get("/api/telemetry", params={"window_s": 900})
        assert telemetry.status_code == 200
        body = telemetry.json()
        assert body["window_s"] == 900 and len(body["series"]["t"]) >= 1 and body["queue"]["capacity"] >= 1
        bad = client.get("/api/telemetry", params={"window_s": 61})
        assert bad.status_code == 422 and bad.json()["code"] == "INVALID_ARGUMENT" and bad.json()["field"] == "window_s"

        usage = client.get("/api/store/usage")
        assert usage.status_code == 200 and usage.json()["run_count"] == 1

        preview = client.post("/api/runs/prune", json={"older_than_days": 1})
        assert preview.status_code == 200
        assert preview.json()["dry_run"] is True and preview.json()["would_delete_count"] == 1
        invalid = client.post("/api/runs/prune", json={"older_than_days": -1})
        assert invalid.status_code == 422 and invalid.json()["field"] == "older_than_days"
        applied = client.post("/api/runs/prune", json={"older_than_days": 1, "dry_run": False})
        assert applied.status_code == 200 and len(applied.json()["deleted"]) == 1

        logs = client.get("/api/logs", params={"limit": 50, "level": "WARNING"})
        assert logs.status_code == 200
        page = logs.json()
        assert page["capacity"] == logging_setup.LOG_BUFFER_RECORDS
        assert all(item["level"] in ("WARNING", "ERROR", "CRITICAL") for item in page["items"])
        mine = [i for i in page["items"] if i["message"] == "ring check"]
        assert mine and mine[-1]["fields"]["run_id"] == "run_x" and mine[-1]["logger"] == "bioimage_agent.test_deploy"

        ci = client.get("/api/ci")
        assert ci.status_code == 200 and ci.json()["state"] == "not_configured"


def test_log_ring_filters_by_level_and_bounds_the_page() -> None:
    ring = logging_setup._RingHandler(3)
    log = logging.getLogger("bioimage_agent.ring_test")
    for level, text in [(logging.DEBUG, "d"), (logging.INFO, "i"), (logging.WARNING, "w"), (logging.ERROR, "e")]:
        ring.handle(log.makeRecord(log.name, level, __file__, 1, text, (), None))
    page = ring.page(10, "DEBUG")
    assert [i.message for i in page.items] == ["i", "w", "e"] and page.dropped == 1
    assert [i.seq for i in page.items] == [2, 3, 4]
    assert [i.message for i in ring.page(10, "WARNING").items] == ["w", "e"]
    assert [i.message for i in ring.page(1, "INFO").items] == ["e"]
    secret = log.makeRecord(log.name, logging.INFO, __file__, 1, "GET /?token=abc123 200", (), None)
    ring.handle(secret)
    assert "abc123" not in ring.page(1, "INFO").items[0].message

    access = logging.getLogger("uvicorn.access")
    args_ok = ("127.0.0.1:5000", "GET", "/api/telemetry?window_s=900", "1.1", 200)
    args_bad = ("127.0.0.1:5000", "GET", "/api/runs/x?token=abc", "1.1", 404)
    ring.handle(access.makeRecord(access.name, logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', args_ok, None))
    ring.handle(access.makeRecord(access.name, logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', args_bad, None))
    newest = ring.page(1, "INFO").items[0]
    assert newest.message == "GET /api/runs/x?token=*** 404" and newest.fields["status"] == 404
    assert all("telemetry" not in i.message for i in ring.page(10, "DEBUG").items)  # routine polling left out


def test_cli_runs_prune_is_a_dry_run_until_apply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("BIA_HOME", str(tmp_path))
    monkeypatch.setenv("BIA_OFFLINE", "true")
    store = FsRunStore(Settings().resolved_runs_dir)
    now = datetime.now(UTC)
    parent = write_fake_run(store, created_at=now - 20 * DAY)
    child = write_fake_run(store, created_at=now, parent_run=parent.run_id)
    old = write_fake_run(store, created_at=now - 30 * DAY)
    store.close()

    listed = runner.invoke(cli, ["runs", "--json"])
    assert listed.exit_code == 0, listed.output
    assert len(json.loads(listed.stdout)["items"]) == 3

    dry = runner.invoke(cli, ["runs", "prune", "--older-than", "10", "--json"])
    assert dry.exit_code == 0, dry.output
    report = json.loads(dry.stdout)
    assert report["dry_run"] is True and [c["run_id"] for c in report["would_delete"]] == [old.run_id]
    assert [c["run_id"] for c in report["kept_parents"]] == [parent.run_id]
    assert (Settings().resolved_runs_dir / old.run_id).is_dir()

    human = runner.invoke(cli, ["runs", "prune", "--older-than", "10"])
    assert human.exit_code == 0
    assert "would delete 1" in human.stdout and f"kept {parent.run_id}: parent of {child.run_id}" in human.stdout
    assert "repeat with --apply" in human.stdout

    applied = runner.invoke(cli, ["runs", "prune", "--older-than", "10", "--apply", "--json"])
    assert applied.exit_code == 0, applied.output
    assert json.loads(applied.stdout)["deleted"] == [old.run_id]
    forced = runner.invoke(cli, ["runs", "prune", "--older-than", "10", "--apply", "--force", "--json"])
    assert json.loads(forced.stdout)["deleted"] == [parent.run_id]
    remaining = sorted(p.name for p in Settings().resolved_runs_dir.iterdir() if p.name.startswith("run_"))
    assert remaining == [child.run_id]

    refused = runner.invoke(cli, ["runs", "prune", "--older-than", "-1"])
    assert refused.exit_code != 0


# ---------------------------------------------------------------------------- deployment files


def _lock_script() -> Any:
    spec = importlib.util.spec_from_file_location("lock_cuda_layer", ROOT / "scripts" / "lock_cuda_layer.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cuda_layer_check_requires_the_pytorch_index_in_the_image_install() -> None:
    lock = _lock_script()
    layer = (ROOT / "docker" / "cuda" / "requirements-cu132.txt").read_text("utf-8")
    dockerfile = (ROOT / "docker" / "Dockerfile.cuda").read_text("utf-8")
    locked = {"torch": "2.15.0+cpu"}
    assert lock.check(layer, locked, dockerfile) == []
    # The install of the first CUDA Dockerfile: torch+cu132 exists only on the PyTorch index.
    without_index = dockerfile.replace(" ".join(lock.INDEX_ARGS), "")
    problems = lock.check(layer, locked, without_index)
    assert len(problems) == 1 and "--extra-index-url https://download.pytorch.org/whl/cu132" in problems[0]


def test_hpc_scripts_are_checked_out_with_lf() -> None:
    files = ["deploy/slurm/segment.sbatch", "deploy/apptainer.def"]
    out = subprocess.run(
        ["git", "check-attr", "eol", "--", *files], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert out.stdout.splitlines() == [f"{f}: eol: lf" for f in files]
    assert all(b"\r" not in (ROOT / f).read_bytes() for f in files)


SBATCH_ARRAY = re.compile(r'(?<!\+)"\$\{(\w+)\[@\]\}"')


def test_sbatch_expands_arrays_safely_under_set_u_on_old_bash() -> None:
    """bash < 4.4 (RHEL 7: 4.2) treats an empty "${a[@]}" as unbound under `set -u`."""
    text = (ROOT / "deploy" / "slurm" / "segment.sbatch").read_text("utf-8")
    bare = [
        m.group(0)
        for m in SBATCH_ARRAY.finditer(text)
        if f'${{{m.group(1)}[@]+"' not in text[m.start() - 20 : m.start()]
    ]
    assert bare == []


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None, reason="needs a POSIX bash")
@pytest.mark.parametrize(
    ("env", "expected"),
    [
        (
            {},
            "run --bind {w}/runs:/runs,{w}/data:/data --env BIA_DEVICE=auto {w}/bia-cpu.sif segment idr:1 "
            "--engine cellpose --json",
        ),
        (
            {"CUDA_VISIBLE_DEVICES": "0", "BIA_EXTRA_ARGS": "--channel 1 --level 2"},
            "run --nv --bind {w}/runs:/runs,{w}/data:/data --env BIA_DEVICE=auto {w}/bia-cpu.sif segment idr:1 "
            "--engine cellpose --channel 1 --level 2 --json",
        ),
    ],
)
def test_sbatch_runs_with_a_stub_apptainer(tmp_path: Path, env: dict[str, str], expected: str) -> None:
    work = tmp_path / "work"
    bin_dir = tmp_path / "bin"
    work.mkdir()
    bin_dir.mkdir()
    (work / "bia-cpu.sif").write_bytes(b"")
    stub = bin_dir / "apptainer"
    stub.write_bytes(b'#!/usr/bin/env bash\necho "$*" >> "$BIA_TEST_LOG"\n')
    stub.chmod(0o755)
    log = tmp_path / "calls.log"
    script = (ROOT / "deploy" / "slurm" / "segment.sbatch").as_posix()
    w = work.as_posix()
    clean = {k: v for k, v in os.environ.items() if k not in ("CUDA_VISIBLE_DEVICES", "SLURM_GPUS_ON_NODE")}
    environ = {
        **clean,
        **env,
        "PATH": f"{bin_dir}{os.pathsep}{clean.get('PATH', '')}",
        "BIA_REF": "idr:1",
        "BIA_WORK_DIR": w,
        "BIA_TEST_LOG": str(log),
    }
    done = subprocess.run(["bash", script], env=environ, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert log.read_text("utf-8").strip() == expected.format(w=w)
