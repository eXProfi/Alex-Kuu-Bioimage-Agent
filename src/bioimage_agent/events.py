"""Process-wide domain event bus (``bia.events/1``).

Publishers call :meth:`EventBus.publish` from any thread (the compute worker,
request threads, the store watcher). Every event receives a strictly increasing
``seq`` and is kept in a ring buffer so a reconnecting client can resume with
:meth:`EventBus.replay` or ``subscribe(since=...)``.

Asyncio consumers (the FastAPI WebSocket) use :meth:`EventBus.subscribe` inside
their running loop::

    async with app.events.subscribe(since=last_seq) as sub:
        async for event in sub:
            await websocket.send_text(event.model_dump_json(by_alias=True))
    if sub.dropped:
        ...  # the client was too slow: close the socket; it reconnects with since=sub.last_seq

Events reach a subscriber through ``loop.call_soon_threadsafe`` in ``seq``
order. A subscriber whose bounded queue overflows is dropped (its iteration
ends and ``dropped`` is true) instead of blocking publishers.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import threading
from collections import deque
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

from pydantic import BaseModel
from pydantic_core import to_jsonable_python

from .domain.types import Event, EventType

logger = logging.getLogger(__name__)

RING_CAPACITY = 1000
SUBSCRIBER_QUEUE_LIMIT = 1000

Listener = Callable[[Event], None]


class SubscriptionClosed(Exception):
    """Raised by :meth:`Subscription.get` once the subscription is closed or dropped."""

    def __init__(self, dropped: bool) -> None:
        super().__init__("subscriber dropped after queue overflow" if dropped else "subscription closed")
        self.dropped = dropped


class Subscription:
    """One asyncio consumer of the bus. Create it with :meth:`EventBus.subscribe`.

    ``get``/iteration must run in the loop the subscription was created in;
    ``close`` may be called from any thread.
    """

    def __init__(self, bus: EventBus, loop: asyncio.AbstractEventLoop, max_queue: int) -> None:
        self._bus = bus
        self._loop = loop
        self._max_queue = max_queue
        self._items: deque[Event] = deque()
        self._wakeup = asyncio.Event()
        self._closed = False
        self.dropped = False
        self.last_seq = 0

    # -- loop-thread internals -------------------------------------------------

    def _offer(self, event: Event) -> None:
        if self._closed:
            return
        if len(self._items) >= self._max_queue:
            logger.warning("event subscriber dropped: %d undelivered events", len(self._items))
            self.dropped = True
            self._items.clear()
            self._finish()
            return
        self._items.append(event)
        self._wakeup.set()

    def _finish(self) -> None:
        if not self._closed:
            self._closed = True
            self._bus._unregister(self)
        self._wakeup.set()

    # -- public API ------------------------------------------------------------

    @property
    def closed(self) -> bool:
        return self._closed

    async def get(self) -> Event:
        """Return the next event; raise :class:`SubscriptionClosed` once closed or dropped."""
        while not self._items:
            if self._closed:
                raise SubscriptionClosed(self.dropped)
            self._wakeup.clear()
            await self._wakeup.wait()
        event = self._items.popleft()
        self.last_seq = event.seq
        return event

    def close(self) -> None:
        """Stop receiving events. Pending events are discarded."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._items.clear()
            self._finish()
            return
        self._bus._unregister(self)
        try:
            self._loop.call_soon_threadsafe(self._finish)
        except RuntimeError:  # the loop is already closed
            self._closed = True

    def __aiter__(self) -> Subscription:
        return self

    async def __anext__(self) -> Event:
        try:
            return await self.get()
        except SubscriptionClosed:
            raise StopAsyncIteration from None

    async def __aenter__(self) -> Subscription:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


class EventBus:
    """Thread-safe publisher with a replay ring buffer and asyncio subscribers."""

    def __init__(self, capacity: int = RING_CAPACITY, subscriber_queue_limit: int = SUBSCRIBER_QUEUE_LIMIT) -> None:
        if capacity < 1 or subscriber_queue_limit < 1:
            raise ValueError("capacity and subscriber_queue_limit must be positive")
        self._lock = threading.Lock()
        self._seq = 0
        self._ring: deque[Event] = deque(maxlen=capacity)
        self._subscribers: list[Subscription] = []
        self._listeners: list[Listener] = []
        self._queue_limit = subscriber_queue_limit
        self._closed = False

    @property
    def last_seq(self) -> int:
        """Sequence number of the newest published event (0 before the first)."""
        with self._lock:
            return self._seq

    @property
    def oldest_seq(self) -> int | None:
        """Sequence number of the oldest event still replayable, or None when empty."""
        with self._lock:
            return self._ring[0].seq if self._ring else None

    def publish(self, type: EventType, data: BaseModel | Mapping[str, Any]) -> Event:
        """Publish one event from any thread and return it."""
        if isinstance(data, BaseModel):
            payload = data.model_dump(mode="json", by_alias=True)
        else:
            payload = to_jsonable_python(dict(data))
        with self._lock:
            self._seq += 1
            event = Event(seq=self._seq, ts=datetime.now(UTC), type=type, data=payload)
            self._ring.append(event)
            # Scheduling under the lock keeps every loop's callback order equal to seq order.
            for sub in list(self._subscribers):
                try:
                    sub._loop.call_soon_threadsafe(sub._offer, event)
                except RuntimeError:  # loop closed without unsubscribing
                    self._subscribers.remove(sub)
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("event listener failed for %s #%d", event.type, event.seq)
        return event

    def replay(self, since: int = 0) -> list[Event]:
        """Return the buffered events with ``seq > since``, oldest first.

        Cost is proportional to the number of returned events (buffered
        ``seq`` values are consecutive), so frequent polling is cheap.
        """
        with self._lock:
            return self._newer_than(since)

    def subscribe(self, since: int | None = None, *, max_queue: int | None = None) -> Subscription:
        """Register an asyncio subscriber; call from inside the consuming event loop.

        With ``since`` the buffered events newer than ``since`` are delivered
        first, atomically with registration, so no event is missed or repeated.
        """
        loop = asyncio.get_running_loop()
        limit = max_queue or self._queue_limit
        sub = Subscription(self, loop, limit)
        with self._lock:
            if self._closed:
                sub._closed = True
                return sub
            if since is not None:
                for event in self._newer_than(since)[-limit:]:
                    sub._items.append(event)
                if sub._items:
                    sub._wakeup.set()
            self._subscribers.append(sub)
        return sub

    def add_listener(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener(event)`` synchronously in the publishing thread; returns an unsubscribe function.

        Listeners must be fast and must not block; events from different
        threads may reach a listener out of ``seq`` order.
        """
        with self._lock:
            self._listeners.append(listener)

        def remove() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return remove

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def close(self) -> None:
        """End every subscription; later publishes are still buffered for replay."""
        with self._lock:
            self._closed = True
            subscribers = list(self._subscribers)
            self._subscribers.clear()
            self._listeners.clear()
        for sub in subscribers:
            try:
                sub._loop.call_soon_threadsafe(sub._finish)
            except RuntimeError:
                sub._closed = True

    def _newer_than(self, since: int) -> list[Event]:
        # Caller holds the lock. Ring entries carry consecutive seq values.
        if not self._ring or since >= self._seq:
            return []
        start = max(0, since - self._ring[0].seq + 1)
        return list(itertools.islice(self._ring, start, None))

    def _unregister(self, sub: Subscription) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)
