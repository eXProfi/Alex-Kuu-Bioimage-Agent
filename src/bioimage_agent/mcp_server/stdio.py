"""``bia mcp --transport stdio``: bridge to the running server, or serve an embedded App.

When the Studio server answers ``/health/ready`` the stdio entry is a pure
bridge: newline-delimited JSON-RPC from stdin goes to the server's ``/mcp``
endpoint and every answer goes back to stdout, so the host talks to the same
App, run store and job queue as the Studio. Requests carry
``X-BIA-Transport: stdio-proxy`` and are logged once, by the server, with
transport ``stdio``. Without a server the process builds its own App and serves
the same MCP handlers over stdio. Logs go to stderr only; stdout is the wire.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal
from urllib.parse import urlsplit, urlunsplit

import anyio
import anyio.to_thread
import httpx
import httpx2
import mcp_types as types
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server
from mcp.shared.inbound import (
    MCP_METHOD_HEADER,
    MCP_NAME_HEADER,
    MCP_PROTOCOL_VERSION_HEADER,
    NAME_BEARING_METHODS,
    encode_header_value,
)
from mcp.shared.message import ClientMessageMetadata, SessionMessage

from bioimage_agent.domain.errors import BiaError
from bioimage_agent.logging_setup import configure_logging
from bioimage_agent.settings import Settings

from .server import STDIO_PROXY, TRANSPORT_HEADER, build_mcp_server

if TYPE_CHECKING:
    from mcp.shared._stream_protocols import ReadStream, WriteStream

__all__ = [
    "PROBE_TIMEOUT_S",
    "StdioPlan",
    "bridge",
    "choose_stdio_mode",
    "default_server_url",
    "mcp_endpoint",
    "run_stdio",
]

logger = logging.getLogger(__name__)

PROBE_TIMEOUT_S: Final = 1.5
"""How long ``GET /health/ready`` may take before the server counts as absent."""
DRAIN_TIMEOUT_S: Final = 5.0
"""After stdin closes, how long the bridge still waits for answers already requested."""


@dataclass(frozen=True)
class StdioPlan:
    mode: Literal["proxy", "embedded"]
    mcp_url: str
    health_url: str
    reason: str
    other_store: bool = False
    """The server answered ready but serves a different run store or data root than ``settings``."""


def default_server_url(settings: Settings) -> str:
    """``http://<host>:<port>/mcp`` of the local server; a wildcard bind is reached over loopback."""
    return f"{settings.local_origin}/mcp"


def mcp_endpoint(server_url: str) -> str:
    """The ``/mcp`` endpoint of ``server_url``, which may be the server origin or the endpoint itself."""
    url = server_url.strip()
    parts = urlsplit(url)
    if parts.path in ("", "/"):
        return urlunsplit((parts.scheme, parts.netloc, "/mcp", "", ""))
    return url


def _health_url(mcp_url: str) -> str:
    parts = urlsplit(mcp_url)
    return urlunsplit((parts.scheme, parts.netloc, "/health/ready", "", ""))


def _ready_body(response: httpx.Response) -> dict[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) and body.get("status") == "ready" else None


def choose_stdio_mode(
    settings: Settings, server_url: str | None = None, *, timeout_s: float = PROBE_TIMEOUT_S
) -> StdioPlan:
    """Bridge when the server answers ``/health/ready`` with ready within ``timeout_s``; embed otherwise.

    The default server (no ``server_url``) is bridged to only when its ``store``
    fingerprint equals ``settings.store_fingerprint``: a server of another
    ``BIA_HOME``/``BIA_RUNS_DIR``/``BIA_DATA_ROOT`` on the same port would
    otherwise receive this client's runs and batches. An explicit
    ``server_url`` is always bridged to; a different store is then only reported.
    """
    mcp_url = mcp_endpoint(server_url) if server_url else default_server_url(settings)
    health_url = _health_url(mcp_url)
    try:
        # Environment proxies are ignored: the target is the local Studio server. Only the
        # request is timed; building the client (TLS context) is local work, not the server's.
        with httpx.Client(timeout=timeout_s, trust_env=False) as client:
            started = time.monotonic()
            response = client.get(health_url)
            elapsed = time.monotonic() - started
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        return StdioPlan("embedded", mcp_url, health_url, f"{health_url} unreachable ({type(exc).__name__})")
    body = _ready_body(response) if response.status_code == 200 else None
    if body is None:
        return StdioPlan("embedded", mcp_url, health_url, f"{health_url} answered HTTP {response.status_code}")
    if elapsed > timeout_s:
        return StdioPlan("embedded", mcp_url, health_url, f"{health_url} answered after {elapsed:.1f} s")
    served, local = body.get("store"), settings.store_fingerprint
    if served is not None and served != local:
        detail = (
            f"{health_url} serves run store {served}, this client's settings name store {local} "
            f"({settings.resolved_runs_dir}, data {settings.resolved_data_root})"
        )
        if server_url is None:
            hint = "; set BIA_PORT or --server-url to reach the server of this store"
            return StdioPlan("embedded", mcp_url, health_url, detail + hint, other_store=True)
        return StdioPlan("proxy", mcp_url, health_url, detail + "; bridging as --server-url asks", other_store=True)
    return StdioPlan("proxy", mcp_url, health_url, f"{health_url} is ready")


def run_stdio(settings: Settings, server_url: str | None = None) -> int:
    """Serve MCP on stdin/stdout until stdin closes; returns the process exit code."""
    if not logging.getLogger().handlers:
        configure_logging(settings.log_level)
    plan = choose_stdio_mode(settings, server_url)
    logger.log(
        logging.WARNING if plan.other_store else logging.INFO,
        "stdio MCP %s: %s",
        "bridges to " + plan.mcp_url if plan.mode == "proxy" else "embeds an App",
        plan.reason,
    )
    token = settings.token.get_secret_value() if settings.token is not None else None
    try:
        if plan.mode == "proxy":
            return anyio.run(_run_proxy, plan.mcp_url, token)
        return anyio.run(_run_embedded, settings)
    except KeyboardInterrupt:
        return 130
    except Exception:
        logger.exception("stdio MCP stopped unexpectedly")
        return 1


# --------------------------------------------------------------------------- bridge


class _HeaderStamp:
    """HTTP headers the SDK client session would stamp on each message.

    The bridge relays raw messages, so it reproduces the session's stamping:
    after the ``initialize`` exchange every message carries the negotiated
    ``MCP-Protocol-Version``; a 2026-07-28 request carries the version, method
    and name of its own ``_meta`` envelope. It also tracks requests still
    waiting for an answer.
    """

    def __init__(self) -> None:
        self.version: str | None = None
        self.pending: set[types.RequestId] = set()
        self._initialize_ids: set[types.RequestId] = set()

    def outbound(self, message: types.JSONRPCMessage) -> dict[str, str] | None:
        if isinstance(message, types.JSONRPCRequest):
            self.pending.add(message.id)
            if message.method == "initialize":
                self._initialize_ids.add(message.id)
                return None
            params = message.params or {}
            meta = params.get("_meta")
            modern = meta.get(types.PROTOCOL_VERSION_META_KEY) if isinstance(meta, dict) else None
            if isinstance(modern, str):
                headers = {MCP_PROTOCOL_VERSION_HEADER: modern, MCP_METHOD_HEADER: message.method}
                name_key = NAME_BEARING_METHODS.get(message.method)
                if name_key is not None and isinstance(params.get(name_key), str):
                    headers[MCP_NAME_HEADER] = encode_header_value(params[name_key])
                return headers
        if self.version is not None:
            return {MCP_PROTOCOL_VERSION_HEADER: self.version}
        return None

    def inbound(self, message: types.JSONRPCMessage) -> None:
        if not isinstance(message, types.JSONRPCResponse | types.JSONRPCError) or message.id is None:
            return
        self.pending.discard(message.id)
        if message.id in self._initialize_ids:
            self._initialize_ids.discard(message.id)
            if isinstance(message, types.JSONRPCResponse):
                version = message.result.get("protocolVersion")
                if isinstance(version, str):
                    self.version = version


async def bridge(
    stdio_read: ReadStream[SessionMessage | Exception],
    stdio_write: WriteStream[SessionMessage],
    http_read: ReadStream[SessionMessage | Exception],
    http_write: WriteStream[SessionMessage],
    *,
    drain_timeout_s: float = DRAIN_TIMEOUT_S,
) -> None:
    """Pump JSON-RPC both ways until the client's side (stdin) closes or the server side ends.

    On return both write ends are closed: ``stdio_server()`` only finishes once
    its stdout writer sees the end of ``stdio_write``, and closing
    ``http_write`` lets the HTTP transport end the session (DELETE) on exit.
    """
    stamp = _HeaderStamp()
    try:
        await _pump(stamp, stdio_read, stdio_write, http_read, http_write, drain_timeout_s)
    finally:
        with anyio.CancelScope(shield=True):
            await stdio_write.aclose()
            await http_write.aclose()


async def _pump(
    stamp: _HeaderStamp,
    stdio_read: ReadStream[SessionMessage | Exception],
    stdio_write: WriteStream[SessionMessage],
    http_read: ReadStream[SessionMessage | Exception],
    http_write: WriteStream[SessionMessage],
    drain_timeout_s: float,
) -> None:
    async with anyio.create_task_group() as tg:

        async def server_to_client() -> None:
            async for item in http_read:
                if isinstance(item, Exception):
                    logger.warning("MCP server stream error: %s", item)
                    continue
                stamp.inbound(item.message)
                await stdio_write.send(item)
            logger.info("MCP server connection closed")
            tg.cancel_scope.cancel()

        async def client_to_server() -> None:
            async for item in stdio_read:
                if isinstance(item, Exception):
                    logger.warning("ignored a stdin line that is not JSON-RPC: %s", item)
                    continue
                headers = stamp.outbound(item.message)
                metadata = ClientMessageMetadata(headers=headers) if headers else None
                await http_write.send(SessionMessage(item.message, metadata=metadata))
            # stdin closed: let answers already requested reach stdout, then end the bridge.
            with anyio.move_on_after(drain_timeout_s):
                while stamp.pending:
                    await anyio.sleep(0.05)
            tg.cancel_scope.cancel()

        tg.start_soon(server_to_client)
        tg.start_soon(client_to_server)


async def _run_proxy(mcp_url: str, token: str | None) -> int:
    headers = {TRANSPORT_HEADER: STDIO_PROXY}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    timeout = httpx2.Timeout(30.0, read=300.0)
    async with (
        httpx2.AsyncClient(headers=headers, timeout=timeout, trust_env=False) as http,
        # Closing this transport sends DELETE, which ends the session on the server.
        streamable_http_client(mcp_url, http_client=http) as (http_read, http_write),
        stdio_server() as (stdio_read, stdio_write),
    ):
        await bridge(stdio_read, stdio_write, http_read, http_write)
    return 0


# --------------------------------------------------------------------------- embedded


def _build_embedded_app(settings: Settings) -> Any:
    # Imported here: the App pulls in the engines, which a bridge never needs.
    from bioimage_agent.app import build_app

    return build_app(settings, start_worker=True)


async def _run_embedded(settings: Settings) -> int:
    # The App is built inside stdio_server(), whose fd-level diversion keeps any
    # import-time output of numerical libraries off the protocol stream.
    async with stdio_server() as (read_stream, write_stream):
        try:
            app = await anyio.to_thread.run_sync(partial(_build_embedded_app, settings))
        except BiaError as exc:
            logger.error("the embedded App could not start: %s (%s)", exc.message, exc.code.value)
            return exc.exit_code
        try:
            await build_mcp_server(app).serve_streams(read_stream, write_stream)
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(app.close)
    return 0
