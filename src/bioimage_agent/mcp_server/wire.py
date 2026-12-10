"""Compact JSON serialization and byte budgets of the product MCP surface.

Every size the product reports (traffic log, smoke transcript, Studio byte
budget chart) is the UTF-8 length of one serializer:
``json.dumps(value, separators=(",", ":"), ensure_ascii=False)`` applied to the
complete JSON-RPC message. The server, its tests and ``scripts/mcp_smoke.py``
all import these helpers so the numbers are comparable.
"""

from __future__ import annotations

import json
import math
from typing import Any, Final

from pydantic import BaseModel

__all__ = [
    "COMPARE_BUDGET",
    "ENVELOPE_RESERVE",
    "INITIALIZE_BUDGET",
    "INSPECT_BUDGET",
    "OVERLAY_PNG_BUDGET",
    "OVERVIEW_BUDGET",
    "RESULT_BUDGET",
    "TOOLS_LIST_BUDGET",
    "dumps",
    "error_message",
    "jsonable",
    "model_dict",
    "model_text",
    "request_message",
    "result_message",
    "size",
]

# Budgets in bytes of compact UTF-8 JSON per complete server response
# (specification "Delivery and MCP coverage", byte budgets).
INITIALIZE_BUDGET: Final = 2048
TOOLS_LIST_BUDGET: Final = 8192
OVERVIEW_BUDGET: Final = 4096
INSPECT_BUDGET: Final = 8192
COMPARE_BUDGET: Final = 8192
RESULT_BUDGET: Final = 16384
OVERLAY_PNG_BUDGET: Final = 512 * 1024

# Room kept free when a handler sizes its own result: the JSON-RPC envelope
# (~45 bytes) plus what the SDK adds on the 2026-07-28 wire (``resultType`` and
# the ``serverInfo`` ``_meta`` stamp, ~140 bytes). Handshake-era responses are
# smaller than the handler's estimate, never larger.
ENVELOPE_RESERVE: Final = 256


def jsonable(value: Any) -> Any:
    """Return ``value`` with non-finite floats replaced by ``None``.

    ``model_dump(mode="json")`` keeps NaN/inf as floats, which ``json.dumps``
    would emit as the invalid tokens ``NaN``/``Infinity``. Measurement tables
    legitimately contain NaN (µm columns without a pixel size), so every value
    passes through here before serialization.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(item) for item in value]
    return value


def dumps(value: Any) -> str:
    """The single compact serializer (no spaces, UTF-8 characters kept as is)."""
    return json.dumps(jsonable(value), separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def size(value: Any) -> int:
    """UTF-8 byte length of ``dumps(value)``."""
    return len(dumps(value).encode("utf-8"))


def model_dict(model: BaseModel) -> dict[str, Any]:
    """Public JSON form of a domain model: aliases, no ``None`` fields, finite numbers only."""
    data: dict[str, Any] = jsonable(model.model_dump(mode="json", by_alias=True, exclude_none=True))
    return data


def model_text(model: BaseModel) -> str:
    return dumps(model_dict(model))


def request_message(request_id: str | int | None, method: str, params: Any) -> dict[str, Any]:
    """The JSON-RPC request (or notification, when ``request_id`` is None) as it travels on the wire."""
    message: dict[str, Any] = {"jsonrpc": "2.0"}
    if request_id is not None:
        message["id"] = request_id
    message["method"] = method
    if params is not None:
        message["params"] = params
    return message


def result_message(request_id: str | int | None, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def error_message(request_id: str | int | None, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}
