"""Translate failures into the public ``ErrorPayload`` JSON body.

* :class:`BiaError` → status from ``HTTP_STATUS`` and its payload.
* Request validation → ``INVALID_ARGUMENT`` naming the first failing field path
  (``limit``, ``params.diameter_px``…) in ``field``; the message is worded as the
  MCP adapter words it (``Invalid diameter_px: must be between 3 and 300 px, got 0.``).
* Framework HTTP errors (unknown route, wrong method) keep their status and use
  ``INVALID_ARGUMENT`` with ``field="path"``.
* Anything else → ``INTERNAL`` 500 without internal details; the server logs
  the traceback.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from bioimage_agent.domain.errors import DEFAULT_RECOVERY, BiaError, ErrorCode, ErrorPayload, invalid_value_message

__all__ = [
    "error_response",
    "install_exception_handlers",
    "payload_headers",
    "validation_error",
]

# Request-location prefixes FastAPI puts in front of a field path.
_LOCATION_PREFIXES = frozenset({"query", "path", "header", "cookie", "body"})


def payload_headers(payload: ErrorPayload) -> dict[str, str]:
    """Response headers implied by an error: ``Retry-After`` for BUSY, a Bearer challenge for 401."""
    headers: dict[str, str] = {}
    if payload.retry_after_s is not None:
        headers["Retry-After"] = str(max(1, math.ceil(payload.retry_after_s)))
    if payload.code is ErrorCode.UNAUTHORIZED:
        headers["WWW-Authenticate"] = 'Bearer realm="bioimage-agent"'
    return headers


def error_response(payload: ErrorPayload, status_code: int | None = None) -> JSONResponse:
    """JSON response for ``payload``; status defaults to the code's ``HTTP_STATUS``."""
    error = BiaError.from_payload(payload)
    return JSONResponse(
        status_code=status_code if status_code is not None else error.http_status,
        content=payload.model_dump(mode="json"),
        headers=payload_headers(payload) or None,
    )


def _field_path(loc: Sequence[Any]) -> str | None:
    parts = list(loc)
    if parts and parts[0] in _LOCATION_PREFIXES:
        parts = parts[1:]
    # Drop pydantic's union/function tags ("function-after[...]", "int", ...) that are not field names.
    names = [str(p) for p in parts if not (isinstance(p, str) and ("[" in p or p in {"int", "str", "float"}))]
    return ".".join(names) if names else (str(loc[0]) if loc else None)


def validation_error(errors: Sequence[Any]) -> BiaError:
    """``INVALID_ARGUMENT`` for the first error of a pydantic/FastAPI error list."""
    if not errors:
        return BiaError(ErrorCode.INVALID_ARGUMENT, "The request is invalid.")
    first = errors[0]
    field = _field_path(first.get("loc", ()))
    message = invalid_value_message(str(first.get("type", "")), field, str(first.get("msg", "invalid value")))
    return BiaError(ErrorCode.INVALID_ARGUMENT, message, field=field)


async def _bia_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, BiaError)
    return error_response(exc.payload())


async def _request_validation_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return error_response(validation_error(exc.errors()).payload())


async def _pydantic_validation_handler(_request: Request, exc: Exception) -> JSONResponse:
    # A domain model built inside an endpoint (for example a ChannelRender) rejected a value.
    assert isinstance(exc, ValidationError)
    return error_response(validation_error(exc.errors()).payload())


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 404:
        message = f"No resource at {request.method} {request.url.path}."
    elif exc.status_code == 405:
        message = f"Method {request.method} is not allowed on {request.url.path}."
    else:
        message = str(exc.detail)
    payload = ErrorPayload(
        code=ErrorCode.INVALID_ARGUMENT,
        message=message,
        field="path",
        recovery="Check the method and path against schemas/openapi.json.",
    )
    response = error_response(payload, status_code=exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def _unhandled_handler(_request: Request, _exc: Exception) -> JSONResponse:
    # Starlette re-raises after sending this response, so the server logs the traceback once.
    payload = ErrorPayload(
        code=ErrorCode.INTERNAL,
        message="Internal server error.",
        recovery=DEFAULT_RECOVERY[ErrorCode.INTERNAL],
    )
    return error_response(payload)


def install_exception_handlers(api: FastAPI) -> None:
    api.add_exception_handler(BiaError, _bia_error_handler)
    api.add_exception_handler(RequestValidationError, _request_validation_handler)
    api.add_exception_handler(ValidationError, _pydantic_validation_handler)
    api.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    api.add_exception_handler(Exception, _unhandled_handler)
