"""Process-wide JSON-lines logging on stderr.

Every record becomes one JSON object per line with ``ts`` (UTC, ISO 8601 with
milliseconds), ``level``, ``logger``, ``message`` and any ``extra=`` fields the
caller attached. Uvicorn's access records are reshaped into structured fields
(``client``, ``method``, ``path``, ``status``) so the server log has a single
format. Launch tokens never reach the log: ``token=`` query values are redacted.

stdout stays free for command output and for the stdio MCP transport. The
newest records are also kept in a bounded in-memory ring (:func:`recent_logs`)
that the Deploy & CI tab's Logs panel reads through ``GET /api/logs``.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any, TextIO

from .domain.types import LogPage, LogRecord

__all__ = ["LOG_BUFFER_RECORDS", "JsonFormatter", "configure_logging", "recent_logs", "redact"]

LOG_BUFFER_RECORDS = 2000
_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# Attributes every LogRecord carries; anything else on a record came from ``extra=``.
_STANDARD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
        "color_message",  # uvicorn adds a coloured duplicate of the message
    }
)

_TOKEN_QUERY = re.compile(r"(?i)([?&]token=)[^&#\s\"]*")
_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+")
_RESERVED = ("ts", "level", "logger", "message")


def redact(text: str) -> str:
    """Remove launch-token query values and bearer credentials from ``text``."""
    return _BEARER.sub(r"\1***", _TOKEN_QUERY.sub(r"\1***", text))


def log_entry(record: logging.LogRecord, formatter: logging.Formatter | None = None) -> dict[str, Any]:
    """The JSON object of one record: ``ts``, ``level``, ``logger``, ``message`` and the ``extra=`` fields."""
    entry: dict[str, Any] = {
        "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "level": record.levelname,
        "logger": record.name,
    }
    if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
        client, method, path, http_version, status = record.args
        safe_path = redact(str(path))
        entry["message"] = f"{method} {safe_path} {status}"
        entry.update(client=str(client), method=method, path=safe_path, http=http_version, status=status)
    else:
        entry["message"] = redact(record.getMessage())
    for key, value in record.__dict__.items():
        if key in _STANDARD_ATTRS or key.startswith("_"):
            continue
        entry[f"extra_{key}" if key in _RESERVED else key] = value
    formatter = formatter or logging.Formatter()
    if record.exc_info:
        entry["exc"] = formatter.formatException(record.exc_info)
    if record.stack_info:
        entry["stack"] = formatter.formatStack(record.stack_info)
    return entry


class JsonFormatter(logging.Formatter):
    """Format records as compact single-line JSON objects (ASCII-safe for any console)."""

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(log_entry(record, self), default=str, ensure_ascii=True, separators=(",", ":"))


def _is_routine_access(record: logging.LogRecord) -> bool:
    """A successful HTTP access record (the Studio's own polling would otherwise fill the ring)."""
    if record.name != "uvicorn.access" or not isinstance(record.args, tuple) or len(record.args) != 5:
        return False
    try:
        return int(record.args[4]) < 400
    except (TypeError, ValueError):
        return False


class _RingHandler(logging.Handler):
    """Keeps the newest records as structured entries for ``GET /api/logs``.

    Successful HTTP access records are left out (they stay in the stderr log):
    the Studio polls several endpoints every few seconds and would push every
    application record out of the ring within minutes.
    """

    def __init__(self, capacity: int) -> None:
        super().__init__()
        self.capacity = capacity
        self._records: deque[tuple[int, dict[str, Any]]] = deque(maxlen=capacity)
        self._seq = 0
        self._lock2 = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        if _is_routine_access(record):
            return
        try:
            entry = json.loads(json.dumps(log_entry(record), default=str, ensure_ascii=False))
        except Exception:
            self.handleError(record)
            return
        with self._lock2:
            self._seq += 1
            self._records.append((self._seq, entry))

    def page(self, limit: int, min_level: str) -> LogPage:
        threshold = _LEVELS.index(min_level) if min_level in _LEVELS else 0
        with self._lock2:
            records = list(self._records)
            seq = self._seq
        items: list[LogRecord] = []
        for number, entry in reversed(records):
            level = str(entry.get("level", "INFO"))
            if level not in _LEVELS or _LEVELS.index(level) < threshold:
                continue
            fields = {k: v for k, v in entry.items() if k not in _RESERVED}
            items.append(
                LogRecord(
                    seq=number,
                    ts=entry["ts"],
                    level=level,  # type: ignore[arg-type]
                    logger=str(entry.get("logger", "")),
                    message=str(entry.get("message", "")),
                    fields=fields,
                )
            )
            if len(items) == limit:
                break
        items.reverse()
        return LogPage(items=items, capacity=self.capacity, dropped=max(0, seq - len(records)))


_RING = _RingHandler(LOG_BUFFER_RECORDS)


def recent_logs(limit: int = 200, min_level: str = "INFO") -> LogPage:
    """The newest ``limit`` records at ``min_level`` or above, oldest first."""
    return _RING.page(limit, min_level)


class _StderrHandler(logging.Handler):
    """Write to the *current* ``sys.stderr`` (or a fixed stream) at emit time.

    Resolving stderr lazily keeps logging valid when a test runner or a stdio
    bridge swaps ``sys.stderr`` after configuration.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        super().__init__()
        self._stream = stream

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            stream = self._stream if self._stream is not None else sys.stderr
            stream.write(line + "\n")
            stream.flush()
        except Exception:
            self.handleError(record)


_HANDLER_MARK = "_bia_json_handler"


def configure_logging(level: str | int = "INFO", *, stream: TextIO | None = None) -> None:
    """Install the JSON handler on the root logger; idempotent.

    ``level`` is a level name (``DEBUG``…``ERROR``) or number. Uvicorn's
    ``uvicorn``, ``uvicorn.error`` and ``uvicorn.access`` loggers propagate to
    the root handler; start uvicorn with ``log_config=None`` so it keeps them.
    """
    numeric = logging.getLevelName(level.upper()) if isinstance(level, str) else level
    if not isinstance(numeric, int):
        raise ValueError(f"unknown log level {level!r}")
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARK, False):
            root.removeHandler(handler)
    handler = _StderrHandler(stream)
    setattr(handler, _HANDLER_MARK, True)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    if _RING not in root.handlers:
        root.addHandler(_RING)
    root.setLevel(numeric)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers = []
        uv_logger.propagate = True
        uv_logger.setLevel(logging.NOTSET)
    # HTTP client libraries log one INFO line per request (the stdio MCP bridge makes
    # one per JSON-RPC message); keep their warnings and errors only, unless debugging.
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING if numeric > logging.DEBUG else logging.NOTSET)
    logging.captureWarnings(True)
