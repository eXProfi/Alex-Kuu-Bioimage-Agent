"""Public native ports. Feature implementations depend only on these contracts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

Payload = dict[str, object]


class Context(Protocol):
    def call(self, operation: str, payload: Payload) -> Payload:
        """Call a declared dependency on the owner thread during this handler only."""


Handler = Callable[[Payload, Context], Payload]


@dataclass(frozen=True)
class Binding:
    manifest: dict
    handlers: dict[str, Handler]
    start: Callable[[], None]
    stop: Callable[[], None]


class BusError(ValueError):
    """Stable error code; exception text is diagnostic, not a wire contract."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
