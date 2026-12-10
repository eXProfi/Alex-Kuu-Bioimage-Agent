"""REST/WebSocket API: error mapping, security rules, event stream, files and MCP mounting.

The App is a small in-memory double; everything between HTTP and the App
(routing, validation, middleware, serialisation, lifespan) is the real code.
"""

from __future__ import annotations

import json
import threading
import types
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from bioimage_agent.api import create_api, openapi_document
from bioimage_agent.api.schema_export import export_schemas, run_schema
from bioimage_agent.domain.errors import HTTP_STATUS, BiaError, ErrorCode
from bioimage_agent.domain.types import (
    ArtifactInfo,
    AssistantStatus,
    ChannelRender,
    ColumnSummary,
    EngineDescriptor,
    EnvironmentRecord,
    InputRecord,
    JobInfo,
    MeasurementsPage,
    PixelSize,
    PlaneSelection,
    QueueStatus,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
    StatusInfo,
)
from bioimage_agent.events import EventBus
from bioimage_agent.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8765"
EVENTS = "ws://127.0.0.1:8765/api/events"  # TestClient defaults WebSocket URLs to ws://testserver
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
RUN_ID = "run_20261209T120000Z_0123abcd"
JOB_ID = "job_0123456789ab"
TOKEN = "s3cret-token-value"
PNG = b"\x89PNG\r\n\x1a\nfake"


def make_job(state: str = "queued", client: str | None = None) -> JobInfo:
    return JobInfo(
        job_id=JOB_ID,
        state=state,
        run_id=RUN_ID,
        ref="file:demo/f2_synthetic.ome.tif",
        plane=PlaneSelection(),
        engine="baseline",
        client=client,
        created_at=NOW,
    )


def make_manifest(artifacts: list[ArtifactInfo]) -> RunManifest:
    return RunManifest(
        run_id=RUN_ID,
        status="succeeded",
        created_at=NOW,
        finished_at=NOW,
        input=InputRecord(
            ref="file:demo/f2_synthetic.ome.tif",
            name="f2_synthetic.ome.tif",
            format="ome-tiff",
            plane=PlaneSelection(),
            z_resolved=0,
            shape=(256, 256),
            dtype="uint16",
            downsample=1.0,
            array_sha256="0" * 64,
            pixel_size=PixelSize(x=0.5, y=0.5),
        ),
        params=SegmentationParams(engine="baseline"),
        environment=EnvironmentRecord(python="3.12", platform="test", packages={"numpy": "2.0.2"}),
        object_count=2,
        artifacts=artifacts,
    )


class FakeApp:
    """In-memory App double recording calls; ``fail[name]`` makes that method raise."""

    def __init__(self, run_dir: Path) -> None:
        self.events = EventBus()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.fail: dict[str, BaseException] = {}
        self.wait_gate: threading.Event | None = None
        run_dir.mkdir(parents=True, exist_ok=True)
        csv = run_dir / "measurements.csv"
        csv.write_bytes(b"label,area_px\n1,10\n")
        self.artifacts = {"measurements.csv": csv}
        self.manifest = make_manifest(
            [ArtifactInfo(name="measurements.csv", media_type="text/csv", bytes=csv.stat().st_size, sha256="a" * 64)]
        )

    def _enter(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.calls.append((name, args, kwargs))
        if name in self.fail:
            raise self.fail[name]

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
            run_count=1,
            store_bytes=0,
            data_root="data",
            runs_dir="runs",
            offline=False,
            mcp_stdio_command=["python", "-m", "bioimage_agent", "mcp", "--server-url", "http://127.0.0.1:8765"],
        )

    def histogram(self, ref: str, plane: PlaneSelection, bins: int = 256) -> Any:
        self._enter("histogram", ref, plane, bins=bins)
        raise BiaError(ErrorCode.SOURCE_INVALID, "not needed by these tests")

    def image_tile(self, ref: str, **kwargs: Any) -> bytes:
        self._enter("image_tile", ref, **kwargs)
        return PNG

    def label_tile(self, run_id: str, **kwargs: Any) -> bytes:
        self._enter("label_tile", run_id, **kwargs)
        return PNG

    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo:
        self._enter("start_segmentation", request, client=client)
        return make_job(client=client)

    def reproduce(self, run_id: str, client: str | None = None) -> JobInfo:
        self._enter("reproduce", run_id, client=client)
        return make_job(client=client)

    def job(self, job_id: str, action: str = "status", timeout_s: float = 30.0) -> JobInfo:
        self._enter("job", job_id, action, timeout_s)
        if action == "wait" and self.wait_gate is not None:
            self.wait_gate.wait(timeout_s)
        return make_job(state="succeeded" if action == "wait" else "running")

    def list_jobs(self) -> list[JobInfo]:
        self._enter("list_jobs")
        return [make_job()]

    def get_run(self, run_id: str) -> RunManifest:
        self._enter("get_run", run_id)
        if run_id != RUN_ID:
            raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field="run_id")
        return self.manifest

    def artifact_path(self, run_id: str, name: str) -> Path:
        self._enter("artifact_path", run_id, name)
        if name not in self.artifacts:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"No artifact {name}.", field="name")
        return self.artifacts[name]

    def measurements(self, run_id: str, **kwargs: Any) -> MeasurementsPage:
        self._enter("measurements", run_id, **kwargs)
        return MeasurementsPage(
            run_id=run_id,
            total=2,
            matched=2,
            units_available=True,
            summary=[ColumnSummary(column="area_px", min=10, max=20, mean=15, median=15)],
            columns=["label", "area_px"],
            rows=[[1, 10], [2, 20]],
        )

    def label_at(self, run_id: str, x: float, y: float) -> int:
        self._enter("label_at", run_id, x, y)
        return 7


@pytest.fixture
def fake(tmp_path: Path) -> FakeApp:
    return FakeApp(tmp_path / "runs" / RUN_ID)


def settings_for(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {"home": tmp_path, "web_dir": tmp_path / "no-web", **overrides}
    return Settings(**values)


@pytest.fixture
def client(fake: FakeApp, tmp_path: Path) -> Any:
    with TestClient(create_api(fake, settings_for(tmp_path), mount_mcp=False), base_url=BASE) as test_client:
        yield test_client


@pytest.fixture
def token_client(fake: FakeApp, tmp_path: Path) -> Any:
    settings = settings_for(tmp_path, token=SecretStr(TOKEN))
    with TestClient(create_api(fake, settings, mount_mcp=False), base_url=BASE) as test_client:
        yield test_client


# ---------------------------------------------------------------------------- basics and errors


def test_health_and_domain_json(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["status"] == "ready"
    assert ready.json()["store"] == settings_for(tmp_path).store_fingerprint
    status = client.get("/api/status")
    assert status.status_code == 200
    StatusInfo.model_validate(status.json())
    assert status.headers["x-content-type-options"] == "nosniff"
    assert "access-control-allow-origin" not in status.headers


@pytest.mark.parametrize("code", list(ErrorCode))
def test_bia_error_maps_to_status_and_payload(client: TestClient, fake: FakeApp, code: ErrorCode) -> None:
    fake.fail["get_run"] = BiaError(code, "boom", field="run_id", retry_after_s=2.5 if code is ErrorCode.BUSY else None)
    response = client.get(f"/api/runs/{RUN_ID}")
    assert response.status_code == HTTP_STATUS[code]
    body = response.json()
    assert body["code"] == code.value and body["message"] == "boom" and body["field"] == "run_id"
    assert body["recovery"]
    if code is ErrorCode.BUSY:
        assert response.headers["retry-after"] == "3"
    if code is ErrorCode.UNAUTHORIZED:
        assert response.headers["www-authenticate"].startswith("Bearer")


@pytest.mark.parametrize(
    ("method", "path", "body", "field"),
    [
        ("GET", f"/api/runs/{RUN_ID}/measurements?limit=5001", None, "limit"),
        ("GET", "/api/jobs/j/wait?timeout_s=31", None, "timeout_s"),
        ("GET", f"/api/runs/{RUN_ID}/label-at?x=nan&y=1", None, "x"),
        ("GET", "/api/images/histogram?ref=file:a.tif&z=top", None, "z"),
        ("GET", "/api/images/tile?ref=file:a.tif&scale=1&x=0&y=0&ch=0:FF00FF:5:1", None, "ch"),
        ("GET", "/api/images/tile?ref=file:a.tif&scale=1&x=0&y=0&ch=0:red:0:1", None, "ch"),
        ("POST", "/api/segment", {"ref": "file:a.tif", "params": {"diameter_px": 1}}, "params.diameter_px"),
        ("POST", "/api/segment", {"plane": {}}, "ref"),
    ],
)
def test_validation_names_first_failing_field(
    client: TestClient, method: str, path: str, body: Any, field: str
) -> None:
    response = client.request(method, path, json=body)
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "INVALID_ARGUMENT"
    assert payload["field"] == field


def test_unexpected_exception_is_internal(fake: FakeApp, tmp_path: Path) -> None:
    fake.fail["status"] = RuntimeError("database on fire")
    api = create_api(fake, settings_for(tmp_path), mount_mcp=False)
    with TestClient(api, base_url=BASE, raise_server_exceptions=False) as test_client:
        response = test_client.get("/api/status")
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL"
    assert "fire" not in response.text


def test_unknown_api_path_is_json_404_not_the_web_client(client: TestClient) -> None:
    for path in ("/api/nope", "/mcp", "/health/other"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.json()["field"] == "path"
    assert client.post("/api/status").status_code == 405


# ---------------------------------------------------------------------------- security


@pytest.mark.parametrize(
    ("base_url", "allowed"),
    [
        ("http://127.0.0.1:8765", True),
        ("http://localhost:8765", True),
        ("http://[::1]:8765", True),
        ("http://evil.example:8765", False),
        ("http://127.0.0.1:9999", False),
    ],
)
def test_loopback_bind_checks_host_header(fake: FakeApp, tmp_path: Path, base_url: str, allowed: bool) -> None:
    with TestClient(create_api(fake, settings_for(tmp_path), mount_mcp=False), base_url=base_url) as test_client:
        response = test_client.get("/api/status")
    if allowed:
        assert response.status_code == 200
    else:
        assert response.status_code == 401
        assert response.json()["field"] == "host"


def test_non_loopback_bind_accepts_any_host_but_requires_token(fake: FakeApp, tmp_path: Path) -> None:
    settings = settings_for(tmp_path, host="0.0.0.0", token=SecretStr(TOKEN))
    with TestClient(create_api(fake, settings, mount_mcp=False), base_url="http://192.0.2.10:8765") as test_client:
        assert test_client.get("/api/status").status_code == 401
        authorised = test_client.get("/api/status", headers={"Authorization": f"Bearer {TOKEN}"})
        assert authorised.status_code == 200


def test_cross_origin_state_change_and_websocket_are_rejected(client: TestClient) -> None:
    foreign = {"Origin": "http://evil.example"}
    rejected = client.post("/api/segment", json={"ref": "file:a.tif"}, headers=foreign)
    assert rejected.status_code == 401 and rejected.json()["field"] == "origin"
    assert client.get("/api/status", headers=foreign).status_code == 200  # safe method, no CORS headers
    accepted = client.post("/api/segment", json={"ref": "file:a.tif"}, headers={"Origin": BASE})
    assert accepted.status_code == 202
    with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect(EVENTS, headers=foreign):
        pass
    assert closed.value.code == 1008 and "Cross-origin" in closed.value.reason
    with client.websocket_connect(EVENTS, headers={"Origin": BASE}) as socket:
        socket.close()


def test_token_required_on_api_websocket_and_mcp(token_client: TestClient, fake: FakeApp) -> None:
    missing = token_client.get("/api/status")
    assert missing.status_code == 401
    assert missing.json()["field"] == "authorization"
    assert missing.headers["www-authenticate"].startswith("Bearer")
    assert token_client.get("/api/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert token_client.get("/api/status", headers={"Authorization": f"bearer {TOKEN}"}).status_code == 200
    assert token_client.post("/mcp", json={}).status_code == 401
    assert token_client.get("/health/live").status_code == 200
    with pytest.raises(WebSocketDisconnect) as closed, token_client.websocket_connect(EVENTS):
        pass
    assert "token" in closed.value.reason


def test_launch_url_sets_strict_cookie_and_redirects(token_client: TestClient) -> None:
    bad = token_client.get("/?token=wrong", follow_redirects=False)
    assert bad.status_code == 401 and "set-cookie" not in bad.headers
    launch = token_client.get(f"/?token={TOKEN}", follow_redirects=False)
    assert launch.status_code == 303
    assert launch.headers["location"] == "/"
    cookie = launch.headers["set-cookie"]
    assert cookie.startswith(f"bia_session={TOKEN}")
    for attribute in ("HttpOnly", "Path=/", "SameSite=strict"):
        assert attribute.lower() in cookie.lower()
    assert token_client.get("/api/status").status_code == 200  # the client now carries the cookie
    with token_client.websocket_connect(EVENTS) as socket:
        socket.close()


def test_studio_header_sets_job_client(client: TestClient, fake: FakeApp) -> None:
    studio = client.post("/api/segment", json={"ref": "file:a.tif"}, headers={"X-BIA-Client": "studio"})
    assert studio.status_code == 202 and studio.json()["client"] == "studio"
    assert client.post("/api/segment", json={"ref": "file:a.tif"}).json()["client"] == "api"
    assert (
        client.post("/api/segment", json={"ref": "file:a.tif"}, headers={"X-BIA-Client": "mcp:x"}).json()["client"]
        == "api"
    )
    reproduced = client.post(f"/api/runs/{RUN_ID}/reproduce", headers={"X-BIA-Client": "studio"})
    assert reproduced.status_code == 202 and fake.calls[-1] == ("reproduce", (RUN_ID,), {"client": "studio"})


# ---------------------------------------------------------------------------- event stream


def _publish(fake: FakeApp, count: int) -> None:
    for index in range(count):
        fake.events.publish("status.changed", {"index": index})


def test_websocket_replays_then_streams_live(client: TestClient, fake: FakeApp) -> None:
    _publish(fake, 3)
    with client.websocket_connect(f"{EVENTS}?since=1") as socket:
        replayed = [json.loads(socket.receive_text()) for _ in range(2)]
        assert [event["seq"] for event in replayed] == [2, 3]
        assert replayed[0]["schema"] == "bia.events/1"
        _publish(fake, 1)
        assert json.loads(socket.receive_text())["seq"] == 4


def test_websocket_without_since_is_live_only_and_stale_since_resends_buffer(client: TestClient, fake: FakeApp) -> None:
    _publish(fake, 2)
    with client.websocket_connect(EVENTS) as socket:
        _publish(fake, 1)
        assert json.loads(socket.receive_text())["seq"] == 3
    with client.websocket_connect(f"{EVENTS}?since=999") as socket:
        assert [json.loads(socket.receive_text())["seq"] for _ in range(3)] == [1, 2, 3]


def test_websocket_rejects_invalid_since(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect(f"{EVENTS}?since=-1"):
        pass
    assert closed.value.code == 1008


# ---------------------------------------------------------------------------- tiles, files, waits


def test_tiles_are_png_with_cache_policy(client: TestClient, fake: FakeApp) -> None:
    tile = client.get("/api/images/tile?ref=file:a.tif&scale=2&x=1&y=3&z=4&ch=0:FF00FF:10:200;1:%2300FF00:0:5")
    assert tile.status_code == 200 and tile.content == PNG
    assert tile.headers["content-type"] == "image/png"
    assert tile.headers["cache-control"] == "private, max-age=300"
    name, args, kwargs = fake.calls[-1]
    assert (name, args) == ("image_tile", ("file:a.tif",))
    assert kwargs["channels"] == [
        ChannelRender(index=0, color="#FF00FF", low=10, high=200),
        ChannelRender(index=1, color="#00FF00", low=0, high=5),
    ]
    assert (kwargs["t"], kwargs["z"], kwargs["scale"], kwargs["tx"], kwargs["ty"]) == (0, 4, 2, 1, 3)

    labels = client.get(f"/api/runs/{RUN_ID}/label-tile?scale=1&x=0&y=0&mode=contour&highlight=5")
    assert labels.headers["content-type"] == "image/png"
    assert "immutable" in labels.headers["cache-control"]
    assert fake.calls[-1][2] == {"scale": 1, "tx": 0, "ty": 0, "mode": "contour", "highlight": 5}
    assert client.get(f"/api/runs/{RUN_ID}/label-at?x=3.5&y=4").json() == {"label": 7}


def test_artifact_download_uses_manifest_media_type(client: TestClient) -> None:
    response = client.get(f"/api/runs/{RUN_ID}/artifacts/measurements.csv")
    assert response.status_code == 200
    assert response.text == "label,area_px\n1,10\n"
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="measurements.csv"'
    missing = client.get(f"/api/runs/{RUN_ID}/artifacts/secret.txt")
    assert missing.status_code == 422 and missing.json()["field"] == "name"


def test_blocking_wait_does_not_block_other_requests(client: TestClient, fake: FakeApp) -> None:
    fake.wait_gate = threading.Event()
    client.app.state.wait_limiter = anyio.CapacityLimiter(1)
    results: dict[str, Any] = {}
    waiter = threading.Thread(target=lambda: results.update(first=client.get(f"/api/jobs/{JOB_ID}/wait?timeout_s=10")))
    waiter.start()
    try:
        for _ in range(200):
            if any(call[0] == "job" and call[1][1] == "wait" for call in fake.calls):
                break
            threading.Event().wait(0.01)
        assert client.get("/api/status").status_code == 200  # served while the wait blocks a worker thread
        second = client.get(f"/api/jobs/{JOB_ID}/wait?timeout_s=10")  # every wait slot is busy
        assert second.json()["state"] == "running"
        assert fake.calls[-1][1][:2] == (JOB_ID, "status")
    finally:
        fake.wait_gate.set()
        waiter.join(timeout=10)
    assert results["first"].json()["state"] == "succeeded"


# ---------------------------------------------------------------------------- static client


def test_static_client_serves_files_and_spa_fallback(fake: FakeApp, tmp_path: Path) -> None:
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Studio</title>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    api = create_api(fake, settings_for(tmp_path, web_dir=web), mount_mcp=False)
    with TestClient(api, base_url=BASE) as test_client:
        index = test_client.get("/")
        assert "Studio" in index.text and index.headers["cache-control"] == "no-cache"
        assert "Studio" in test_client.get("/images/run_x").text  # client route
        script = test_client.get("/assets/app.js")
        assert script.headers["content-type"].startswith("text/javascript")
        assert "immutable" in script.headers["cache-control"]
        assert test_client.get("/assets/missing.js").status_code == 404
        assert test_client.get("/%2e%2e/secret.txt").status_code == 404


def test_missing_web_client_gives_clear_503(fake: FakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("bioimage_agent.api.static.web_dir_candidates", lambda _settings: [tmp_path / "none"])
    with TestClient(create_api(fake, settings_for(tmp_path), mount_mcp=False), base_url=BASE) as test_client:
        response = test_client.get("/")
        assert response.status_code == 503
        assert "web client has not been built" in response.text
        assert test_client.get("/api/status").status_code == 200


# ---------------------------------------------------------------------------- MCP mount


def test_mcp_endpoint_mounted_with_lifespan_and_token(
    fake: FakeApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lifecycle: list[str] = []

    async def mcp_asgi(scope: Any, receive: Any, send: Any) -> None:  # a plain function, as an SDK may expose
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": scope["method"].encode()})

    class Handle:
        asgi_app = staticmethod(mcp_asgi)

        @asynccontextmanager
        async def lifespan(self) -> Any:
            lifecycle.append("enter")
            yield
            lifecycle.append("exit")

    module = types.ModuleType("bioimage_agent.mcp_server")
    module.build_mcp_server = lambda app: Handle() if app is fake else None  # type: ignore[attr-defined]
    monkeypatch.setitem(__import__("sys").modules, "bioimage_agent.mcp_server", module)

    api = create_api(fake, settings_for(tmp_path, token=SecretStr(TOKEN)))
    with TestClient(api, base_url=BASE) as test_client:
        assert lifecycle == ["enter"]
        assert test_client.post("/mcp").status_code == 401
        answered = test_client.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"})
        assert answered.status_code == 200 and answered.text == "POST"
        assert test_client.put("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 405
    assert lifecycle == ["enter", "exit"]


# ---------------------------------------------------------------------------- schemas


def test_committed_schemas_match_the_code() -> None:
    result = export_schemas(ROOT / "schemas", check=True, require_measurements_doc=True)
    assert result.stale == [], "run scripts/export_schemas.py"
    assert result.missing_columns == []
    document = openapi_document()
    assert "/api/segment" in document["paths"] and "default" in document["paths"]["/api/segment"]["post"]["responses"]


def test_run_schema_validates_a_manifest() -> None:
    manifest = make_manifest([]).model_dump(mode="json", by_alias=True)
    validator = jsonschema.Draft202012Validator(run_schema())
    validator.validate(manifest)
    assert manifest["schema"] == "bia.run/1"
    with pytest.raises(jsonschema.ValidationError):
        validator.validate({**manifest, "run_id": "not-a-run"})
