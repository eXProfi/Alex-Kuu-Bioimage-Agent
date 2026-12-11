"""Product MCP server against an App test double: real SDK clients over memory streams and HTTP.

Covers the cold catalog and its byte budgets, tool results and errors,
measurement trimming, resources, the traffic log and session bookkeeping,
the HTTP endpoint behind a Starlette ``Route``, the stdio bridge and the
bridge-or-embed decision of ``bia mcp --transport stdio``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import socket
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal, get_args

import anyio
import httpx
import httpx2
import jsonschema
import mcp_types as types
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.shared.memory import create_client_server_memory_streams
from mcp.shared.message import SessionMessage
from PIL import Image
from pydantic import SecretStr, WithJsonSchema
from starlette.applications import Starlette
from starlette.routing import Route

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    MEASUREMENT_COLUMNS,
    AreaComparison,
    AreaStats,
    ArtifactInfo,
    ChannelInfo,
    ColumnSummary,
    CompareReport,
    EngineDescriptor,
    EngineName,
    EnvironmentRecord,
    ImageListItem,
    ImageMetadata,
    ImagePage,
    InputRecord,
    JobInfo,
    LevelInfo,
    ManifestChange,
    MatchStats,
    McpCallRecord,
    McpExchange,
    McpTransport,
    MeasurementsPage,
    Overview,
    PixelSize,
    PlaneSelection,
    QueueStatus,
    RunManifest,
    RunSummary,
    SegmentationParams,
    SegmentRequest,
    StatsMetric,
    TestFamily,
)
from bioimage_agent.mcp_server import build_mcp_server
from bioimage_agent.mcp_server.catalog import INSTRUCTIONS, TOOL_NAMES, TOOLS
from bioimage_agent.mcp_server.server import fit_png, transport_security
from bioimage_agent.mcp_server.stdio import bridge, choose_stdio_mode, default_server_url
from bioimage_agent.mcp_server.wire import (
    COMPARE_BUDGET,
    INITIALIZE_BUDGET,
    INSPECT_BUDGET,
    OVERLAY_PNG_BUDGET,
    OVERVIEW_BUDGET,
    RESULT_BUDGET,
    TOOLS_LIST_BUDGET,
    dumps,
    size,
)
from bioimage_agent.settings import Settings

RUN_ID = "run_20261209T101500Z_0123abcd"
OTHER_RUN = "run_20261209T101600Z_89abcdef"
F2_REF = "file:demo/f2_synthetic.ome.tif"
BASE_URL = "http://127.0.0.1:8765"
NOW = datetime(2026, 12, 9, 10, 15, tzinfo=UTC)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)
    return Settings(home=tmp_path, host="127.0.0.1", port=8765, token=None, offline=True)


# --------------------------------------------------------------------------- App test double


def _png(width: int, height: int, *, noise: bool = False) -> bytes:
    if noise:
        image = Image.frombytes("RGB", (width, height), bytes(hashlib.shake_256(b"overlay").digest(width * height * 3)))
    else:
        image = Image.new("RGB", (width, height), (40, 200, 120))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _run_summary(index: int) -> RunSummary:
    return RunSummary(
        run_id=f"run_20261209T10{index:02d}00Z_{index:08x}",
        status="succeeded",
        created_at=NOW - timedelta(minutes=index),
        finished_at=NOW - timedelta(minutes=index) + timedelta(seconds=20),
        ref=f"file:demo/plate_{index:02d}/a_rather_long_field_name_for_budget_tests_{index:02d}.ome.tif",
        image_name=f"HeLa nuclei, drug screen plate {index:02d}, field {index:02d} (Hoechst 33342)",
        plane=PlaneSelection(c=0),
        z_resolved=0,
        engine="cellpose",
        model_id="nuclei",
        object_count=150 + index,
        client="studio",
        duration_s=20.0,
    )


class FakeApp:
    """Implements the App methods the MCP surface calls, with inspectable side effects."""

    def __init__(self, settings: Settings, *, recent_runs: int = 20, channels: int = 2) -> None:
        self.exchanges: dict[str, McpExchange] = {}
        self.settings = settings
        self.calls: list[McpCallRecord] = []
        self.seen: list[tuple[str, str | None, str]] = []
        self.gone: list[str] = []
        self.started: list[tuple[SegmentRequest, str | None]] = []
        self.measurement_limits: list[int] = []
        self.recent_runs = recent_runs
        self.channels = channels
        self.overlay = _png(64, 48)
        self.csv_path = settings.home / "measurements.csv"
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.csv_path.write_text(",".join(MEASUREMENT_COLUMNS) + "\n" + "1," * 27 + "0\n", encoding="utf-8")
        self.table = [
            [label] + [label * 1.2345678901234567 + col / 7 for col in range(1, len(MEASUREMENT_COLUMNS))]
            for label in range(1, 61)
        ]
        self.jobs: dict[str, JobInfo] = {}
        self.compare_bins = 20
        self.compare_changes = 4

    def overview(self) -> Overview:
        return Overview(
            product="Bioimage Agent Studio",
            version="0.1.0",
            engines=[
                EngineDescriptor(name="cellpose", version="3.1.1.3", models=["nuclei"], available=True),
                EngineDescriptor(name="baseline", version="0.1.0", models=["otsu-watershed"], available=True),
            ],
            sources=["idr:6001240", "zarr:https://uk1s3.embassy.ebi.ac.uk/<path>.zarr", "file:<path>"],
            allowed_hosts=list(self.settings.allowed_hosts),
            data_root=str(self.settings.resolved_data_root),
            recent_runs=[_run_summary(i) for i in range(self.recent_runs)],
            queue=QueueStatus(running=0, queued=0, capacity=8),
            next='inspect_image {"ref":"idr:6001240"}',
        )

    def find_images(
        self, query: str | None = None, folder: str | None = None, limit: int = 25, cursor: str | None = None
    ) -> ImagePage:
        items = [ImageListItem(ref=F2_REF, name="f2_synthetic.tif", format="ome-tiff", size_bytes=131_072)]
        return ImagePage(items=items[:limit], total=len(items))

    def inspect_image(self, ref: str) -> ImageMetadata:
        if ref.startswith("zarr:") and "example.com" in ref:
            raise BiaError(ErrorCode.SOURCE_FORBIDDEN, "Host example.com is not in the allow-list.", field="ref")
        if ref.startswith("file:../"):
            raise BiaError(ErrorCode.SOURCE_FORBIDDEN, "The path leaves the data root.", field="ref")
        return ImageMetadata(
            ref=ref,
            name="f2_synthetic.tif",
            source="file",
            format="ome-tiff",
            original_axes="yx",
            size_t=1,
            size_c=self.channels,
            size_z=1,
            size_y=256,
            size_x=256,
            dtype="uint16",
            levels=[LevelInfo(level=0, size_x=256, size_y=256, size_z=1, downsample=1.0)],
            channels=[
                ChannelInfo(index=i, name=f"Channel {i} — a descriptive multiplex marker name", color="#00FF00")
                for i in range(self.channels)
            ],
            pixel_size=PixelSize(x=0.5, y=0.5),
        )

    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo:
        self.started.append((request, client))
        job = JobInfo(
            job_id=f"job_{len(self.started):012x}",
            state="queued",
            run_id=RUN_ID if len(self.started) == 1 else OTHER_RUN,
            ref=request.ref,
            plane=request.plane,
            engine=request.params.engine,
            client=client,
            created_at=NOW,
            queue_position=0,
        )
        self.jobs[job.job_id] = job
        return job

    def job(
        self, job_id: str, action: Literal["status", "wait", "cancel"] = "status", timeout_s: float = 30.0
    ) -> JobInfo:
        if job_id not in self.jobs:
            raise BiaError(ErrorCode.JOB_NOT_FOUND, f"Job {job_id} does not exist.", field="job_id")
        state: Literal["succeeded", "cancelled", "queued"] = {"wait": "succeeded", "cancel": "cancelled"}.get(
            action, "queued"
        )  # type: ignore[assignment]
        update: dict[str, Any] = {"state": state, "queue_position": None}
        if state == "succeeded":
            update |= {"object_count": 60, "finished_at": NOW, "progress": 1.0, "stage": "write"}
        self.jobs[job_id] = self.jobs[job_id].model_copy(update=update)
        return self.jobs[job_id]

    def measurements(
        self,
        run_id: str,
        filter: str | None = None,
        sort: str | None = None,
        descending: bool = False,
        columns: list[str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> MeasurementsPage:
        if run_id not in (RUN_ID, OTHER_RUN):
            raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field="run_id")
        self.measurement_limits.append(limit)
        offset = int(cursor[1:]) if cursor else 0
        rows = self.table[offset : offset + limit]
        more = offset + limit < len(self.table)
        return MeasurementsPage(
            run_id=run_id,
            total=len(self.table),
            matched=len(self.table),
            filter=filter,
            units_available=True,
            summary=[ColumnSummary(column="area_um2", min=1.0, max=80.0, mean=31.5, median=30.0)],
            columns=list(MEASUREMENT_COLUMNS),
            rows=rows,
            next_cursor=f"o{offset + limit}" if more else None,
        )

    def overlay_png(self, run_id: str) -> bytes:
        if run_id != RUN_ID:
            raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field="run_id")
        return self.overlay

    def get_run(self, run_id: str) -> RunManifest:
        if run_id != RUN_ID:
            raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field="run_id")
        return RunManifest(
            run_id=RUN_ID,
            status="succeeded",
            created_at=NOW,
            finished_at=NOW + timedelta(seconds=20),
            client="mcp:pytest",
            input=InputRecord(
                ref=F2_REF,
                name="f2_synthetic.tif",
                format="ome-tiff",
                plane=PlaneSelection(),
                z_resolved=0,
                shape=(256, 256),
                dtype="uint16",
                downsample=1.0,
                array_sha256="0" * 64,
            ),
            params=SegmentationParams(),
            environment=EnvironmentRecord(python="3.12", platform="test", packages={"mcp": "2.3.0"}),
            object_count=60,
            artifacts=[
                ArtifactInfo(
                    name="overlay.png",
                    media_type="image/png",
                    bytes=len(self.overlay),
                    sha256=hashlib.sha256(self.overlay).hexdigest(),
                )
            ],
        )

    def compare_runs(self, run_a: str, run_b: str) -> CompareReport:
        if run_a == run_b:  # as App.compare_runs
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "run_b must differ from run_a.", field="run_b")
        for field, run_id in (("run_a", run_a), ("run_b", run_b)):
            if run_id not in (RUN_ID, OTHER_RUN):
                raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field=field)
        bins = self.compare_bins
        return CompareReport(
            run_a=run_a,
            run_b=run_b,
            relation="a-parent-of-b",
            same_input=True,
            object_count_a=150,
            object_count_b=152,
            object_count_delta=2,
            labels_identical=False,
            area=AreaComparison(
                unit="px",
                a=AreaStats(count=150, mean=210.5, median=200.0),
                b=AreaStats(count=152, mean=214.25, median=204.0),
                wasserstein=3.073333,
                bin_edges=[float(i) * 12.345678 for i in range(bins + 1)],
                counts_a=[i % 17 for i in range(bins)],
                counts_b=[(i * 3) % 19 for i in range(bins)],
            ),
            matching=MatchStats(iou_threshold=0.5, matched=148, only_a=2, only_b=4, mean_iou=0.9848, f1=0.98),
            manifest_diff=[
                ManifestChange(key=f"engine.effective_params.key_{i:03d}", a=i * 1.5, b=f"value {i} " + "x" * 40)
                for i in range(self.compare_changes)
            ],
            unchanged_keys=69,
        )

    def artifact_path(self, run_id: str, name: str) -> Path:
        if run_id != RUN_ID:
            raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id} does not exist.", field="run_id")
        return self.csv_path

    def record_mcp_call(self, record: McpCallRecord, exchange: McpExchange | None = None) -> None:
        self.calls.append(record)
        if exchange is not None:
            self.exchanges[record.call_id] = exchange

    def mcp_calls(self, limit: int = 200) -> list[McpCallRecord]:
        return list(reversed(self.calls))[:limit]

    def mcp_client_seen(self, session_id: str, client: str | None, transport: McpTransport) -> None:
        self.seen.append((session_id, client, transport))

    def mcp_client_gone(self, session_id: str) -> None:
        self.gone.append(session_id)

    def record(self, method: str, tool: str | None = None) -> McpCallRecord:
        return next(r for r in reversed(self.calls) if r.method == method and (tool is None or r.tool == tool))


# --------------------------------------------------------------------------- client helpers


@asynccontextmanager
async def _streams(pair: Any) -> AsyncIterator[Any]:
    yield pair


@asynccontextmanager
async def connected(app: FakeApp, *, name: str = "pytest-client") -> AsyncIterator[Client]:
    """A real SDK client (initialize handshake) talking to ``serve_streams`` over memory streams."""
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
            client_info=types.Implementation(name=name, version="1.0"),
        )
        async with client:
            yield client
        with anyio.fail_after(5):
            await server_streams[0].aclose()


def _payload(result: types.CallToolResult) -> dict[str, Any]:
    assert len(result.content) >= 1
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    data: dict[str, Any] = json.loads(block.text)
    return data


# --------------------------------------------------------------------------- catalog and budgets


def _bound(info: Any, kind: str) -> Any:
    """A pydantic field constraint (``ge``, ``le``, ``min_length``) or ``None``.

    The shared ``DiameterPx`` type validates its range itself and publishes it as JSON Schema
    ``minimum``/``maximum`` (``WithJsonSchema``); those count as ``ge``/``le``.
    """
    found = next((getattr(m, kind) for m in info.metadata if getattr(m, kind, None) is not None), None)
    if found is not None or kind not in ("ge", "le"):
        return found
    key = "minimum" if kind == "ge" else "maximum"
    for arg in get_args(info.annotation):
        for meta in getattr(arg, "__metadata__", ()):
            if isinstance(meta, WithJsonSchema) and meta.json_schema is not None and key in meta.json_schema:
                return meta.json_schema[key]
    return None


def test_schemas_match_argument_models() -> None:
    assert (
        tuple(TOOLS)
        == TOOL_NAMES
        == (
            "overview",
            "find_images",
            "inspect_image",
            "segment",
            "job",
            "measurements",
            "segment_batch",
            "compare_runs",
            "experiment_stats",
            "models",
        )
    )
    for spec in TOOLS.values():
        schema = spec.input_schema
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert "title" not in json.dumps(schema)
        model_fields = spec.args_model.model_fields
        assert set(schema["properties"]) == set(model_fields), spec.name
        required = {name for name, info in model_fields.items() if info.is_required()}
        assert set(schema.get("required", [])) == required, spec.name
        for name, prop in schema["properties"].items():
            info = model_fields[name]
            where = f"{spec.name}.{name}"
            if "default" in prop:
                assert prop["default"] == info.default, where
            if "anyOf" not in prop:
                assert prop.get("minimum") == _bound(info, "ge"), where
                assert prop.get("maximum") == _bound(info, "le"), where
                assert prop.get("minLength", prop.get("minItems")) == _bound(info, "min_length"), where
                assert prop.get("maxLength", prop.get("maxItems")) == _bound(info, "max_length"), where
    # Segmentation bounds and defaults equal the domain model they feed.
    segment = TOOLS["segment"].input_schema["properties"]
    for name, info in SegmentationParams.model_fields.items():
        if name not in segment:
            continue
        assert segment[name].get("minimum") == _bound(info, "ge"), name
        assert segment[name].get("maximum") == _bound(info, "le"), name
        if "default" in segment[name]:
            assert segment[name]["default"] == info.default, name
    assert TOOLS["find_images"].input_schema["properties"]["limit"]["maximum"] == 25
    assert TOOLS["measurements"].input_schema["properties"]["limit"]["maximum"] == 50
    assert TOOLS["job"].input_schema["properties"]["timeout_s"]["maximum"] == 30
    assert TOOLS["job"].input_schema["properties"]["action"]["enum"] == ["status", "wait", "cancel"]
    assert TOOLS["segment"].input_schema["properties"]["engine"]["enum"] == list(get_args(EngineName))
    stats = TOOLS["experiment_stats"].input_schema["properties"]
    assert stats["metric"]["enum"] == list(get_args(StatsMetric))
    assert stats["test_family"]["enum"] == list(get_args(TestFamily))


@pytest.mark.anyio
async def test_cold_catalog_fits_budgets(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app) as client:
        assert client.server_info is not None and client.server_info.name == "bioimage-agent"
        assert client.instructions == INSTRUCTIONS and "overview" in client.instructions
        assert 2 <= client.instructions.count(". ") + 1 <= 4
        assert client.server_capabilities.tools is not None
        assert client.server_capabilities.resources is not None
        listed = await client.list_tools()
        assert [tool.name for tool in listed.tools] == list(TOOL_NAMES)
        assert all(tool.input_schema["type"] == "object" for tool in listed.tools)
        assert listed.tools[0].description is not None and listed.tools[0].description.startswith("Call first")

    initialize = app.record("initialize")
    tools_list = app.record("tools/list")
    print(f"\ninitialize response: {initialize.response_bytes} bytes (budget {INITIALIZE_BUDGET})")
    print(f"tools/list response: {tools_list.response_bytes} bytes (budget {TOOLS_LIST_BUDGET})")
    assert 0 < initialize.response_bytes <= INITIALIZE_BUDGET
    assert 0 < tools_list.response_bytes <= TOOLS_LIST_BUDGET


@pytest.mark.anyio
async def test_overview_is_first_call_and_trimmed_to_budget(settings: Settings) -> None:
    app = FakeApp(settings, recent_runs=20)
    assert size(app.overview().model_dump(mode="json")) > OVERVIEW_BUDGET  # the double needs trimming
    async with connected(app) as client:
        result = await client.call_tool("overview", {})
    assert result.is_error is False
    data = _payload(result)
    assert data["product"] == "Bioimage Agent Studio"
    assert data["next"].startswith("inspect_image")
    assert 0 < len(data["recent_runs"]) < 20
    assert data["recent_runs"][0]["run_id"] == _run_summary(0).run_id  # newest kept
    record = app.record("tools/call", "overview")
    print(f"\noverview response: {record.response_bytes} bytes (budget {OVERVIEW_BUDGET})")
    assert record.response_bytes <= OVERVIEW_BUDGET
    assert record.ok and record.transport == "stdio"


@pytest.mark.anyio
async def test_j1_chain_segment_job_measurements(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app, name="claude-code") as client:
        image = _payload(await client.call_tool("inspect_image", {"ref": F2_REF}))
        assert image["pixel_size"] == {"x": 0.5, "y": 0.5, "unit": "µm"}
        started = _payload(
            await client.call_tool(
                "segment",
                {"ref": F2_REF, "channel": 1, "z": "max", "engine": "baseline", "diameter_px": 20, "t": None},
            )
        )
        assert set(started) == {"job_id", "run_id", "state", "queue_position"}
        waited = _payload(await client.call_tool("job", {"job_id": started["job_id"], "action": "wait"}))
        assert waited["state"] == "succeeded" and None not in waited.values()
        page = _payload(await client.call_tool("measurements", {"run_id": waited["run_id"], "filter": "area_um2 > 30"}))
        assert page["filter"] == "area_um2 > 30" and page["matched"] == 60

    request, job_client = app.started[0]
    assert job_client == "mcp:claude-code"
    assert request.plane == PlaneSelection(t=0, c=1, z="max", level=0)
    assert request.params.engine == "baseline" and request.params.model == "otsu-watershed"
    assert request.params.diameter_px == 20
    assert request.params.flow_threshold == SegmentationParams().flow_threshold
    segment = app.record("tools/call", "segment")
    assert (segment.job_id, segment.run_id) == (started["job_id"], RUN_ID)
    assert app.record("tools/call", "job").job_id == started["job_id"]
    assert app.record("tools/call", "measurements").run_id == RUN_ID


@pytest.mark.anyio
async def test_bia_errors_become_tool_errors(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app) as client:
        forbidden = await client.call_tool("inspect_image", {"ref": "zarr:https://example.com/x.zarr"})
        escape = await client.call_tool("inspect_image", {"ref": "file:../../outside.tif"})
        missing_job = await client.call_tool("job", {"job_id": "job_000000000000"})
    for result, code in ((forbidden, "SOURCE_FORBIDDEN"), (escape, "SOURCE_FORBIDDEN"), (missing_job, "JOB_NOT_FOUND")):
        assert result.is_error is True
        assert len(result.content) == 1
        payload = _payload(result)
        assert payload["code"] == code
        assert payload["recovery"] and "retry_after_s" not in payload
    assert _payload(forbidden)["field"] == "ref"
    record = app.record("tools/call", "inspect_image")
    assert record.ok is False and record.error_code == "SOURCE_FORBIDDEN"


@pytest.mark.anyio
async def test_unexpected_exception_is_internal_without_details(settings: Settings, caplog: Any) -> None:
    app = FakeApp(settings)

    def broken(**_: Any) -> ImagePage:
        raise RuntimeError("secret stack detail")

    app.find_images = broken  # type: ignore[method-assign]
    async with connected(app) as client:
        result = await client.call_tool("find_images", {})
    payload = _payload(result)
    assert result.is_error is True and payload["code"] == "INTERNAL"
    assert "secret" not in json.dumps(payload)
    assert any("secret stack detail" in (r.exc_text or "") for r in caplog.records)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments", "field"),
    [
        ("find_images", {"limit": 1000}, "limit"),
        ("inspect_image", {}, "ref"),
        ("segment", {"ref": F2_REF, "z": -1}, "z"),
        ("segment", {"ref": F2_REF, "engine": "stardist"}, "engine"),
        ("segment", {"ref": F2_REF, "diameter_px": 1}, "diameter_px"),
        ("segment", {"ref": F2_REF, "colour": 3}, "colour"),
        ("job", {"job_id": "job_1", "timeout_s": 31}, "timeout_s"),
        ("job", {"job_id": "job_1", "action": "restart"}, "action"),
        ("measurements", {"run_id": RUN_ID, "limit": 51}, "limit"),
    ],
)
async def test_validation_failures_name_the_first_field(
    settings: Settings, tool: str, arguments: dict[str, Any], field: str
) -> None:
    app = FakeApp(settings)
    async with connected(app) as client:
        result = await client.call_tool(tool, arguments)
    payload = _payload(result)
    assert result.is_error is True
    assert payload["code"] == "INVALID_ARGUMENT" and payload["field"] == field
    assert app.started == [] and app.measurement_limits == []


@pytest.mark.anyio
async def test_unknown_tool_is_a_protocol_error(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app) as client:
        with pytest.raises(MCPError) as caught:
            await client.call_tool("delete_runs", {})
    assert caught.value.code == types.INVALID_PARAMS
    assert caught.value.data["code"] == "INVALID_ARGUMENT" and caught.value.data["field"] == "name"
    assert app.record("tools/call").error_code == "INVALID_ARGUMENT"


@pytest.mark.anyio
async def test_measurements_trimmed_to_budget_with_app_cursor(settings: Settings) -> None:
    app = FakeApp(settings)
    full = app.measurements(RUN_ID, limit=50)
    assert size(full.model_dump(mode="json")) > RESULT_BUDGET  # 50 rows would not fit
    app.measurement_limits.clear()
    async with connected(app) as client:
        result = await client.call_tool("measurements", {"run_id": RUN_ID, "limit": 50, "include_overlay": True})
    page = _payload(result)
    assert result.is_error is False
    assert 0 < len(page["rows"]) < 50
    assert page["next_cursor"] == f"o{len(page['rows'])}"  # the App's cursor for the shorter page
    assert app.measurement_limits[0] == 50 and app.measurement_limits[-1] == len(page["rows"])
    image = result.content[1]
    assert isinstance(image, types.ImageContent) and image.mime_type == "image/png"
    assert base64.b64decode(image.data) == app.overlay
    text_bytes = size(result.model_copy(update={"content": result.content[:1]}).model_dump(mode="json", by_alias=True))
    record = app.record("tools/call", "measurements")
    print(f"\nmeasurements JSON part: {text_bytes} bytes (budget {RESULT_BUDGET}); total {record.response_bytes}")
    assert text_bytes <= RESULT_BUDGET
    assert record.response_bytes > text_bytes  # the overlay is measured too


@pytest.mark.anyio
async def test_inspect_image_keeps_budget_for_many_channels(settings: Settings) -> None:
    app = FakeApp(settings, channels=200)
    async with connected(app) as client:
        data = _payload(await client.call_tool("inspect_image", {"ref": F2_REF}))
    assert 0 < len(data["channels"]) < 200
    assert data["channels_omitted"] == 200 - len(data["channels"])
    assert app.record("tools/call", "inspect_image").response_bytes <= INSPECT_BUDGET


@pytest.mark.anyio
async def test_compare_runs_is_read_only_and_fits_budget(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app) as client:
        small = await client.call_tool("compare_runs", {"run_a": RUN_ID, "run_b": OTHER_RUN})
        assert not small.is_error
        data = _payload(small)
        assert data["schema"] == "bia.compare/1"
        assert data["relation"] == "a-parent-of-b"
        assert data["object_count_delta"] == 2
        assert data["area"]["wasserstein"] == pytest.approx(3.073333)
        assert len(data["area"]["counts_a"]) == 20 and data["diff_truncated"] is False
        assert len(data["manifest_diff"]) == 4

        # A large report is trimmed: histogram first, then trailing diff entries, and flagged.
        app.compare_bins, app.compare_changes = 400, 120
        large = await client.call_tool("compare_runs", {"run_a": RUN_ID, "run_b": OTHER_RUN})
        trimmed = _payload(large)
        assert "bin_edges" not in trimmed["area"] and trimmed["area"]["wasserstein"] == pytest.approx(3.073333)
        assert 0 < len(trimmed["manifest_diff"]) < 120 and trimmed["diff_truncated"] is True
        # The trimmed result is still a valid bia.compare/1 document.
        schema = json.loads((Path(__file__).parents[2] / "schemas" / "compare.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(trimmed)

        same = await client.call_tool("compare_runs", {"run_a": RUN_ID, "run_b": RUN_ID})
        assert same.is_error
        assert _payload(same)["code"] == "INVALID_ARGUMENT" and _payload(same)["field"] == "run_b"

        missing = await client.call_tool("compare_runs", {"run_a": RUN_ID, "run_b": "run_20261209T101700Z_00000000"})
        assert missing.is_error
        assert _payload(missing)["code"] == "RUN_NOT_FOUND" and _payload(missing)["field"] == "run_b"

    records = [r for r in app.calls if r.tool == "compare_runs"]
    assert len(records) == 4 and not app.started
    assert all(0 < r.response_bytes <= COMPARE_BUDGET for r in records)


@pytest.mark.anyio
async def test_resources_templates_reads_and_errors(settings: Settings) -> None:
    app = FakeApp(settings, recent_runs=3)
    async with connected(app) as client:
        templates = await client.list_resource_templates()
        listed = await client.list_resources()
        manifest = await client.read_resource(f"bia://runs/{RUN_ID}/manifest.json")
        csv_text = await client.read_resource(f"bia://runs/{RUN_ID}/measurements.csv")
        overlay = await client.read_resource(f"bia://runs/{RUN_ID}/overlay.png")
        with pytest.raises(MCPError) as unknown_run:
            await client.read_resource("bia://runs/run_20200101T000000Z_00000000/manifest.json")
        with pytest.raises(MCPError) as bad_uri:
            await client.read_resource(f"bia://runs/{RUN_ID}/labels.ome.tif")

    assert [t.uri_template for t in templates.resource_templates] == [
        "bia://runs/{run_id}/measurements.csv",
        "bia://runs/{run_id}/overlay.png",
        "bia://runs/{run_id}/manifest.json",
        "bia://experiments/{experiment_id}/files/{key}/{name}",
    ]
    assert [t.mime_type for t in templates.resource_templates] == ["text/csv", "image/png", "application/json", None]
    assert len(listed.resources) == 9 and listed.resources[0].uri.startswith("bia://runs/run_")

    (manifest_contents,) = manifest.contents
    assert isinstance(manifest_contents, types.TextResourceContents)
    assert manifest_contents.mime_type == "application/json"
    manifest_data = json.loads(manifest_contents.text)
    assert manifest_data["schema"] == "bia.run/1" and manifest_data["run_id"] == RUN_ID

    (csv_contents,) = csv_text.contents
    assert isinstance(csv_contents, types.TextResourceContents) and csv_contents.mime_type == "text/csv"
    assert csv_contents.text.splitlines()[0] == ",".join(MEASUREMENT_COLUMNS)

    (png,) = overlay.contents
    assert isinstance(png, types.BlobResourceContents) and png.mime_type == "image/png"
    data = base64.b64decode(png.blob)
    assert hashlib.sha256(data).hexdigest() == manifest_data["artifacts"][0]["sha256"]
    assert png.meta is None  # served byte for byte

    assert unknown_run.value.code == -32002 and unknown_run.value.data["code"] == "RUN_NOT_FOUND"
    assert bad_uri.value.code == -32002 and bad_uri.value.data["field"] == "uri"
    read = [r for r in app.calls if r.method == "resources/read"]
    assert [r.ok for r in read] == [True, True, True, False, False]
    assert read[3].error_code == "RUN_NOT_FOUND" and read[0].run_id == RUN_ID


@pytest.mark.anyio
async def test_every_request_recorded_once_with_sizes_and_session(settings: Settings) -> None:
    app = FakeApp(settings)
    async with connected(app, name="claude-desktop") as client:
        await client.list_tools()
        await client.call_tool("overview", {})
        await client.call_tool("find_images", {"query": "f2"})

    methods = [(r.method, r.tool) for r in app.calls]
    assert methods == [
        ("initialize", None),
        ("tools/list", None),
        ("tools/call", "overview"),
        ("tools/call", "find_images"),
    ]
    for record in app.calls:
        assert record.request_bytes > 0 and record.response_bytes > 0
        assert record.client == "claude-desktop/1.0" and record.transport == "stdio"
        assert record.latency_ms >= 0 and record.ts.tzinfo is not None
    assert len({r.call_id for r in app.calls}) == len(app.calls)
    session_ids = {sid for sid, _, _ in app.seen}
    assert len(session_ids) == 1 and len(app.seen) == len(app.calls)
    assert app.seen[0][1:] == ("claude-desktop/1.0", "stdio")
    assert app.gone == list(session_ids)


@pytest.mark.anyio
async def test_recording_failure_never_breaks_the_protocol(settings: Settings) -> None:
    app = FakeApp(settings)

    def failing(*_: Any) -> None:
        raise RuntimeError("event bus down")

    app.record_mcp_call = failing  # type: ignore[method-assign]
    app.mcp_client_seen = failing  # type: ignore[method-assign]
    async with connected(app) as client:
        result = await client.call_tool("overview", {})
    assert result.is_error is False


# --------------------------------------------------------------------------- HTTP endpoint


def _web(handle: Any) -> Starlette:
    """Mounted exactly as the API mounts it (connection packet §4)."""
    return Starlette(routes=[Route("/mcp", endpoint=handle.asgi_app, methods=["GET", "POST", "DELETE"])])


_JSON_HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _initialize(name: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": name, "version": "2"}},
    }


@pytest.mark.anyio
async def test_http_endpoint_round_trip(settings: Settings) -> None:
    app = FakeApp(settings)
    handle = build_mcp_server(app)
    async with (
        handle.lifespan(),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=_web(handle)), base_url=BASE_URL) as http,
    ):
        init = await http.post("/mcp", headers=_JSON_HEADERS, json=_initialize("http-client"))
        assert init.status_code == 200 and init.headers["content-type"].startswith("application/json")
        session_id = init.headers["mcp-session-id"]
        result = init.json()["result"]
        assert result["serverInfo"]["name"] == "bioimage-agent" and "overview" in result["instructions"]
        assert size(init.json()) <= INITIALIZE_BUDGET
        session = {**_JSON_HEADERS, "mcp-session-id": session_id, "mcp-protocol-version": result["protocolVersion"]}

        note = await http.post("/mcp", headers=session, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert note.status_code == 202
        listed = await http.post("/mcp", headers=session, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert [t["name"] for t in listed.json()["result"]["tools"]] == list(TOOL_NAMES)
        assert size(listed.json()) <= TOOLS_LIST_BUDGET
        proxied = await http.post(
            "/mcp",
            headers={**session, "x-bia-transport": "stdio-proxy"},
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "overview", "arguments": {}}},
        )
        assert proxied.json()["result"]["isError"] is False
        assert size(proxied.json()) <= OVERVIEW_BUDGET

        rebinding = await http.post(
            "/mcp", headers={**_JSON_HEADERS, "host": "attacker.example:8765"}, json=_initialize("x")
        )
        assert rebinding.status_code == 421
        deleted = await http.delete("/mcp", headers=session)
        assert deleted.status_code == 200
        after = await http.post("/mcp", headers=session, json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        assert after.status_code == 404

    assert [(r.method, r.transport) for r in app.calls] == [
        ("initialize", "http"),
        ("tools/list", "http"),
        ("tools/call", "stdio"),
    ]
    assert app.calls[0].client == "http-client/2" and app.calls[1].client == "http-client/2"
    # The recorder measures the same bytes the client received.
    assert app.calls[1].response_bytes == size(listed.json())
    assert (session_id, "http-client/2", "http") in app.seen
    assert app.gone == [session_id]


@pytest.mark.anyio
async def test_http_endpoint_outside_lifespan_answers_503(settings: Settings) -> None:
    handle = build_mcp_server(FakeApp(settings))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_web(handle)), base_url=BASE_URL) as http:
        response = await http.post("/mcp", headers=_JSON_HEADERS, json=_initialize("early"))
    assert response.status_code == 503 and response.json()["error"]["code"] == types.INTERNAL_ERROR


@pytest.mark.anyio
async def test_stdio_bridge_relays_to_the_http_endpoint(settings: Settings) -> None:
    app = FakeApp(settings)
    handle = build_mcp_server(app)
    http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=_web(handle)),
        base_url=BASE_URL,
        headers={"x-bia-transport": "stdio-proxy"},
    )
    bridge_done = anyio.Event()

    async def run_bridge(*streams: Any) -> None:
        await bridge(*streams, drain_timeout_s=1.0)
        bridge_done.set()

    async with (
        handle.lifespan(),
        http,
        streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as (http_read, http_write),
        create_client_server_memory_streams() as (host_side, bridge_side),
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(run_bridge, *bridge_side, http_read, http_write)
        client = Client(
            _streams(host_side),
            mode="legacy",
            cache=None,
            client_info=types.Implementation(name="bridged-host", version="3"),
        )
        async with client:
            listed = await client.list_tools()
            overview = await client.call_tool("overview", {})
        await host_side[1].aclose()  # the host closes the server's stdin
        with anyio.fail_after(5):
            await bridge_done.wait()
        # The bridge closed its own stdout side (a real stdio_server() waits for that to finish);
        # an open stream whose reader is gone would raise BrokenResourceError instead.
        with pytest.raises(anyio.ClosedResourceError):
            await bridge_side[1].send(SessionMessage(types.JSONRPCNotification(jsonrpc="2.0", method="ping")))

    assert [t.name for t in listed.tools] == list(TOOL_NAMES)
    assert overview.is_error is False
    # Recorded once, by the server, as stdio traffic; the bridge records nothing itself.
    assert [(r.method, r.transport, r.client) for r in app.calls] == [
        ("initialize", "stdio", "bridged-host/3"),
        ("tools/list", "stdio", "bridged-host/3"),
        ("tools/call", "stdio", "bridged-host/3"),
    ]
    assert len(app.gone) == 1 and app.gone[0] == app.seen[0][0]


# --------------------------------------------------------------------------- stdio decision and helpers


class _Health(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status: int = self.server.status  # type: ignore[attr-defined]
        payload: dict[str, Any] = {"status": "ready" if status == 200 else "starting"}
        if getattr(self.server, "store", None) is not None:
            payload["store"] = self.server.store  # type: ignore[attr-defined]
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


@contextmanager
def _health_server(status: int, store: str | None = None) -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Health)
    server.status = status  # type: ignore[attr-defined]
    server.store = store  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def test_stdio_bridges_only_when_the_server_is_ready(settings: Settings) -> None:
    with _health_server(200) as port:
        plan = choose_stdio_mode(settings.model_copy(update={"port": port}))
    assert plan.mode == "proxy"
    assert plan.mcp_url == f"http://127.0.0.1:{port}/mcp"
    assert plan.health_url == f"http://127.0.0.1:{port}/health/ready"

    with _health_server(200) as port:
        origin_only = choose_stdio_mode(settings, f"http://127.0.0.1:{port}")  # as `bia mcp --server-url` documents
    assert (origin_only.mode, origin_only.mcp_url) == ("proxy", f"http://127.0.0.1:{port}/mcp")

    with _health_server(503) as port:
        assert choose_stdio_mode(settings, f"http://127.0.0.1:{port}/mcp").mode == "embedded"
    unreachable = choose_stdio_mode(settings, f"http://127.0.0.1:{_closed_port()}/mcp")
    assert unreachable.mode == "embedded" and "unreachable" in unreachable.reason


def test_stdio_embeds_instead_of_bridging_to_a_server_of_another_store(settings: Settings) -> None:
    other = settings.model_copy(update={"home": settings.home / "elsewhere"})
    assert other.store_fingerprint != settings.store_fingerprint
    with _health_server(200, store=settings.store_fingerprint) as port:
        same = choose_stdio_mode(settings.model_copy(update={"port": port}))
    assert same.mode == "proxy" and not same.other_store
    with _health_server(200, store=other.store_fingerprint) as port:
        foreign = choose_stdio_mode(settings.model_copy(update={"port": port}))
        explicit = choose_stdio_mode(settings, f"http://127.0.0.1:{port}")
    assert foreign.mode == "embedded" and foreign.other_store and "BIA_PORT" in foreign.reason
    assert explicit.mode == "proxy" and explicit.other_store  # --server-url names the server on purpose


def test_default_server_url_reaches_wildcard_binds_over_loopback(settings: Settings) -> None:
    assert default_server_url(settings) == "http://127.0.0.1:8765/mcp"
    assert default_server_url(settings.model_copy(update={"host": "0.0.0.0"})) == "http://127.0.0.1:8765/mcp"
    assert default_server_url(settings.model_copy(update={"host": "::"})) == "http://[::1]:8765/mcp"


def test_transport_security_mirrors_the_api_policy(settings: Settings) -> None:
    local = transport_security(settings)
    assert local.enable_dns_rebinding_protection
    assert set(local.allowed_hosts) == {"127.0.0.1:8765", "localhost:8765", "[::1]:8765"}
    container = transport_security(settings.model_copy(update={"host": "0.0.0.0", "token": SecretStr("t")}))
    assert container.enable_dns_rebinding_protection is False


def test_fit_png_keeps_small_overlays_and_reduces_large_ones() -> None:
    small = _png(64, 64)
    assert fit_png(small) == (small, False)
    large = _png(1024, 1024, noise=True)
    assert len(large) > OVERLAY_PNG_BUDGET
    reduced, changed = fit_png(large)
    assert changed and len(reduced) <= OVERLAY_PNG_BUDGET
    with Image.open(io.BytesIO(reduced)) as image:
        assert image.format == "PNG" and image.width < 1024


def test_serializer_is_compact_utf8_and_finite() -> None:
    assert dumps({"a": [1.5, float("nan")], "u": "µm"}) == '{"a":[1.5,null],"u":"µm"}'
    assert size({"u": "µ"}) == len('{"u":"µ"}'.encode())
