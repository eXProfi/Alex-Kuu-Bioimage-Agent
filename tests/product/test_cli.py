"""``bia`` CLI: exit codes, --json output, job waiting, serve/mcp wiring, schema export and JSON logging.

Commands run through Typer's CliRunner against a small in-memory App double;
``serve`` is exercised with a real uvicorn server on a free port.
"""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import sys
import threading
import types
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from bioimage_agent import cli as cli_module
from bioimage_agent.cli import EXIT_NOT_IDENTICAL, cli, launch_url, run_server
from bioimage_agent.domain.errors import EXIT_CODE, BiaError, ErrorCode, ErrorPayload
from bioimage_agent.domain.types import (
    AssistantStatus,
    ChannelInfo,
    ColumnSummary,
    EngineDescriptor,
    EnvironmentRecord,
    ImageMetadata,
    InputRecord,
    JobInfo,
    LevelInfo,
    MeasurementsPage,
    PixelSize,
    PlaneSelection,
    QueueStatus,
    ReproduceReport,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
    StatusInfo,
)
from bioimage_agent.events import EventBus
from bioimage_agent.logging_setup import JsonFormatter, configure_logging, redact
from bioimage_agent.settings import Settings

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
RUN_ID = "run_20261209T120000Z_0123abcd"
NEW_RUN = "run_20261209T120100Z_89abcdef"
JOB_ID = "job_0123456789ab"
REF = "file:demo/f2_synthetic.ome.tif"

runner = CliRunner()


def make_job(state: str, *, error: ErrorPayload | None = None, stage: str | None = None) -> JobInfo:
    return JobInfo(
        job_id=JOB_ID,
        state=state,
        stage=stage,
        run_id=NEW_RUN,
        ref=REF,
        plane=PlaneSelection(),
        engine="baseline",
        client="cli",
        created_at=NOW,
        object_count=12 if state == "succeeded" else None,
        error=error,
    )


class FakeApp:
    """In-memory App double: scripted job states, recorded calls, injectable failures."""

    def __init__(self) -> None:
        self.events = EventBus()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.fail: dict[str, BaseException] = {}
        self.job_states: list[JobInfo] = [make_job("running", stage="segment"), make_job("succeeded")]
        self.identical = True
        self.closed = False

    def _enter(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.calls.append((name, args, kwargs))
        if name in self.fail:
            raise self.fail[name]

    def close(self) -> None:
        self.closed = True

    def assistant_status(self) -> AssistantStatus:
        self._enter("assistant_status")
        return AssistantStatus(
            configured=False, hint="Set BIA_AGENT_PROVIDER.", client="studio-assistant", connected=False
        )

    def status(self) -> StatusInfo:
        self._enter("status")
        return StatusInfo(
            version="0.1.0",
            ready=True,
            device="cpu",
            engines=[EngineDescriptor(name="baseline", version="1", models=["otsu-watershed"], available=True)],
            queue=QueueStatus(running=0, queued=0, capacity=8),
            mcp_clients=0,
            run_count=0,
            store_bytes=0,
            data_root="data",
            runs_dir="runs",
            offline=True,
            mcp_stdio_command=["python", "-m", "bioimage_agent", "mcp", "--server-url", "http://127.0.0.1:8765"],
        )

    def inspect_image(self, ref: str) -> ImageMetadata:
        self._enter("inspect_image", ref)
        return ImageMetadata(
            ref=ref,
            name="f2_synthetic.ome.tif",
            source="file",
            format="ome-tiff",
            original_axes="yx",
            size_t=1,
            size_c=1,
            size_z=1,
            size_y=256,
            size_x=256,
            dtype="uint16",
            levels=[LevelInfo(level=0, size_x=256, size_y=256, size_z=1, downsample=1)],
            channels=[ChannelInfo(index=0, name="DNA", color="#22D3EE")],
            pixel_size=PixelSize(x=0.5, y=0.5),
        )

    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo:
        self._enter("start_segmentation", request, client=client)
        return make_job("queued")

    def reproduce(self, run_id: str, client: str | None = None) -> JobInfo:
        self._enter("reproduce", run_id, client=client)
        return make_job("queued")

    def job(self, job_id: str, action: str = "status", timeout_s: float = 30.0) -> JobInfo:
        self._enter("job", job_id, action, timeout_s)
        if action == "cancel":
            return make_job("cancelled")
        return self.job_states.pop(0) if len(self.job_states) > 1 else self.job_states[0]

    def list_jobs(self) -> list[JobInfo]:
        self._enter("list_jobs")
        return [make_job("queued")]

    def get_run(self, run_id: str) -> RunManifest:
        self._enter("get_run", run_id)
        return RunManifest(
            run_id=run_id,
            status="succeeded",
            created_at=NOW,
            finished_at=NOW,
            input=InputRecord(
                ref=REF,
                name="f2_synthetic.ome.tif",
                format="ome-tiff",
                plane=PlaneSelection(),
                z_resolved=0,
                shape=(256, 256),
                dtype="uint16",
                downsample=1,
                array_sha256="0" * 64,
                pixel_size=None,
            ),
            params=SegmentationParams(engine="baseline"),
            environment=EnvironmentRecord(python="3.12", platform="test", packages={}),
            object_count=2,
        )

    def measurements(self, run_id: str, **kwargs: Any) -> MeasurementsPage:
        self._enter("measurements", run_id, **kwargs)
        return MeasurementsPage(
            run_id=run_id,
            total=2,
            matched=2,
            units_available=False,
            summary=[ColumnSummary(column="area_px", min=10, max=20, mean=15, median=15)],
            columns=["label", "area_px"],
            rows=[[1, 10], [2, 20]],
        )

    def reproduce_report(self, original_run: str, new_run: str) -> ReproduceReport:
        self._enter("reproduce_report", original_run, new_run)
        return ReproduceReport(
            original_run=original_run,
            new_run=new_run,
            original_labels_sha256="a" * 64,
            new_labels_sha256="a" * 64 if self.identical else "b" * 64,
            identical=self.identical,
        )

    def ensure_demo_data(self) -> list[str]:
        self._enter("ensure_demo_data")
        return [REF]


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """No BIA_* leakage from the developer environment; restore root logging afterwards."""
    for name in [n for n in list(__import__("os").environ) if n.upper().startswith("BIA_")]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BIA_HOME", str(tmp_path / "home"))
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeApp:
    app = FakeApp()
    builds: list[dict[str, Any]] = []

    def build(settings: Settings, *, start_worker: bool, watch_store: bool = False) -> FakeApp:
        builds.append({"start_worker": start_worker, "watch_store": watch_store, "settings": settings})
        return app

    monkeypatch.setattr(cli_module, "_build_app", build)
    app.builds = builds  # type: ignore[attr-defined]
    return app


def install_fake_mcp(monkeypatch: pytest.MonkeyPatch, **attributes: Any) -> types.ModuleType:
    module = types.ModuleType("bioimage_agent.mcp_server")
    for name, value in attributes.items():
        setattr(module, name, value)
    monkeypatch.setitem(sys.modules, "bioimage_agent.mcp_server", module)
    return module


# ---------------------------------------------------------------------------- output and exit codes


def test_inspect_json_prints_domain_model(fake: FakeApp) -> None:
    result = runner.invoke(cli, ["inspect", REF, "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert ImageMetadata.model_validate(data).ref == REF
    assert data["pixel_size"]["unit"] == "µm"
    assert fake.builds[0]["start_worker"] is False and fake.closed  # type: ignore[attr-defined]


def test_human_output_for_inspect_and_show(fake: FakeApp) -> None:
    inspected = runner.invoke(cli, ["inspect", REF])
    assert inspected.exit_code == 0 and "pixel size: 0.5 × 0.5 µm" in inspected.stdout
    shown = runner.invoke(cli, ["show", RUN_ID, "--filter", "area_px > 5"])
    assert shown.exit_code == 0, shown.output
    assert "label" in shown.stdout and "area_px" in shown.stdout
    _, _, kwargs = fake.calls[-1]
    assert kwargs["filter"] == "area_px > 5"
    assert all(not c.endswith(("_um", "_um2")) for c in kwargs["columns"])  # run without pixel size


@pytest.mark.parametrize(
    "code",
    [ErrorCode.SOURCE_FORBIDDEN, ErrorCode.INVALID_ARGUMENT, ErrorCode.MODEL_UNAVAILABLE, ErrorCode.BUSY],
)
def test_bia_error_exit_code_and_payload(fake: FakeApp, code: ErrorCode) -> None:
    fake.fail["inspect_image"] = BiaError(code, "nope", field="ref")
    as_json = runner.invoke(cli, ["inspect", "zarr:https://evil.example/a.zarr", "--json"])
    assert as_json.exit_code == EXIT_CODE[code]
    assert ErrorPayload.model_validate_json(as_json.stdout).code is code
    human = runner.invoke(cli, ["inspect", "zarr:https://evil.example/a.zarr"])
    assert human.exit_code == EXIT_CODE[code]
    assert f"error {code.value}: nope" in human.stderr and "field: ref" in human.stderr


def test_unexpected_failure_exits_with_internal_code(fake: FakeApp) -> None:
    fake.fail["list_jobs"] = RuntimeError("disk vanished")
    result = runner.invoke(cli, ["jobs", "--json"])
    assert result.exit_code == EXIT_CODE[ErrorCode.INTERNAL]
    assert json.loads(result.stdout)["code"] == "INTERNAL"


def test_invalid_configuration_is_a_usage_error(fake: FakeApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BIA_PORT", "not-a-port")
    result = runner.invoke(cli, ["jobs"])
    assert result.exit_code == 2
    assert "BIA_PORT" in result.stderr


@pytest.mark.parametrize("value", ["A.example, b.example", '["a.example", "B.example"]'])
def test_allowed_hosts_accept_a_comma_list_or_a_json_list(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("BIA_ALLOWED_HOSTS", value)  # README documents the comma form; the launcher passes JSON
    assert Settings().allowed_hosts == ("a.example", "b.example")


def test_import_labels_refuses_an_oversize_file_before_reading_it(fake: FakeApp, tmp_path: Path) -> None:
    fake.settings = Settings(max_labels_upload_bytes=1024 * 1024)  # type: ignore[attr-defined]
    big = tmp_path / "big.tif"
    big.write_bytes(b"\0" * (1024 * 1024 + 1))
    result = runner.invoke(cli, ["import-labels", RUN_ID, str(big), "--json"])
    assert result.exit_code == EXIT_CODE[ErrorCode.INPUT_TOO_LARGE]
    payload = ErrorPayload.model_validate_json(result.stdout)
    assert (payload.code, payload.field) == (ErrorCode.INPUT_TOO_LARGE, "file")
    assert payload.recovery == "Save the labels compressed (OME-TIFF with zlib) or as uint16/uint32."
    assert not [c for c in fake.calls if c[0] == "import_labels"]


# ---------------------------------------------------------------------------- segment and reproduce


@pytest.mark.parametrize(("z_option", "expected"), [("mid", None), ("max", "max"), ("7", 7)])
def test_segment_waits_and_maps_plane(fake: FakeApp, z_option: str, expected: Any) -> None:
    result = runner.invoke(cli, ["segment", REF, "--z", z_option, "--engine", "baseline", "--diameter", "12"])
    assert result.exit_code == 0, result.output
    name, (request,), kwargs = fake.calls[0]
    assert name == "start_segmentation" and kwargs == {"client": "cli"}
    assert request.plane.z == expected
    assert request.params.engine == "baseline" and request.params.diameter_px == 12
    assert [c[1][1] for c in fake.calls if c[0] == "job"] == ["wait", "wait"]
    assert "succeeded" in result.stdout and "objects: 12" in result.stdout
    assert "area_px: median 15" in result.stdout
    assert fake.builds[0]["start_worker"] is True  # type: ignore[attr-defined]


def test_segment_json_prints_final_job(fake: FakeApp) -> None:
    result = runner.invoke(cli, ["segment", REF, "--json"])
    assert result.exit_code == 0
    assert JobInfo.model_validate_json(result.stdout).state == "succeeded"


@pytest.mark.parametrize(
    ("final", "exit_code"),
    [
        (make_job("failed", error=BiaError(ErrorCode.SOURCE_UNREACHABLE, "timeout").payload()), 3),
        (make_job("failed", error=BiaError(ErrorCode.MODEL_UNAVAILABLE, "no weights").payload()), 4),
        (make_job("cancelled"), 5),
    ],
)
def test_segment_exit_code_follows_job_outcome(fake: FakeApp, final: JobInfo, exit_code: int) -> None:
    fake.job_states = [final]
    result = runner.invoke(cli, ["segment", REF])
    assert result.exit_code == exit_code
    assert final.state in result.stdout


def test_segment_usage_errors(fake: FakeApp) -> None:
    assert runner.invoke(cli, ["segment", REF, "--no-wait"]).exit_code == 2  # the embedded App always waits
    assert runner.invoke(cli, ["segment", REF, "--z", "top"]).exit_code == 2
    assert runner.invoke(cli, ["segment", REF, "--engine", "stardist"]).exit_code == 2
    out_of_range = runner.invoke(cli, ["segment", REF, "--diameter", "1", "--json"])
    assert out_of_range.exit_code == 2
    assert json.loads(out_of_range.stdout)["field"] == "params.diameter_px"


def test_ctrl_c_while_waiting_cancels_the_job(fake: FakeApp) -> None:
    original = fake.job

    def interrupt(job_id: str, action: str = "status", timeout_s: float = 30.0) -> JobInfo:
        if action == "wait":
            raise KeyboardInterrupt
        return original(job_id, action, timeout_s)

    fake.job = interrupt  # type: ignore[method-assign]
    result = runner.invoke(cli, ["segment", REF])
    assert result.exit_code == EXIT_CODE[ErrorCode.CANCELLED]
    assert fake.calls[-1][1][:2] == (JOB_ID, "cancel")
    assert "cancellation requested" in result.stderr


@pytest.mark.parametrize(("identical", "exit_code"), [(True, 0), (False, EXIT_NOT_IDENTICAL)])
def test_reproduce_exit_code_reflects_identity(fake: FakeApp, identical: bool, exit_code: int) -> None:
    fake.identical = identical
    result = runner.invoke(cli, ["reproduce", RUN_ID, "--json"])
    assert result.exit_code == exit_code
    report = ReproduceReport.model_validate_json(result.stdout)
    assert (report.original_run, report.new_run, report.identical) == (RUN_ID, NEW_RUN, identical)
    assert fake.calls[0] == ("reproduce", (RUN_ID,), {"client": "cli"})


def test_reproduce_failure_prints_job_error(fake: FakeApp) -> None:
    fake.job_states = [make_job("failed", error=BiaError(ErrorCode.SOURCE_UNREACHABLE, "offline").payload())]
    result = runner.invoke(cli, ["reproduce", RUN_ID, "--json"])
    assert result.exit_code == 3
    assert json.loads(result.stdout)["code"] == "SOURCE_UNREACHABLE"


@pytest.mark.parametrize(
    ("args", "model"),
    [(["jobs"], list), (["demo-data"], list), (["show", RUN_ID], dict)],
)
def test_list_commands_json(fake: FakeApp, args: list[str], model: type) -> None:
    result = runner.invoke(cli, [*args, "--json"])
    assert result.exit_code == 0, result.output
    assert isinstance(json.loads(result.stdout), model)


# ---------------------------------------------------------------------------- mcp, serve, export


def test_mcp_transport_rules(fake: FakeApp, monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[tuple[Settings, str | None]] = []

    def run_stdio(settings: Settings, server_url: str | None) -> int:
        received.append((settings, server_url))
        return 7

    install_fake_mcp(monkeypatch, run_stdio=run_stdio)
    http = runner.invoke(cli, ["mcp", "--transport", "http"])
    assert http.exit_code == 2 and not received
    stdio = runner.invoke(cli, ["mcp", "--server-url", "http://127.0.0.1:9000"])
    assert stdio.exit_code == 7
    assert received[0][1] == "http://127.0.0.1:9000"
    assert stdio.stdout == ""  # stdout belongs to the MCP transport


def test_launch_url_forms() -> None:
    assert launch_url(Settings(host="127.0.0.1", port=8765)) == "http://127.0.0.1:8765/"
    assert (
        launch_url(Settings(host="0.0.0.0", port=80, token=SecretStr("a b/c")))
        == "http://127.0.0.1:80/?token=a%20b%2Fc"
    )
    assert launch_url(Settings(host="::1", port=8765)) == "http://[::1]:8765/"


def test_serve_generates_token_only_for_non_loopback_binds(fake: FakeApp, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Settings] = []
    monkeypatch.setattr(cli_module, "run_server", lambda settings, open_browser: seen.append(settings) or 0)
    assert runner.invoke(cli, ["serve", "--no-browser"]).exit_code == 0
    assert seen[-1].token is None and seen[-1].host == "127.0.0.1"
    assert runner.invoke(cli, ["serve", "--host", "0.0.0.0", "--port", "9000", "--no-browser"]).exit_code == 0
    assert seen[-1].port == 9000 and seen[-1].token is not None
    assert len(seen[-1].token.get_secret_value()) >= 32
    monkeypatch.setenv("BIA_TOKEN", "fixed-token")
    assert runner.invoke(cli, ["serve", "--host", "0.0.0.0"]).exit_code == 0
    assert seen[-1].token is not None and seen[-1].token.get_secret_value() == "fixed-token"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_run_server_serves_until_stopped_and_closes_the_app(
    fake: FakeApp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import uvicorn

    servers: list[uvicorn.Server] = []

    class RecordingServer(uvicorn.Server):
        def __init__(self, config: uvicorn.Config) -> None:
            super().__init__(config)
            servers.append(self)

    lifecycle: list[str] = []

    class Handle:
        async def asgi_app(self, scope: Any, receive: Any, send: Any) -> None:
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        @asynccontextmanager
        async def lifespan(self) -> Any:
            lifecycle.append("enter")
            yield
            lifecycle.append("exit")

    install_fake_mcp(monkeypatch, build_mcp_server=lambda app: Handle())
    monkeypatch.setattr(uvicorn, "Server", RecordingServer)
    opened = threading.Event()
    urls: list[str] = []
    monkeypatch.setattr(cli_module.webbrowser, "open", lambda url: urls.append(url) or opened.set() or True)

    port = _free_port()
    settings = Settings(home=tmp_path, port=port, web_dir=tmp_path / "no-web")
    outcome: dict[str, int] = {}
    thread = threading.Thread(target=lambda: outcome.update(code=run_server(settings, open_browser=True)))
    thread.start()
    try:
        assert opened.wait(30), "browser was not opened after /health/ready"
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5) as http:
            assert http.get("/api/status").json()["ready"] is True
            assert http.post("/mcp").status_code == 204
            assert http.get("/api/status", headers={"Host": "attacker.example"}).status_code == 401
    finally:
        if servers:
            servers[0].should_exit = True
        thread.join(30)
    assert outcome["code"] == 0
    assert urls == [f"http://127.0.0.1:{port}/"]
    assert lifecycle == ["enter", "exit"] and fake.closed
    assert fake.builds[0]["watch_store"] is True and fake.builds[0]["start_worker"] is True  # type: ignore[attr-defined]


def test_run_server_exits_cleanly_after_stop_signal(
    fake: FakeApp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """uvicorn re-raises the stop signal after its graceful shutdown; serve must still close the App and exit 0."""
    import signal

    import uvicorn

    servers: list[uvicorn.Server] = []

    class RecordingServer(uvicorn.Server):
        def __init__(self, config: uvicorn.Config) -> None:
            super().__init__(config)
            servers.append(self)

    class Handle:
        asgi_app = None

        @asynccontextmanager
        async def lifespan(self) -> Any:
            yield

    install_fake_mcp(monkeypatch, build_mcp_server=lambda app: Handle())
    monkeypatch.setattr(uvicorn, "Server", RecordingServer)
    handler_before = signal.getsignal(signal.SIGINT)

    def press_ctrl_c() -> None:
        for _ in range(600):
            if servers and servers[0].started:
                break
            threading.Event().wait(0.05)
        signal.raise_signal(signal.SIGINT)

    threading.Thread(target=press_ctrl_c, daemon=True).start()
    settings = Settings(home=tmp_path, port=_free_port(), web_dir=tmp_path / "no-web")
    assert run_server(settings, open_browser=False) == 0
    assert servers and servers[0].started and fake.closed
    assert signal.getsignal(signal.SIGINT) is handler_before


def test_export_schemas_command(tmp_path: Path) -> None:
    out = tmp_path / "schemas"
    stale = runner.invoke(cli, ["export-schemas", "--out", str(out), "--check"])
    assert stale.exit_code == 1 and "out of date" in stale.stderr
    written = runner.invoke(cli, ["export-schemas", "--out", str(out)])
    assert written.exit_code == 0, written.output
    assert json.loads((out / "run.schema.json").read_text(encoding="utf-8"))["title"] == "bia.run/1"
    assert json.loads((out / "events.schema.json").read_text(encoding="utf-8"))["title"] == "bia.events/1"
    assert "/api/status" in json.loads((out / "openapi.json").read_text(encoding="utf-8"))["paths"]
    (out / "measurements.md").write_text("only `label` here", encoding="utf-8")
    incomplete = runner.invoke(cli, ["export-schemas", "--out", str(out), "--check"])
    assert incomplete.exit_code == 1 and "centroid_x_px" in incomplete.stderr


# ---------------------------------------------------------------------------- logging


def test_json_log_lines_carry_extra_fields_and_redact_tokens() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    configure_logging("DEBUG", stream=stream)  # idempotent: still one handler
    logger = logging.getLogger("bioimage_agent.test")
    logger.info("job %s finished", JOB_ID, extra={"run_id": RUN_ID, "level": "shadow"})
    access = logging.getLogger("uvicorn.access")
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/?token=abc123&x=1", "1.1", 303)
    try:
        raise ValueError("bad")
    except ValueError:
        logger.exception("failed with Bearer abc.def")
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert len(lines) == 3
    first, second, third = lines
    assert first["ts"].endswith("Z") and first["level"] == "INFO" and first["logger"] == "bioimage_agent.test"
    assert first["message"] == f"job {JOB_ID} finished" and first["run_id"] == RUN_ID
    assert first["extra_level"] == "shadow"
    assert second["path"] == "/?token=***&x=1" and second["status"] == 303 and second["method"] == "GET"
    assert "abc123" not in json.dumps(second)
    assert third["level"] == "ERROR" and "ValueError: bad" in third["exc"] and "abc.def" not in third["message"]
    assert redact("Authorization: Bearer xyz") == "Authorization: Bearer ***"
    assert isinstance(JsonFormatter().format(logging.makeLogRecord({"msg": "µm"})), str)


# ---------------------------------------------------------------------------- models (real App, no network)


def test_models_list_and_pull_offline_with_the_real_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("BIA_HOME", str(tmp_path))
    monkeypatch.setenv("BIA_OFFLINE", "true")

    listed = runner.invoke(cli, ["models", "list", "--json"])
    assert listed.exit_code == 0, listed.output
    (model,) = json.loads(listed.stdout)
    assert model["engine"] == "bioimageio" and model["licence"] == "CC-BY-4.0" and model["cached"] is False
    assert model["identity"] == {
        "rdf_id": "affable-shark",
        "version": "1.2",
        "weights_format": "torchscript",
        "sha256": "8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0",
    }
    cache_dir = Path(model["cache_dir"])
    assert cache_dir == (tmp_path / "cache" / "models" / "bioimageio" / "affable-shark" / "1.2").resolve()

    missing = runner.invoke(cli, ["models", "pull", "--json"])
    assert missing.exit_code == EXIT_CODE[ErrorCode.MODEL_UNAVAILABLE]
    assert json.loads(missing.stdout)["code"] == "MODEL_UNAVAILABLE"

    cache_dir.mkdir(parents=True)
    for file in model["files"]:
        (cache_dir / file["name"]).write_bytes(b"tampered")
    tampered = runner.invoke(cli, ["models", "pull", "affable-shark", "--json"])
    assert tampered.exit_code == EXIT_CODE[ErrorCode.MODEL_INVALID] == 4
    assert json.loads(tampered.stdout)["code"] == "MODEL_INVALID"

    unknown = runner.invoke(cli, ["models", "pull", "not-pinned", "--json"])
    assert unknown.exit_code == EXIT_CODE[ErrorCode.INVALID_ARGUMENT]
    assert json.loads(unknown.stdout)["field"] == "model"
