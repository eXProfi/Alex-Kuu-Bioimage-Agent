"""``WS /api/events?since=<seq>``: the ``bia.events/1`` stream as JSON text frames.

Each connection holds one ``EventBus`` subscription. Events arrive through
``loop.call_soon_threadsafe`` in ``seq`` order; buffered events newer than
``since`` are delivered first, atomically with registration, so nothing is
missed or repeated.

* ``since`` omitted: live events only. A client connects first, then loads state
  over REST, then applies events (no gap).
* ``since`` given: replays every buffered event with ``seq > since``. A ``since``
  ahead of the bus comes from an earlier server process; the whole buffer is sent.
  A jump in ``seq`` means events fell out of the ring: the client refetches state.

Close codes: 1013 when the client fell too far behind (the bus dropped the
subscription; the reason names the ``since`` to reconnect with), 1001 when the
server shuts down. Client messages are ignored; a disconnect ends the stream
promptly.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

__all__ = ["CLOSE_GOING_AWAY", "CLOSE_TRY_AGAIN_LATER", "router"]

CLOSE_GOING_AWAY = 1001
CLOSE_TRY_AGAIN_LATER = 1013

logger = logging.getLogger(__name__)
router = APIRouter()


def _peer_closed(exc: Exception) -> bool:
    if isinstance(exc, WebSocketDisconnect | OSError):
        return True
    # Starlette raises RuntimeError for a send after the close handshake.
    return isinstance(exc, RuntimeError) and "close" in str(exc).lower()


async def _forward(websocket: WebSocket, bus: Any, since: int | None) -> None:
    if since is not None and since > bus.last_seq:
        since = 0
    try:
        async with bus.subscribe(since=since) as subscription:
            async for event in subscription:
                await websocket.send_text(event.model_dump_json(by_alias=True))
        if subscription.dropped:
            reason = f"client too slow; reconnect with since={subscription.last_seq}"
            logger.warning("event stream dropped", extra={"last_seq": subscription.last_seq})
            await websocket.close(code=CLOSE_TRY_AGAIN_LATER, reason=reason)
        else:
            await websocket.close(code=CLOSE_GOING_AWAY, reason="server shutting down")
    except (WebSocketDisconnect, OSError, RuntimeError) as exc:
        if not _peer_closed(exc):
            raise


async def _until_disconnect(websocket: WebSocket, scope: anyio.CancelScope) -> None:
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
    finally:
        scope.cancel()


@router.websocket("/api/events")
async def events_socket(
    websocket: WebSocket,
    since: Annotated[int | None, Query(ge=0, description="Replay events with seq greater than this")] = None,
) -> None:
    bus = websocket.app.state.bia_app.events
    await websocket.accept()
    async with anyio.create_task_group() as group:
        group.start_soon(_until_disconnect, websocket, group.cancel_scope)
        await _forward(websocket, bus, since)
        group.cancel_scope.cancel()
