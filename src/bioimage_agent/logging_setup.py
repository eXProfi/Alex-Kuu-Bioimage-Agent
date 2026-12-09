"""Process-wide JSON-lines logging on stderr.

Every record becomes one JSON object per line with ``ts`` (UTC, ISO 8601 with
milliseconds), ``level``, ``logger``, ``message`` and any ``extra=`` fields the
caller attached. Uvicorn's access records are reshaped into structured fields
(``client``, ``method``, ``path``, ``status``) so the server log has a single
format. Launch tokens never reach the log: ``token=`` query values are redacted.

stdout stays free for command output and for the stdio MCP transport.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

__all__ = ["JsonFormatter", "configure_logging", "redact"]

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


class JsonFormatter(logging.Formatter):
    """Format records as compact single-line JSON objects (ASCII-safe for any console)."""

    def format(self, record: logging.LogRecord) -> str:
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
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        if record.stack_info:
            entry["stack"] = self.formatStack(record.stack_info)
        return json.dumps(entry, default=str, ensure_ascii=True, separators=(",", ":"))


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
