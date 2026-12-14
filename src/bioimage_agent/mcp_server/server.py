"""Product MCP server: nine typed tools and four resource templates over the shared App.

One :class:`McpServerHandle` serves the same handlers on two transports:

* **Streamable HTTP** at ``/mcp`` inside the FastAPI process (stateful
  sessions, JSON responses so every response is one measurable body). The API
  mounts ``handle.asgi_app`` and enters ``handle.lifespan()`` once.
* **Streams** (``serve_streams``) for the embedded stdio server and in-memory
  tests; each connection gets its own low-level ``Server`` so the traffic log
  knows which session a request belongs to without SDK internals.

Every JSON-RPC request passes through :class:`_Recorder`, the outermost SDK
middleware, which writes exactly one ``McpCallRecord`` per request with the
compact-JSON sizes defined in :mod:`.wire`.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol, TypeVar

import anyio
import anyio.to_thread
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.context import CallNext, HandlerResult
from mcp.server.streamable_http import MCP_SESSION_ID_HEADER
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.shared.jsonrpc_dispatcher import handler_exception_to_error_data
from PIL import Image
from pydantic import BaseModel, ValidationError
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from bioimage_agent import __version__
from bioimage_agent.domain.errors import BiaError, ErrorCode, invalid_value_message
from bioimage_agent.domain.types import (
    BatchInfo,
    BatchRequest,
    CompareReport,
    ImageMetadata,
    ImagePage,
    JobInfo,
    McpCallRecord,
    McpExchange,
    McpTransport,
    MeasurementsPage,
    ModelsPage,
    ModelVersion,
    Overview,
    PlaneSelection,
    RunManifest,
    SegmentationParams,
    SegmentRequest,
    StatsResult,
    TrainingJob,
)
from bioimage_agent.settings import Settings

from .catalog import (
    INSTRUCTIONS,
    RESOURCE_TEMPLATES,
    RUN_ARTIFACTS,
    SERVER_NAME,
    SERVER_TITLE,
    TOOLS,
    CompareRunsArgs,
    ExperimentStatsArgs,
    FindImagesArgs,
    InspectImageArgs,
    JobArgs,
    MeasurementsArgs,
    ModelsArgs,
    SegmentArgs,
    SegmentBatchArgs,
)
from .wire import (
    COMPARE_BUDGET,
    ENVELOPE_RESERVE,
    INSPECT_BUDGET,
    OVERLAY_PNG_BUDGET,
    OVERVIEW_BUDGET,
    RESULT_BUDGET,
    dumps,
    error_message,
    model_dict,
    model_text,
    request_message,
    result_message,
    size,
)

if TYPE_CHECKING:
    from mcp.shared._stream_protocols import ReadStream, WriteStream
    from mcp.shared.message import SessionMessage

__all__ = [
    "STDIO_PROXY",
    "TRANSPORT_HEADER",
    "McpApp",
    "McpServerHandle",
    "build_mcp_server",
    "fit_png",
    "transport_security",
]

logger = logging.getLogger(__name__)

TransportName = McpTransport

TRANSPORT_HEADER: Final = "x-bia-transport"
"""HTTP header the stdio bridge sets so its requests are logged with transport ``stdio``."""
STDIO_PROXY: Final = "stdio-proxy"

SESSION_IDLE_TIMEOUT_S: Final = 30 * 60.0
"""Idle period after which the SDK closes a stateful HTTP session; the session registry mirrors it."""
_IDLE_SWEEP_INTERVAL_S: Final = 60.0
_IDLE_GRACE_S: Final = 5.0
_BOOKKEEPING_TIMEOUT_S: Final = 10.0
_RESOURCE_NOT_FOUND: Final = -32002  # MCP specification: resource not found
_MAX_CSV_RESOURCE_BYTES: Final = 16 * 1024 * 1024
EXCHANGE_TEXT_LIMIT: Final = 64 * 1024
"""Characters of each request/response body kept for the Tool call inspector; longer bodies are cut."""
_LISTED_RUNS: Final = 10
_SAFE_RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_RUN_URI = re.compile(r"bia://runs/(?P<run_id>[^/]+)/(?P<name>[^/]+)")
_EXPERIMENT_URI = re.compile(r"bia://experiments/(?P<experiment_id>[^/]+)/files/(?P<key>[^/]+)/(?P<name>[^/]+)")
_EXPERIMENT_MEDIA: Final = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "csv": "text/csv",
    "txt": "text/plain",
    "json": "application/json",
    "html": "text/html",
    "pdf": "application/pdf",
}

_PLANE_ARGS: Final = {"channel": "c", "z": "z", "t": "t", "level": "level"}
_PARAM_ARGS: Final = ("engine", "diameter_px", "flow_threshold", "cellprob_threshold", "min_size_px")
_BATCH_START_ARGS: Final = (
    "refs",
    "query",
    "folder",
    "channel",
    "z",
    "level",
    "engine",
    "diameter_px",
    "idempotency_key",
)

_T = TypeVar("_T")
_PageT = TypeVar("_PageT", bound=BaseModel)


class McpApp(Protocol):
    """The App operations the MCP surface uses (connection packet §3); the App is their only state owner.

    Methods are synchronous and may block (``job`` waits up to 30 s), so every
    call goes through a worker thread. Expected failures raise ``BiaError``.
    """

    @property
    def settings(self) -> Settings: ...

    def overview(self) -> Overview: ...

    def find_images(
        self, query: str | None = None, folder: str | None = None, limit: int = 25, cursor: str | None = None
    ) -> ImagePage: ...

    def inspect_image(self, ref: str) -> ImageMetadata: ...

    def start_segmentation(self, request: SegmentRequest, client: str | None = None) -> JobInfo: ...

    def job(
        self, job_id: str, action: Literal["status", "wait", "cancel"] = "status", timeout_s: float = 30.0
    ) -> JobInfo: ...

    def measurements(
        self,
        run_id: str,
        filter: str | None = None,
        sort: str | None = None,
        descending: bool = False,
        columns: list[str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> MeasurementsPage: ...

    def overlay_png(self, run_id: str) -> bytes: ...

    def compare_runs(self, run_a: str, run_b: str) -> CompareReport: ...

    def start_batch(self, request: BatchRequest, client: str | None = None) -> BatchInfo: ...

    def batch(
        self,
        batch_id: str,
        action: Literal["status", "wait", "cancel"] = "status",
        timeout_s: float = 30.0,
        limit: int = 200,
        cursor: str | None = None,
    ) -> BatchInfo: ...

    def get_run(self, run_id: str) -> RunManifest: ...

    def artifact_path(self, run_id: str, name: str) -> Path: ...

    def record_mcp_call(self, record: McpCallRecord, exchange: McpExchange | None = None) -> None: ...

    def mcp_calls(self, limit: int = 100) -> list[McpCallRecord]: ...
    def experiment_stats(
        self, experiment_id: str, metric: Any = None, test_family: Any = "kruskal_dunn"
    ) -> StatsResult: ...

    def experiment_file(self, experiment_id: str, key: str, name: str) -> Path: ...

    def mcp_client_seen(self, session_id: str, client: str | None, transport: TransportName) -> None: ...

    def mcp_client_gone(self, session_id: str) -> None: ...

    def models(self) -> ModelsPage: ...

    def model_version(self, version: str) -> ModelVersion: ...

    def training(self, training_id: str) -> TrainingJob: ...

    def wait_training(self, training_id: str, timeout_s: float = 30.0) -> TrainingJob: ...


# --------------------------------------------------------------------------- per-request bookkeeping


@dataclass
class _CallOutcome:
    """What a handler learned about its request, read by the recorder after the handler returns."""

    tool: str | None = None
    ok: bool = True
    error_code: str | None = None
    error_message: str | None = None
    recovery: str | None = None
    run_id: str | None = None
    job_id: str | None = None


# Set by the recorder around ``call_next``; handlers run in the same task, so they see this request's object.
_OUTCOME: ContextVar[_CallOutcome | None] = ContextVar("bia_mcp_outcome", default=None)


def _outcome() -> _CallOutcome:
    current = _OUTCOME.get()
    return current if current is not None else _CallOutcome()


@dataclass(frozen=True)
class _StreamSession:
    """Identity of one stream connection (embedded stdio or an in-memory test client)."""

    session_id: str
    transport: TransportName


async def _bookkeeping(name: str, fn: Callable[..., None], *args: Any) -> None:
    """Call an App bookkeeping method without ever disturbing the protocol stream.

    Shielded so a record survives a request that is being torn down, bounded so a
    stuck App cannot hold a response, and any failure is logged, never raised.
    """
    try:
        with anyio.move_on_after(_BOOKKEEPING_TIMEOUT_S, shield=True) as scope:
            await anyio.to_thread.run_sync(partial(fn, *args), abandon_on_cancel=True)
        if scope.cancelled_caught:
            logger.warning("MCP %s did not finish within %.0f s", name, _BOOKKEEPING_TIMEOUT_S)
    except Exception:
        logger.warning("MCP %s failed", name, exc_info=True)


@dataclass
class _HttpActivity:
    in_flight: int = 0
    last: float = 0.0


class _Sessions:
    """Which MCP sessions the App has seen, plus HTTP activity for idle expiry.

    Lives on the event loop only (ASGI layer, middleware, sweeper), so it needs no
    lock. ``gone`` reaches the App only for sessions ``seen`` announced.
    """

    def __init__(self, app: McpApp, idle_timeout_s: float) -> None:
        self._app = app
        self._idle_timeout_s = idle_timeout_s
        self._seen: set[str] = set()
        self._http: dict[str, _HttpActivity] = {}

    async def seen(self, session_id: str, client: str | None, transport: TransportName) -> None:
        self._seen.add(session_id)
        await _bookkeeping("mcp_client_seen", self._app.mcp_client_seen, session_id, client, transport)

    async def gone(self, session_id: str) -> None:
        self._http.pop(session_id, None)
        if session_id in self._seen:
            self._seen.discard(session_id)
            await _bookkeeping("mcp_client_gone", self._app.mcp_client_gone, session_id)

    def http_opened(self, session_id: str) -> None:
        self._http[session_id] = _HttpActivity(last=anyio.current_time())

    def http_started(self, session_id: str) -> None:
        self._http.setdefault(session_id, _HttpActivity()).in_flight += 1

    def http_finished(self, session_id: str) -> None:
        activity = self._http.get(session_id)
        if activity is not None:
            activity.in_flight = max(0, activity.in_flight - 1)
            activity.last = anyio.current_time()

    async def expire_idle(self) -> None:
        """Announce sessions the SDK closes for inactivity (same rule: nothing in flight for the timeout)."""
        while True:
            await anyio.sleep(_IDLE_SWEEP_INTERVAL_S)
            now = anyio.current_time()
            for session_id, activity in list(self._http.items()):
                if activity.in_flight == 0 and now - activity.last >= self._idle_timeout_s + _IDLE_GRACE_S:
                    logger.info("MCP session %s expired after inactivity", session_id[:12])
                    await self.gone(session_id)

    async def close_all(self) -> None:
        for session_id in list(self._seen | set(self._http)):
            await self.gone(session_id)


def _client_info(ctx: ServerRequestContext[Any, Any]) -> tuple[str, str] | None:
    """``(name, version)`` of the peer: from ``initialize`` params, else from the negotiated session."""
    if ctx.method == "initialize":
        info = (ctx.params or {}).get("clientInfo")
        if isinstance(info, Mapping) and isinstance(info.get("name"), str) and info["name"]:
            version = info.get("version")
            return info["name"], version if isinstance(version, str) else ""
        return None
    params = ctx.session.client_params
    if params is None:
        return None
    return params.client_info.name, params.client_info.version


def _client_label(info: tuple[str, str] | None) -> str | None:
    if info is None:
        return None
    name, version = info
    return f"{name}/{version}" if version else name


def _error_code(error: types.ErrorData) -> str:
    data = error.data
    if isinstance(data, Mapping) and isinstance(data.get("code"), str):
        return str(data["code"])
    return f"JSONRPC_{error.code}"


class _Recorder:
    """Outermost SDK middleware: one ``McpCallRecord`` per JSON-RPC request, session liveness per message.

    HTTP requests are identified by their ``Mcp-Session-Id`` header (the
    ``initialize`` POST has none yet, so its session is announced by the
    ``notifications/initialized`` that follows); stream connections carry
    their identity in ``stream``. Requests relayed by the stdio bridge carry
    ``X-BIA-Transport: stdio-proxy`` and are logged as ``stdio`` here, once —
    the bridge itself records nothing.
    """

    def __init__(self, app: McpApp, sessions: _Sessions, stream: _StreamSession | None) -> None:
        self._app = app
        self._sessions = sessions
        self._stream = stream

    def _origin(self, ctx: ServerRequestContext[Any, Any]) -> tuple[TransportName, str | None]:
        if self._stream is not None:
            return self._stream.transport, self._stream.session_id
        request = ctx.request
        if isinstance(request, Request):
            proxied = request.headers.get(TRANSPORT_HEADER, "").strip().lower() == STDIO_PROXY
            return ("stdio" if proxied else "http"), request.headers.get(MCP_SESSION_ID_HEADER)
        return "http", None

    async def __call__(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
        transport, session_id = self._origin(ctx)
        if ctx.request_id is None:
            result = await call_next(ctx)
            if ctx.method == "notifications/initialized" and session_id is not None and self._stream is None:
                await self._sessions.seen(session_id, _client_label(_client_info(ctx)), transport)
            return result

        outcome = _CallOutcome()
        if ctx.method == "tools/call" and isinstance((ctx.params or {}).get("name"), str):
            outcome.tool = str((ctx.params or {})["name"])
        token = _OUTCOME.set(outcome)
        ts = datetime.now(UTC)
        started = time.perf_counter()
        try:
            result = await call_next(ctx)
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            error = handler_exception_to_error_data(exc) or types.ErrorData(
                code=types.INTERNAL_ERROR, message="Internal error"
            )
            outcome.ok = False
            outcome.error_code = outcome.error_code or _error_code(error)
            outcome.error_message = outcome.error_message or error.message
            response = error_message(ctx.request_id, error.code, error.message, error.data)
            await self._finish(ctx, transport, session_id, outcome, ts, latency_ms, response)
            raise
        finally:
            _OUTCOME.reset(token)
        latency_ms = (time.perf_counter() - started) * 1000.0
        await self._finish(ctx, transport, session_id, outcome, ts, latency_ms, result_message(ctx.request_id, result))
        return result

    async def _finish(
        self,
        ctx: ServerRequestContext[Any, Any],
        transport: TransportName,
        session_id: str | None,
        outcome: _CallOutcome,
        ts: datetime,
        latency_ms: float,
        response: dict[str, Any],
    ) -> None:
        try:
            client = _client_label(_client_info(ctx))
            # HTTP sessions are announced by notifications/initialized; a stream knows its session at initialize.
            if session_id is not None and (ctx.method != "initialize" or self._stream is not None):
                await self._sessions.seen(session_id, client, transport)
            request = dumps(
                request_message(ctx.request_id, ctx.method, dict(ctx.params) if ctx.params is not None else None)
            )
            answer = dumps(response)
            record = McpCallRecord(
                call_id=uuid.uuid4().hex,
                ts=ts,
                client=client,
                transport=transport,
                session_id=session_id,
                method=ctx.method,
                tool=outcome.tool,
                request_bytes=len(request.encode("utf-8")),
                response_bytes=len(answer.encode("utf-8")),
                latency_ms=round(latency_ms, 3),
                ok=outcome.ok,
                error_code=outcome.error_code,
                error_message=outcome.error_message,
                recovery=outcome.recovery,
                run_id=outcome.run_id,
                job_id=outcome.job_id,
            )
            exchange = McpExchange(
                request=request[:EXCHANGE_TEXT_LIMIT],
                response=answer[:EXCHANGE_TEXT_LIMIT],
                request_truncated=len(request) > EXCHANGE_TEXT_LIMIT,
                response_truncated=len(answer) > EXCHANGE_TEXT_LIMIT,
            )
        except Exception:
            logger.warning("MCP call record for %s could not be built", ctx.method, exc_info=True)
            return
        await _bookkeeping("record_mcp_call", self._app.record_mcp_call, record, exchange)


# --------------------------------------------------------------------------- results and errors


def _text_result(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=text)])


def _error_result(error: BiaError) -> types.CallToolResult:
    """The SDK tool-error signal; the single text block is the compact ``ErrorPayload``."""
    return types.CallToolResult(content=[types.TextContent(text=model_text(error.payload()))], is_error=True)


def _budget_size(result: BaseModel) -> int:
    """Upper bound of the complete response bytes of ``result`` (see ``ENVELOPE_RESERVE``)."""
    return size(result.model_dump(mode="json", by_alias=True, exclude_none=True)) + ENVELOPE_RESERVE


def _argument_name(loc: Sequence[int | str], *, domain: bool) -> str | None:
    """Tool argument named by a pydantic error location (domain ``plane.c`` is the ``channel`` argument)."""
    if not loc:
        return None
    if domain and loc[0] in ("plane", "params") and len(loc) > 1:
        name = str(loc[1])
        return "channel" if loc[0] == "plane" and name == "c" else name
    return str(loc[0])


def _invalid_argument(exc: ValidationError, *, domain: bool = False) -> BiaError:
    first = exc.errors(include_url=False)[0]
    name = _argument_name(first["loc"], domain=domain)
    message = invalid_value_message(first["type"], name, first["msg"])
    return BiaError(ErrorCode.INVALID_ARGUMENT, message, field=name)


def _resource_error(error: BiaError) -> MCPError:
    """JSON-RPC error for a failed resource read; ``data`` carries the ``ErrorPayload``."""
    if error.code is ErrorCode.RUN_NOT_FOUND or (error.code is ErrorCode.INVALID_ARGUMENT and error.field == "uri"):
        code = _RESOURCE_NOT_FOUND
    elif error.code is ErrorCode.INVALID_ARGUMENT:
        code = types.INVALID_PARAMS
    else:
        code = types.INTERNAL_ERROR
    return MCPError(code, error.message, data=model_dict(error.payload()))


def _internal_error(what: str) -> BiaError:
    return BiaError(ErrorCode.INTERNAL, f"{what} failed unexpectedly.")


def fit_png(data: bytes, limit: int = OVERLAY_PNG_BUDGET) -> tuple[bytes, bool]:
    """Return ``data`` unchanged when it fits ``limit``, else a halved-and-halved-again PNG that fits.

    The stored overlay is normally within budget and is served byte for byte
    (its SHA-256 then equals the manifest entry); the second item tells whether
    a reduced copy was produced instead.
    """
    if len(data) <= limit:
        return data, False
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
    while image.width > 1 or image.height > 1:
        image = image.resize((max(1, image.width // 2), max(1, image.height // 2)), Image.Resampling.BOX)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        if buffer.tell() <= limit:
            return buffer.getvalue(), True
    raise BiaError(ErrorCode.INTERNAL, "The overlay cannot be reduced below the size limit.")


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """SDK DNS-rebinding settings that mirror the API security middleware in front of ``/mcp``.

    Loopback bind: the SDK accepts exactly the hosts the API accepts —
    ``127.0.0.1``, ``localhost``, ``[::1]`` (and the bind address) with the
    configured port — so the endpoint stays protected even if it is mounted
    without that middleware. Non-loopback bind (the container): any ``Host`` is
    accepted and the API middleware's bearer token is the protection, so the
    SDK check is disabled rather than contradicting it.
    """
    if not settings.is_loopback_bind:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    bind = settings.host.lower()
    if ":" in bind and not bind.startswith("["):
        bind = f"[{bind}]"
    names = dict.fromkeys(("127.0.0.1", "localhost", "[::1]", bind))
    hosts = [f"{name}:{settings.port}" for name in names]
    if settings.port == 80:
        hosts += list(names)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=[f"http://{host}" for host in hosts],
    )


_TOOL_LIST: Final = types.ListToolsResult(tools=[spec.tool() for spec in TOOLS.values()])


def _tool_input_schema(name: str) -> Mapping[str, Any] | None:
    spec = TOOLS.get(name)
    return spec.input_schema if spec is not None else None


# --------------------------------------------------------------------------- the handle


class _McpEndpoint:
    """ASGI callable for ``/mcp``.

    CRITICAL: this must stay a class instance, not a function or bound method:
    Starlette's ``Route`` wraps functions and methods as request/response
    handlers and passes only other callables through as raw ASGI apps.
    """

    def __init__(self, handle: McpServerHandle) -> None:
        self._handle = handle

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._handle._serve_http(scope, receive, send)


TRAINING_PREFIX: Final = "train_"
TRAINING_EPOCHS_SHOWN: Final = 20  # newest epochs of a training job or version in a tool result
TRAINING_LOG_LINES_SHOWN: Final = 10


ToolRunner = Callable[[ServerRequestContext[Any, Any], Any, _CallOutcome], Awaitable[types.CallToolResult]]


class McpServerHandle:
    """The product MCP server bound to one App.

    ``asgi_app`` serves streamable HTTP wherever it is mounted; ``lifespan()``
    must be entered (once at a time) while it serves. ``serve_streams`` runs one
    stream connection (embedded stdio, in-memory tests) until its read side closes.
    """

    def __init__(self, app: McpApp) -> None:
        self._app = app
        self._sessions = _Sessions(app, SESSION_IDLE_TIMEOUT_S)
        self._tools: dict[str, ToolRunner] = {
            "overview": self._overview,
            "find_images": self._find_images,
            "inspect_image": self._inspect_image,
            "segment": self._segment,
            "job": self._job,
            "measurements": self._measurements,
            "compare_runs": self._compare_runs,
            "segment_batch": self._segment_batch,
            "experiment_stats": self._experiment_stats,
            "models": self._models,
        }
        self._http_server = self._build_server(None)
        self._manager: StreamableHTTPSessionManager | None = None
        self.asgi_app: ASGIApp = _McpEndpoint(self)

    # ------------------------------------------------------------------ lifecycle

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Run the SDK session manager and the session-expiry sweeper while the HTTP endpoint serves."""
        if self._manager is not None:
            raise RuntimeError("the MCP endpoint lifespan is already running")
        manager = StreamableHTTPSessionManager(
            app=self._http_server,
            json_response=True,
            stateless=False,
            security_settings=transport_security(self._app.settings),
            session_idle_timeout=SESSION_IDLE_TIMEOUT_S,
        )
        try:
            async with manager.run(), anyio.create_task_group() as tg:
                tg.start_soon(self._sessions.expire_idle)
                self._manager = manager
                try:
                    yield
                finally:
                    self._manager = None
                    tg.cancel_scope.cancel()
        finally:
            with anyio.CancelScope(shield=True):
                await self._sessions.close_all()

    async def serve_streams(
        self,
        read_stream: ReadStream[SessionMessage | Exception],
        write_stream: WriteStream[SessionMessage],
        *,
        transport: TransportName = "stdio",
        session_id: str | None = None,
    ) -> None:
        """Serve one stream connection (either protocol era) until ``read_stream`` ends.

        ``transport`` is ``stdio`` for the embedded stdio server and ``in-process`` for the Studio's
        assistant; ``session_id`` lets an in-process client find its own records in the traffic log.
        """
        stream = _StreamSession(session_id=session_id or f"{transport}-{uuid.uuid4().hex[:16]}", transport=transport)
        server = self._build_server(stream)
        try:
            await server.run(read_stream, write_stream, server.create_initialization_options())
        finally:
            with anyio.CancelScope(shield=True):
                await self._sessions.gone(stream.session_id)

    def _build_server(self, stream: _StreamSession | None) -> Server[Any]:
        server: Server[Any] = Server(
            SERVER_NAME,
            version=__version__,
            title=SERVER_TITLE,
            instructions=INSTRUCTIONS,
            get_tool_input_schema=_tool_input_schema,
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool,
            on_list_resources=self._list_resources,
            on_list_resource_templates=self._list_resource_templates,
            on_read_resource=self._read_resource,
        )
        server.middleware.insert(0, _Recorder(self._app, self._sessions, stream))
        return server

    async def _serve_http(self, scope: Scope, receive: Receive, send: Send) -> None:
        manager = self._manager
        if manager is None:
            body = dumps(error_message(None, types.INTERNAL_ERROR, "The MCP endpoint is not running."))
            await Response(body, status_code=503, media_type="application/json")(scope, receive, send)
            return
        if scope["type"] != "http":
            await manager.handle_request(scope, receive, send)
            return
        session_id = Headers(scope=scope).get(MCP_SESSION_ID_HEADER)
        status: int | None = None
        opened: str | None = None

        async def observe(message: Message) -> None:
            nonlocal status, opened
            if message["type"] == "http.response.start":
                status = int(message["status"])
                if session_id is None:
                    opened = Headers(raw=message.get("headers", [])).get(MCP_SESSION_ID_HEADER)
            await send(message)

        if session_id is not None:
            self._sessions.http_started(session_id)
        try:
            await manager.handle_request(scope, receive, observe)
        finally:
            if session_id is not None:
                self._sessions.http_finished(session_id)
                ended = status == 404 or (scope.get("method") == "DELETE" and status is not None and status < 300)
                if ended:
                    with anyio.CancelScope(shield=True):
                        await self._sessions.gone(session_id)
            elif opened is not None and status is not None and status < 400:
                self._sessions.http_opened(opened)

    # ------------------------------------------------------------------ App access

    @staticmethod
    async def _call(fn: Callable[[], _T], *, abandon: bool = True) -> _T:
        """Run a blocking App method in a worker thread.

        ``abandon=True`` lets a cancelled request return at once while the
        thread finishes on its own (reads and waits); state changes pass
        ``False`` so the caller always learns their result.
        """
        return await anyio.to_thread.run_sync(fn, abandon_on_cancel=abandon)

    # ------------------------------------------------------------------ catalog handlers

    async def _list_tools(
        self, ctx: ServerRequestContext[Any, Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return _TOOL_LIST

    async def _call_tool(
        self, ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        outcome = _outcome()
        outcome.tool = params.name
        spec = TOOLS.get(params.name)
        if spec is None:
            unknown = BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unknown tool {params.name!r}.",
                field="name",
                recovery="Call tools/list; the tools are " + ", ".join(TOOLS) + ".",
            )
            outcome.ok, outcome.error_code = False, unknown.code.value
            outcome.error_message, outcome.recovery = unknown.message, unknown.recovery
            raise MCPError(types.INVALID_PARAMS, unknown.message, data=model_dict(unknown.payload()))
        try:
            args = spec.args_model.model_validate(params.arguments or {})
        except ValidationError as exc:
            return self._failed(outcome, _invalid_argument(exc))
        try:
            return await self._tools[spec.name](ctx, args, outcome)
        except BiaError as exc:
            return self._failed(outcome, exc)
        except Exception:
            logger.exception("MCP tool %s failed", spec.name)
            return self._failed(outcome, _internal_error(f"Tool {spec.name}"))

    @staticmethod
    def _failed(outcome: _CallOutcome, error: BiaError) -> types.CallToolResult:
        outcome.ok = False
        outcome.error_code = error.code.value
        outcome.error_message, outcome.recovery = error.message, error.recovery
        return _error_result(error)

    # ------------------------------------------------------------------ tools

    async def _overview(
        self, ctx: ServerRequestContext[Any, Any], args: Any, outcome: _CallOutcome
    ) -> types.CallToolResult:
        overview = await self._call(self._app.overview)
        runs = list(overview.recent_runs)
        while True:
            result = _text_result(model_text(overview.model_copy(update={"recent_runs": runs})))
            if _budget_size(result) <= OVERVIEW_BUDGET or not runs:
                break
            runs.pop()  # newest first: the oldest listed run goes first
        if _budget_size(result) > OVERVIEW_BUDGET:
            logger.warning("overview exceeds its %d-byte budget even without recent runs", OVERVIEW_BUDGET)
        return result

    async def _find_images(
        self, ctx: ServerRequestContext[Any, Any], args: FindImagesArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        def fetch(limit: int) -> ImagePage:
            return self._app.find_images(query=args.query, folder=args.folder, limit=limit, cursor=args.cursor)

        _, result = await self._fit_page(fetch, "items", args.limit)
        return result

    async def _inspect_image(
        self, ctx: ServerRequestContext[Any, Any], args: InspectImageArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        metadata = await self._call(partial(self._app.inspect_image, args.ref))
        data = model_dict(metadata)
        result = _text_result(dumps(data))
        channels: list[Any] = list(data.get("channels", []))
        keep = len(channels)
        # Many-channel images (multiplexed imaging) can outgrow the budget; keep the leading channels.
        while _budget_size(result) > INSPECT_BUDGET and keep > 0:
            keep -= 1
            trimmed = {**data, "channels": channels[:keep], "channels_omitted": len(channels) - keep}
            result = _text_result(dumps(trimmed))
        return result

    async def _segment(
        self, ctx: ServerRequestContext[Any, Any], args: SegmentArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        given = args.model_fields_set
        try:
            request = SegmentRequest(
                ref=args.ref,
                plane=PlaneSelection(**{name: getattr(args, arg) for arg, name in _PLANE_ARGS.items() if arg in given}),
                params=SegmentationParams(**{name: getattr(args, name) for name in _PARAM_ARGS if name in given}),
                parent_run=args.parent_run,
                idempotency_key=args.idempotency_key,
            )
        except ValidationError as exc:
            raise _invalid_argument(exc, domain=True) from None
        info = _client_info(ctx)
        client = f"mcp:{info[0] if info is not None else 'unknown'}"
        job = await self._call(partial(self._app.start_segmentation, request, client), abandon=False)
        outcome.job_id, outcome.run_id = job.job_id, job.run_id
        return _text_result(
            dumps(
                {
                    "job_id": job.job_id,
                    "run_id": job.run_id,
                    "state": job.state,
                    "queue_position": job.queue_position,
                }
            )
        )

    async def _job(
        self, ctx: ServerRequestContext[Any, Any], args: JobArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        outcome.job_id = args.job_id
        if args.job_id.startswith(TRAINING_PREFIX):
            return await self._training_job(args)
        job = await self._call(
            partial(self._app.job, args.job_id, args.action, args.timeout_s), abandon=args.action != "cancel"
        )
        outcome.run_id = job.run_id
        return _text_result(model_text(job))

    async def _measurements(
        self, ctx: ServerRequestContext[Any, Any], args: MeasurementsArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        outcome.run_id = args.run_id

        def fetch(limit: int) -> MeasurementsPage:
            return self._app.measurements(
                args.run_id,
                filter=args.filter,
                sort=args.sort,
                descending=args.descending,
                columns=args.columns,
                limit=limit,
                cursor=args.cursor,
            )

        _, result = await self._fit_page(fetch, "rows", args.limit)
        if args.include_overlay:
            # The PNG is an explicitly requested binary payload with its own 512 KiB budget;
            # the JSON block above keeps the ordinary 16 KiB result budget.
            png = await self._call(partial(self._app.overlay_png, args.run_id))
            png, _ = await anyio.to_thread.run_sync(fit_png, png, OVERLAY_PNG_BUDGET)
            result.content.append(types.ImageContent(data=base64.b64encode(png).decode("ascii"), mime_type="image/png"))
        return result

    async def _training_job(self, args: JobArgs) -> types.CallToolResult:
        """Training jobs (``train_*``) through ``job``: status and wait only; the owner stops them in the Studio."""
        if args.action == "cancel":
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "Training jobs are stopped by their owner, not through MCP.",
                field="action",
                recovery="Use action=status or wait; stop it in the Training tab or with Ctrl+C on bia train.",
            )
        if args.action == "wait":
            job = await self._call(partial(self._app.wait_training, args.job_id, args.timeout_s))
        else:
            job = await self._call(partial(self._app.training, args.job_id))
        data = model_dict(job)
        data["history"] = data["history"][-TRAINING_EPOCHS_SHOWN:]
        data["log"] = data["log"][-TRAINING_LOG_LINES_SHOWN:]
        return _text_result(dumps(data))

    async def _models(
        self, ctx: ServerRequestContext[Any, Any], args: ModelsArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        if args.action == "list":
            if args.version is not None:
                raise BiaError(ErrorCode.INVALID_ARGUMENT, "version belongs to action=describe.", field="version")
            data = model_dict(await self._call(self._app.models))
            result = _text_result(dumps(data))
            # Registry page budget: drop the oldest versions first (newest are listed last).
            while _budget_size(result) > RESULT_BUDGET and len(data["versions"]) > 1:
                data["versions"] = data["versions"][1:]
                data["versions_truncated"] = True
                result = _text_result(dumps(data))
            return result
        if args.version is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "action=describe needs version.",
                field="version",
                recovery="Call models with action=list for the versions.",
            )
        data = model_dict(await self._call(partial(self._app.model_version, args.version)))
        result = _text_result(dumps(data))
        if _budget_size(result) > RESULT_BUDGET and data.get("training_set"):
            data["training_set"]["images"] = []  # counts, hash and split sizes stay
            data["training_set_images_omitted"] = True
            result = _text_result(dumps(data))
        for key in ("train_losses", "val_losses"):
            if _budget_size(result) > RESULT_BUDGET:
                data[key] = data[key][-TRAINING_EPOCHS_SHOWN:]
                data["losses_truncated"] = True
                result = _text_result(dumps(data))
        return result

    async def _compare_runs(
        self, ctx: ServerRequestContext[Any, Any], args: CompareRunsArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        outcome.run_id = args.run_b
        report = await self._call(partial(self._app.compare_runs, args.run_a, args.run_b))
        data = model_dict(report)
        result = _text_result(dumps(data))
        # Keep the 8 KiB budget: drop the area histogram first, then trailing diff entries.
        if _budget_size(result) > COMPARE_BUDGET and "area" in data:
            data["area"] = {k: v for k, v in data["area"].items() if k not in ("bin_edges", "counts_a", "counts_b")}
            result = _text_result(dumps(data))
        while _budget_size(result) > COMPARE_BUDGET and data.get("manifest_diff"):
            data["manifest_diff"] = data["manifest_diff"][:-1]
            data["diff_truncated"] = True
            result = _text_result(dumps(data))
        return result

    async def _segment_batch(
        self, ctx: ServerRequestContext[Any, Any], args: SegmentBatchArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        given = args.model_fields_set
        if args.batch_id is None:
            control = [name for name in ("action", "timeout_s", "cursor") if name in given]  # limit pages both
            if control:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"{control[0]} needs batch_id.",
                    field=control[0],
                    recovery="Pass the batch_id returned when the batch started.",
                )
            try:
                plane = PlaneSelection(
                    **{name: getattr(args, arg) for arg, name in _PLANE_ARGS.items() if arg in given}
                )
                params = SegmentationParams(**{name: getattr(args, name) for name in _PARAM_ARGS if name in given})
                request = BatchRequest(
                    refs=args.refs,
                    query=args.query,
                    folder=args.folder,
                    plane=plane,
                    params=params,
                    idempotency_key=args.idempotency_key,
                )
            except ValidationError as exc:
                raise _invalid_argument(exc, domain=True) from None
            info = _client_info(ctx)
            client = f"mcp:{info[0] if info is not None else 'unknown'}"
            started = await self._call(partial(self._app.start_batch, request, client), abandon=False)
            batch_id, action, timeout_s = started.batch_id, "status", 0.0
        else:
            selection = [name for name in _BATCH_START_ARGS if name in given]
            if selection:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"{selection[0]} cannot be combined with batch_id.",
                    field=selection[0],
                    recovery="Repeat the original start arguments with the same idempotency_key to resume.",
                )
            batch_id, action, timeout_s = args.batch_id, args.action, args.timeout_s

        def fetch(limit: int, action: Literal["status", "wait", "cancel"] = action) -> BatchInfo:
            return self._app.batch(batch_id, action, timeout_s, limit, args.cursor)

        limit = args.limit
        page = await self._call(partial(fetch, limit), abandon=action != "cancel")
        result = _text_result(dumps(_batch_result(page)))
        while (total := _budget_size(result)) > RESULT_BUDGET and len(page.items) > 1:
            per_item = max(1.0, total / len(page.items))
            limit = max(1, min(len(page.items) - 1, int(RESULT_BUDGET // per_item) - 1))
            page = await self._call(partial(fetch, limit, "status"))  # the action already took effect
            result = _text_result(dumps(_batch_result(page)))
        outcome.job_id = page.batch_id
        return result

    async def _experiment_stats(
        self, ctx: ServerRequestContext[Any, Any], args: ExperimentStatsArgs, outcome: _CallOutcome
    ) -> types.CallToolResult:
        """The ``bia.stats/1`` document of REST and CLI, shortened (``truncated``) when it exceeds 16 KiB."""
        result = await self._call(
            partial(self._app.experiment_stats, args.experiment_id, args.metric, args.test_family)
        )
        outcome.job_id = result.batch_id

        def fits(candidate: StatsResult) -> bool:
            return _budget_size(_text_result(model_text(candidate))) <= RESULT_BUDGET

        return _text_result(model_text(compact_stats(result, fits)))

    async def _fit_page(
        self, fetch: Callable[[int], _PageT], rows_field: str, limit: int
    ) -> tuple[_PageT, types.CallToolResult]:
        """Fetch a page and, while its result exceeds the 16 KiB budget, fetch a shorter one.

        The App is asked again with a smaller ``limit`` (rather than rows being
        cut here) so ``next_cursor`` always comes from the App and continues
        exactly after the last returned row.
        """
        page = await self._call(partial(fetch, limit))
        result = _text_result(model_text(page))
        while (total := _budget_size(result)) > RESULT_BUDGET:
            rows: list[Any] = getattr(page, rows_field)
            if len(rows) <= 1:
                logger.warning("a single %s entry exceeds the %d-byte result budget", rows_field, RESULT_BUDGET)
                break
            fixed = _budget_size(_text_result(model_text(page.model_copy(update={rows_field: []}))))
            per_row = max(1.0, (total - fixed) / len(rows))
            limit = max(1, min(len(rows) - 1, int((RESULT_BUDGET - fixed) // per_row)))
            page = await self._call(partial(fetch, limit))
            result = _text_result(model_text(page))
        return page, result

    # ------------------------------------------------------------------ resources

    async def _list_resource_templates(
        self, ctx: ServerRequestContext[Any, Any], params: types.PaginatedRequestParams | None
    ) -> types.ListResourceTemplatesResult:
        return types.ListResourceTemplatesResult(resource_templates=list(RESOURCE_TEMPLATES))

    async def _list_resources(
        self, ctx: ServerRequestContext[Any, Any], params: types.PaginatedRequestParams | None
    ) -> types.ListResourcesResult:
        """Artifacts of the most recent succeeded runs; any run is readable through the templates."""
        try:
            overview = await self._call(self._app.overview)
        except BiaError as exc:
            raise _resource_error(exc) from None
        except Exception:
            logger.exception("listing MCP resources failed")
            raise _resource_error(_internal_error("Listing resources")) from None
        resources: list[types.Resource] = []
        for run in [r for r in overview.recent_runs if r.status == "succeeded"][:_LISTED_RUNS]:
            for name, mime_type in RUN_ARTIFACTS.items():
                uri = f"bia://runs/{run.run_id}/{name}"
                resources.append(types.Resource(name=f"{run.run_id}/{name}", uri=uri, mime_type=mime_type))
        result = types.ListResourcesResult(resources=resources)
        while resources and _budget_size(result) > RESULT_BUDGET:
            del resources[-len(RUN_ARTIFACTS) :]
            result = types.ListResourcesResult(resources=resources)
        return result

    async def _read_resource(
        self, ctx: ServerRequestContext[Any, Any], params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        outcome = _outcome()
        uri = params.uri
        experiment = _EXPERIMENT_URI.fullmatch(uri)
        if experiment is not None:
            try:
                contents = await self._experiment_contents(
                    uri, experiment["experiment_id"], experiment["key"], experiment["name"]
                )
            except BiaError as exc:
                raise _resource_error(exc) from None
            except Exception:
                logger.exception("reading MCP resource %s failed", uri)
                raise _resource_error(_internal_error(f"Reading {experiment['name']}")) from None
            return types.ReadResourceResult(contents=[contents])
        match = _RUN_URI.fullmatch(uri)
        if match is None or match["name"] not in RUN_ARTIFACTS:
            raise _resource_error(
                BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"Unknown resource {uri!r}.",
                    field="uri",
                    recovery="Read bia://runs/{run_id}/measurements.csv, overlay.png or manifest.json, "
                    "or a file of experiment_stats (files.uri + name).",
                )
            )
        run_id, name = match["run_id"], match["name"]
        outcome.run_id = run_id
        try:
            if _SAFE_RUN_ID.fullmatch(run_id) is None:
                raise BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id!r} does not exist.", field="run_id")
            contents = await self._artifact_contents(uri, run_id, name)
        except BiaError as exc:
            raise _resource_error(exc) from None
        except Exception:
            logger.exception("reading MCP resource %s failed", uri)
            raise _resource_error(_internal_error(f"Reading {name}")) from None
        return types.ReadResourceResult(contents=[contents])

    async def _artifact_contents(
        self, uri: str, run_id: str, name: str
    ) -> types.TextResourceContents | types.BlobResourceContents:
        mime_type = RUN_ARTIFACTS[name]
        if name == "manifest.json":
            manifest = await self._call(partial(self._app.get_run, run_id))
            return types.TextResourceContents(uri=uri, mime_type=mime_type, text=model_text(manifest))
        if name == "overlay.png":
            original = await self._call(partial(self._app.overlay_png, run_id))
            png, reduced = await anyio.to_thread.run_sync(fit_png, original, OVERLAY_PNG_BUDGET)
            meta = None
            if reduced:
                meta = {
                    "bia/artifact_bytes": len(original),
                    "bia/artifact_sha256": hashlib.sha256(original).hexdigest(),
                }
            return types.BlobResourceContents(
                uri=uri, mime_type=mime_type, blob=base64.b64encode(png).decode("ascii"), meta=meta
            )
        path = await self._call(partial(self._app.artifact_path, run_id, name))
        data = await anyio.to_thread.run_sync(_read_bounded, path, _MAX_CSV_RESOURCE_BYTES, run_id)
        return types.TextResourceContents(uri=uri, mime_type=mime_type, text=data.decode("utf-8"))

    async def _experiment_contents(
        self, uri: str, experiment_id: str, key: str, name: str
    ) -> types.TextResourceContents | types.BlobResourceContents:
        path = await self._call(partial(self._app.experiment_file, experiment_id, key, name))
        data = await anyio.to_thread.run_sync(_read_bounded, path, _MAX_CSV_RESOURCE_BYTES, name)
        mime_type = _EXPERIMENT_MEDIA.get(name.rsplit(".", 1)[-1], "application/octet-stream")
        if mime_type in {"image/png", "application/pdf"}:
            return types.BlobResourceContents(uri=uri, mime_type=mime_type, blob=base64.b64encode(data).decode("ascii"))
        return types.TextResourceContents(uri=uri, mime_type=mime_type, text=data.decode("utf-8"))


def compact_stats(result: StatsResult, fits: Callable[[StatsResult], bool]) -> StatsResult:
    """A shorter copy of ``result`` for a size-limited consumer (the 16 KiB MCP result), or ``result`` itself.

    REST, the CLI and the Studio always get the complete result; only the MCP
    tool calls this. In order, until ``fits`` accepts the copy: conditions
    without analysed wells are left out, the Methods text is shortened (the
    full text is ``methods.txt``), then the last conditions (never the
    reference) are left out of ``groups`` and ``comparisons``. ``truncated``
    and a note say so; the complete result stays readable as ``files.uri`` +
    ``result.json``.
    """
    if fits(result):
        return result
    out = result.model_copy(deep=True)
    total = len(out.groups)
    out.groups = [g for g in out.groups if g.n_wells > 0 or g.condition == out.reference]
    out.truncated = True
    note_index = min(1, len(out.notes))
    out.notes.insert(note_index, "")

    def describe() -> None:
        out.notes[note_index] = (
            f"Shortened to fit the MCP result size: {len(out.groups)} of {total} conditions are listed "
            f"(conditions without analysed wells first, then the last ones); the complete result is "
            f"{out.files.uri}result.json."
        )

    describe()
    if fits(out):
        return out
    marker = " … (full text: methods.txt)"
    if len(out.methods_text) > 400:
        out.methods_text = out.methods_text[:400].rstrip() + marker
    while not fits(out):
        droppable = [i for i, g in enumerate(out.groups) if g.condition != out.reference]
        if not droppable:
            break
        dropped = out.groups.pop(droppable[-1]).condition
        out.comparisons = [c for c in out.comparisons if c.condition != dropped]
        describe()
    if not fits(out):
        logger.warning("the statistics result exceeds its size limit even with only the reference condition")
    return out


def _batch_result(info: BatchInfo) -> dict[str, Any]:
    """Compact ``segment_batch`` result: the summary without the request, one item page."""
    data: dict[str, Any] = {
        "batch_id": info.batch_id,
        "state": info.state,
        "idempotency_key": info.idempotency_key,
        "counts": model_dict(info.counts),
        "resumes": info.resumes,
        "cancel_requested": info.cancel_requested,
    }
    if info.message:
        data["message"] = info.message
    if info.current is not None:
        data["current"] = info.current
    items = []
    for item in info.items:
        entry: dict[str, Any] = {"index": item.index, "ref": item.ref, "state": item.state}
        if item.run_id:
            entry["run_id"] = item.run_id
        if item.object_count is not None:
            entry["object_count"] = item.object_count
        if item.error is not None:
            entry["error"] = {"code": item.error.code.value, "message": item.error.message}
        items.append(entry)
    data["items"] = items
    if info.next_cursor:
        data["next_cursor"] = info.next_cursor
    return data


def build_mcp_server(app: McpApp) -> McpServerHandle:
    """Create the product MCP server over ``app``.

    The API mounts ``handle.asgi_app`` as
    ``Route("/mcp", endpoint=handle.asgi_app, methods=["GET", "POST", "DELETE"])``
    behind its security middleware and enters ``handle.lifespan()`` in its own lifespan.
    """
    return McpServerHandle(app)


def _read_bounded(path: Path, limit: int, owner: str) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        if path.name != "measurements.csv":
            raise BiaError(
                ErrorCode.INPUT_TOO_LARGE,
                f"{owner} is larger than {limit // (1024 * 1024)} MiB.",
                recovery="Download it through the REST files URL of the experiment_stats result.",
            )
        raise BiaError(
            ErrorCode.INPUT_TOO_LARGE,
            f"measurements.csv of {owner} is larger than {limit // (1024 * 1024)} MiB.",
            recovery=f"Page with the measurements tool or download /api/runs/{owner}/artifacts/measurements.csv.",
        )
    return data
