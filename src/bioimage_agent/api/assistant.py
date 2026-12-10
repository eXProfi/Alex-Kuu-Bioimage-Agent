"""REST routes of the Studio assistant and the MCP Console panels (task_0009).

* ``/api/assistant/...`` — status, conversations, questions (answered on the
  server's event loop; the client polls the conversation) and transcript export.
* ``/api/mcp/calls/{call_id}`` — one call with its request and response JSON.
* ``/api/mcp/limits`` — Security & limits, including the MCP byte budgets.
* ``/api/mcp/cold-start`` — the Cold start receipt, measured from a fresh MCP session.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Request
from fastapi import Path as PathParam
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from bioimage_agent.domain.errors import BiaError, ErrorCode, ErrorPayload
from bioimage_agent.domain.types import (
    AssistantMessageRequest,
    AssistantStatus,
    ColdStartReceipt,
    Conversation,
    McpBudgets,
    McpCallDetail,
    McpLimits,
    Transcript,
)

from .routes import BiaApp

__all__ = ["router"]

logger = logging.getLogger(__name__)

_ERRORS: dict[int | str, dict[str, Any]] = {
    "default": {"model": ErrorPayload, "description": "Structured error (ErrorPayload)"},
}
router = APIRouter(responses=_ERRORS)

ConversationId = Annotated[str, PathParam(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


# ------------------------------------------------------------------ assistant


@router.get("/api/assistant", response_model=AssistantStatus, tags=["assistant"])
def assistant_status(bia: BiaApp) -> AssistantStatus:
    return bia.assistant_status()


@router.post("/api/assistant/conversations", status_code=201, response_model=Conversation, tags=["assistant"])
def create_conversation(bia: BiaApp) -> Conversation:
    return bia.create_conversation()


@router.get("/api/assistant/conversations/{conversation_id}", response_model=Conversation, tags=["assistant"])
def get_conversation(bia: BiaApp, conversation_id: ConversationId) -> Conversation:
    return bia.conversation(conversation_id)


@router.post(
    "/api/assistant/conversations/{conversation_id}/messages",
    status_code=202,
    response_model=Conversation,
    tags=["assistant"],
)
async def ask(
    request: Request, bia: BiaApp, conversation_id: ConversationId, body: AssistantMessageRequest
) -> Conversation:
    """Register the question and answer it in the background; poll the conversation until it is idle."""
    turns = getattr(request.app.state, "assistant_turns", None)
    if turns is None:
        raise BiaError(
            ErrorCode.MODEL_UNAVAILABLE,
            "The assistant runs only inside the Studio server.",
            recovery="Start the server with bia serve (or run.bat).",
        )
    conversation, turn_id = await run_in_threadpool(bia.ask, conversation_id, body)
    turns.start_soon(bia.run_assistant_turn, conversation_id, turn_id)
    return conversation


@router.get(
    "/api/assistant/conversations/{conversation_id}/transcript.json",
    response_model=Transcript,
    tags=["assistant"],
)
def transcript_json(bia: BiaApp, conversation_id: ConversationId) -> Response:
    transcript = bia.transcript(conversation_id)
    return Response(
        content=transcript.model_dump_json(by_alias=True, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{conversation_id}_transcript.json"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/api/assistant/conversations/{conversation_id}/transcript.md",
    response_class=Response,
    responses={200: {"content": {"text/markdown": {}}, "description": "Markdown transcript"}},
    tags=["assistant"],
)
def transcript_markdown(bia: BiaApp, conversation_id: ConversationId) -> Response:
    return Response(
        content=bia.transcript_markdown(conversation_id).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{conversation_id}_transcript.md"',
            "Cache-Control": "no-store",
        },
    )


# ------------------------------------------------------------------ MCP Console


@router.get("/api/mcp/calls/{call_id}", response_model=McpCallDetail, tags=["mcp"])
def mcp_call_detail(bia: BiaApp, call_id: Annotated[str, PathParam(min_length=1, max_length=64)]) -> McpCallDetail:
    return bia.mcp_call_detail(call_id)


@router.get("/api/mcp/limits", response_model=McpLimits, tags=["mcp"])
def mcp_limits(bia: BiaApp) -> McpLimits:
    from bioimage_agent.mcp_server import wire  # budgets are owned by the MCP surface

    settings = bia.settings
    status = bia.status()
    return McpLimits(
        allowed_hosts=list(settings.allowed_hosts),
        data_root=status.data_root,
        runs_dir=status.runs_dir,
        max_download_bytes=settings.max_download_bytes,
        max_plane_side=settings.max_plane_side,
        queue=status.queue,
        bind=f"{settings.host}:{settings.port}",
        token_required=settings.token is not None or settings.requires_token,
        offline=settings.offline,
        budgets=McpBudgets(
            initialize=wire.INITIALIZE_BUDGET,
            tools_list=wire.TOOLS_LIST_BUDGET,
            overview=wire.OVERVIEW_BUDGET,
            inspect_image=wire.INSPECT_BUDGET,
            result=wire.RESULT_BUDGET,
            overlay_png=wire.OVERLAY_PNG_BUDGET,
        ),
    )


@router.get("/api/mcp/cold-start", response_model=ColdStartReceipt | None, tags=["mcp"])
def last_cold_start(request: Request) -> ColdStartReceipt | None:
    """The most recent receipt of this server process, ``null`` before the first measurement."""
    receipt: ColdStartReceipt | None = getattr(request.app.state, "cold_start", None)
    return receipt


@router.post("/api/mcp/cold-start", response_model=ColdStartReceipt, tags=["mcp"])
async def measure_cold_start(request: Request, bia: BiaApp) -> ColdStartReceipt:
    """Open a fresh in-process MCP session and record initialize, tools/list and overview sizes."""
    handle = getattr(request.app.state, "mcp_handle", None)
    if handle is None:
        raise BiaError(ErrorCode.INTERNAL, "The MCP endpoint is not mounted in this server.")
    from bioimage_agent.mcp_server import measure_cold_start as measure

    receipt = await measure(handle, bia)
    request.app.state.cold_start = receipt
    return receipt
