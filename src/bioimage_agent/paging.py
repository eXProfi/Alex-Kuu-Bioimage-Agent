"""Opaque page cursors.

A cursor is URL-safe base64 (without padding) of the compact JSON
``{"o": offset, "q": tag}``. The tag is derived from the offset and a digest
that binds the query arguments and a snapshot token chosen by the caller (the
run ID for measurements, the newest run ID for run lists, the listing size for
image folders and IDR containers, the item count for batches). A cursor
presented with different arguments, after the snapshot changed, or with an
edited offset or tag raises ``CURSOR_EXPIRED``; the caller repeats the call
without a cursor. Text that is not a cursor at all is ``INVALID_ARGUMENT``.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from typing import Any

from .domain.errors import BiaError, ErrorCode

CURSOR_MAX_LENGTH = 256
_DIGEST_HEX = 16


def query_digest(*parts: object) -> str:
    """Digest of the canonical JSON of ``parts`` (query arguments plus snapshot token)."""
    text = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:_DIGEST_HEX]


def _tag(offset: int, digest: str) -> str:
    """The cursor tag: binds the offset to the query digest, so an edited offset no longer matches."""
    return hashlib.sha256(f"{offset}:{digest}".encode("ascii")).hexdigest()[:_DIGEST_HEX]


def encode_cursor(offset: int, digest: str) -> str:
    if offset < 0:
        raise ValueError("offset must be non-negative")
    raw = json.dumps({"o": offset, "q": _tag(offset, digest)}, separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _malformed() -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        "The cursor is not a cursor issued by this server.",
        field="cursor",
        recovery="Pass next_cursor unchanged, or repeat the call without cursor.",
    )


def read_cursor(cursor: str | None) -> tuple[int, str | None]:
    """Return ``(offset, tag)`` of a well-formed cursor, ``(0, None)`` for no cursor.

    Use when the digest can only be computed after reading the page (see
    :func:`check_digest`); otherwise prefer :func:`decode_cursor`.
    """
    if cursor is None or cursor == "":
        return 0, None
    if not isinstance(cursor, str) or len(cursor) > CURSOR_MAX_LENGTH:
        raise _malformed()
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data: Any = json.loads(raw.decode("ascii"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise _malformed() from None
    if not isinstance(data, dict) or set(data) != {"o", "q"}:
        raise _malformed()
    offset, token = data["o"], data["q"]
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0 or not isinstance(token, str):
        raise _malformed()
    return offset, token


def check_digest(offset: int, token: str | None, digest: str) -> None:
    """Raise ``CURSOR_EXPIRED`` when a cursor's tag does not belong to ``offset`` and the current digest."""
    if token is not None and token != _tag(offset, digest):
        raise BiaError(
            ErrorCode.CURSOR_EXPIRED,
            "The cursor belongs to different query arguments or an older snapshot.",
            field="cursor",
        )


def decode_cursor(cursor: str | None, digest: str) -> int:
    """Return the offset encoded in ``cursor`` (0 for no cursor) after checking its digest."""
    offset, token = read_cursor(cursor)
    check_digest(offset, token, digest)
    return offset


def next_cursor(offset: int, page_length: int, total: int, digest: str) -> str | None:
    """Cursor of the page after ``[offset, offset + page_length)``, or None at the end."""
    end = offset + page_length
    return encode_cursor(end, digest) if page_length > 0 and end < total else None
