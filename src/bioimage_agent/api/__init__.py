"""HTTP interface: REST routes, the ``bia.events/1`` WebSocket, the mounted MCP endpoint and the web client.

:func:`create_api` binds one already-built :class:`~bioimage_agent.app.App` to a
FastAPI application. The caller owns the App's lifetime (``bia serve`` closes it
after the server stops); the FastAPI lifespan owns only the MCP session manager.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from typing import TYPE_CHECKING, Any, Protocol

import anyio
from fastapi import FastAPI
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from bioimage_agent import __version__
from bioimage_agent.settings import Settings

from . import assistant, events_ws, routes
from .errors import install_exception_handlers
from .security import SecurityMiddleware
from .static import StaticClient

if TYPE_CHECKING:
    from bioimage_agent.app import App

__all__ = ["API_TITLE", "McpHandle", "create_api", "openapi_document"]

API_TITLE = "Bioimage Agent Studio API"
MCP_PATH = "/mcp"

logger = logging.getLogger(__name__)


class McpHandle(Protocol):
    """What ``bioimage_agent.mcp_server.build_mcp_server(app)`` returns."""

    @property
    def asgi_app(self) -> ASGIApp:
        """Streamable-HTTP ASGI application served at ``/mcp``."""
        ...

    def lifespan(self) -> AbstractAsyncContextManager[Any]:
        """Runs the MCP session manager for the lifetime of the HTTP server."""
        ...


class _AsgiEndpoint:
    """Forward to an ASGI app. Starlette treats a plain function endpoint as a
    request/response handler, so the MCP app is wrapped in an instance to be
    always served as raw ASGI."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._app(scope, receive, send)


def create_api(app: App, settings: Settings, *, mount_mcp: bool = True) -> FastAPI:
    """Build the FastAPI application serving ``app``.

    ``mount_mcp=False`` skips importing ``bioimage_agent.mcp_server`` (tests and
    schema export); production always mounts the MCP endpoint at ``/mcp``.
    """
    return _build(app, settings, mount_mcp=mount_mcp)


def openapi_document() -> dict[str, Any]:
    """The OpenAPI document of the REST API (no App, no environment needed)."""
    return _build(None, Settings.model_construct(), mount_mcp=False).openapi()


def _build(app: App | None, settings: Settings, *, mount_mcp: bool) -> FastAPI:
    handle: McpHandle | None = None
    if mount_mcp:
        from bioimage_agent.mcp_server import build_mcp_server

        handle = build_mcp_server(app)

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if handle is not None:
                await stack.enter_async_context(handle.lifespan())
                if app is not None:
                    await _attach_assistant(stack, handle, app)
            turns = await stack.enter_async_context(anyio.create_task_group())
            api.state.assistant_turns = turns
            api.state.store = settings.store_fingerprint  # /health/ready: which run store this server serves
            api.state.ready = True
            logger.info("api ready", extra={"mcp": handle is not None, "version": __version__})
            try:
                yield
            finally:
                api.state.ready = False
                api.state.assistant_turns = None
                turns.cancel_scope.cancel()  # running assistant turns end as failed (server stopped)

    api = FastAPI(
        title=API_TITLE,
        version=__version__,
        description=(
            "REST API of Bioimage Agent Studio. Errors use the ErrorPayload body; "
            "job progress, run creation and MCP traffic stream over WS /api/events (bia.events/1)."
        ),
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    api.state.bia_app = app
    api.state.mcp_handle = handle
    api.state.assistant_turns = None
    api.state.cold_start = None
    api.state.ready = False
    install_exception_handlers(api)
    api.include_router(routes.router)
    api.include_router(assistant.router)
    api.include_router(events_ws.router)
    if handle is not None:
        api.router.routes.append(
            Route(MCP_PATH, endpoint=_AsgiEndpoint(handle.asgi_app), methods=["GET", "POST", "DELETE"])
        )

    static = StaticClient(settings)

    def web_client(path: str) -> Response:
        return static.response(path)

    # Registered last so API, health and MCP routes always win.
    api.add_api_route("/{path:path}", web_client, methods=["GET", "HEAD"], include_in_schema=False)
    api.add_middleware(SecurityMiddleware, settings=settings)
    return api


async def _attach_assistant(stack: AsyncExitStack, handle: Any, app: App) -> None:
    """Open the assistant's in-process MCP session (client ``studio-assistant``) when a provider is configured.

    A failure leaves the assistant disconnected (its status says so); the server still starts.
    """
    status = app.assistant_status()
    if not status.configured:
        return
    from bioimage_agent.mcp_server import connect_in_process

    try:
        caller = await stack.enter_async_context(connect_in_process(handle, app, status.client))
        await app.attach_assistant_tools(caller)
    except Exception:
        logger.exception("the assistant's MCP session could not be opened")
        return
    stack.callback(app.detach_assistant_tools)
