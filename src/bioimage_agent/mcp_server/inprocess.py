"""In-process MCP clients of the product server: the Studio assistant's tool session and the cold start receipt.

Both connect a real SDK :class:`mcp.Client` to :meth:`McpServerHandle.serve_streams`
over memory streams, so their requests pass through the same handlers and the
same traffic recorder as stdio and HTTP clients (transport ``in-process``). Byte
sizes are not measured here: each call is matched to the server's own
``McpCallRecord`` through the session ID, so the Studio, the call log and the
transcript show one number per call.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from typing import Any, Final

import anyio
import mcp_types as types
from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp.shared.memory import create_client_server_memory_streams
from pydantic import ValidationError

from bioimage_agent import __version__
from bioimage_agent.domain.errors import BiaError, ErrorCode, ErrorPayload
from bioimage_agent.domain.types import (
    ColdStartReceipt,
    ColdStartStep,
    McpCallRecord,
    ToolCallOutcome,
    ToolDefinition,
)

from .catalog import RESOURCE_TEMPLATES
from .server import McpApp, McpServerHandle
from .wire import INITIALIZE_BUDGET, OVERVIEW_BUDGET, RESULT_BUDGET, TOOLS_LIST_BUDGET

__all__ = ["COLD_START_CLIENT", "InProcessCaller", "connect_in_process", "measure_cold_start"]

COLD_START_CLIENT: Final = "bia-cold-start"
_CLOSE_TIMEOUT_S: Final = 5.0
_RECENT_CALLS: Final = 200


@asynccontextmanager
async def _pair(streams: Any) -> AsyncIterator[Any]:
    yield streams


def _records(app: McpApp, session_id: str) -> list[McpCallRecord]:
    """This session's recorded requests, oldest first."""
    return [r for r in reversed(app.mcp_calls(limit=_RECENT_CALLS)) if r.session_id == session_id]


class InProcessCaller:
    """``ToolCaller`` over an in-process MCP session. Calls must not overlap (the assistant runs one turn at a time)."""

    def __init__(self, client: Client, app: McpApp, session_id: str, name: str) -> None:
        self._client = client
        self._app = app
        self._session_id = session_id
        self._name = name

    @property
    def client(self) -> str:
        return self._name

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def protocol_version(self) -> str | None:
        version = self._client.protocol_version
        return str(version) if version is not None else None

    @property
    def server_label(self) -> str:
        info = self._client.server_info
        return f"{info.name}/{info.version}" if info is not None else "unknown"

    async def list_tools(self) -> list[ToolDefinition]:
        result = await self._client.list_tools()
        return [
            ToolDefinition(name=t.name, description=t.description or "", input_schema=dict(t.input_schema))
            for t in result.tools
        ]

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolCallOutcome:
        """Call a tool; byte sizes and call ID come from this call's own record, or stay unknown without one."""
        before = {r.call_id for r in _records(self._app, self._session_id)}
        error: ErrorPayload | None = None
        try:
            result = await self._client.call_tool(name, arguments)
        except MCPError as exc:  # JSON-RPC level failure, e.g. an unknown tool name
            data = exc.error.data
            try:
                error = ErrorPayload.model_validate(data)
            except ValidationError:
                error = BiaError(ErrorCode.INVALID_ARGUMENT, exc.error.message).payload()
            text = error.model_dump_json(exclude_none=True)
            is_error = True
        else:
            text = next((block.text for block in result.content if isinstance(block, types.TextContent)), "")
            is_error = bool(result.is_error)
            if is_error:
                try:
                    error = ErrorPayload.model_validate_json(text)
                except ValidationError:
                    error = BiaError(ErrorCode.INTERNAL, text or "The tool failed.").payload()
        # The recorder may skip a record (it never disturbs the protocol), so only a new record of this tool counts.
        record = next(
            (
                r
                for r in reversed(_records(self._app, self._session_id))
                if r.method == "tools/call" and r.tool == name and r.call_id not in before
            ),
            None,
        )
        if record is None:
            return ToolCallOutcome(text=text, is_error=is_error, error=error)
        return ToolCallOutcome(
            text=text,
            is_error=is_error,
            error=error,
            call_id=record.call_id,
            request_bytes=record.request_bytes,
            response_bytes=record.response_bytes,
            latency_ms=record.latency_ms,
        )


@asynccontextmanager
async def connect_in_process(handle: McpServerHandle, app: McpApp, name: str) -> AsyncIterator[InProcessCaller]:
    """An initialized MCP client session named ``name`` on ``handle``; closed (and announced gone) on exit."""
    session_id = f"in-process-{uuid.uuid4().hex[:16]}"
    async with (
        create_client_server_memory_streams() as (client_streams, server_streams),
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(partial(handle.serve_streams, *server_streams, transport="in-process", session_id=session_id))
        client = Client(
            _pair(client_streams),
            mode="legacy",
            cache=None,
            client_info=types.Implementation(name=name, version=__version__),
        )
        try:
            async with client:
                yield InProcessCaller(client, app, session_id, name)
        finally:
            with anyio.move_on_after(_CLOSE_TIMEOUT_S, shield=True):
                await server_streams[0].aclose()


def _step(record: McpCallRecord, budget: int) -> ColdStartStep:
    return ColdStartStep(
        method=record.method,
        tool=record.tool,
        request_bytes=record.request_bytes,
        response_bytes=record.response_bytes,
        latency_ms=record.latency_ms,
        budget_bytes=budget,
        within_budget=record.response_bytes <= budget,
    )


async def measure_cold_start(handle: McpServerHandle, app: McpApp) -> ColdStartReceipt:
    """Open a fresh session and record initialize, tools/list and overview as the server measured them."""
    async with connect_in_process(handle, app, COLD_START_CLIENT) as caller:
        tools = await caller.list_tools()
        overview = await caller.call("overview", {})
        protocol, server = caller.protocol_version, caller.server_label
        session_id = caller.session_id
    if overview.is_error:
        message = overview.error.message if overview.error else "overview failed"
        raise BiaError(ErrorCode.INTERNAL, f"The cold start overview call failed: {message}")
    records = _records(app, session_id)
    budgets = {"initialize": INITIALIZE_BUDGET, "tools/list": TOOLS_LIST_BUDGET}
    steps = []
    for record in records:
        if record.method in budgets:
            steps.append(_step(record, budgets[record.method]))
        elif record.method == "tools/call":
            steps.append(_step(record, OVERVIEW_BUDGET if record.tool == "overview" else RESULT_BUDGET))
    if [s.method for s in steps] != ["initialize", "tools/list", "tools/call"]:
        raise BiaError(
            ErrorCode.INTERNAL,
            "The traffic log does not hold the cold start session's three requests.",
            recovery="Repeat the measurement; the log keeps the most recent calls only.",
        )
    return ColdStartReceipt(
        measured_at=datetime.now(UTC),
        client=f"{COLD_START_CLIENT}/{__version__}",
        session_id=session_id,
        transport="in-process",
        protocol_version=protocol,
        server=server,
        steps=steps,
        tools=[t.name for t in tools],
        resource_templates=[t.uri_template for t in RESOURCE_TEMPLATES],
    )
