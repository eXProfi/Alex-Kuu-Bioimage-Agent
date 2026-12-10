"""One fsspec HTTP client, owned by Zarr's shared synchronous I/O loop."""

from __future__ import annotations

import atexit
import json
import logging
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from urllib.parse import urlsplit

import aiohttp
import truststore
from fsspec.implementations.http import HTTPFileSystem
from zarr.core.sync import sync

from bioimage_agent.domain.errors import BiaError, ErrorCode


@dataclass
class _ByteBudget:
    remaining: int


_budget: ContextVar[_ByteBudget | None] = ContextVar("source_download_budget", default=None)


@contextmanager
def download_budget(limit: int) -> Iterator[None]:
    """The sync-to-async bridge propagates this budget to chunk fetches."""
    token = _budget.set(_ByteBudget(limit))
    try:
        yield
    finally:
        _budget.reset(token)


class _HTTPFileSystem(HTTPFileSystem):
    async def _cat_file(self, url: str, start: int | None = None, end: int | None = None, **kwargs: object) -> bytes:
        options = self.kwargs | kwargs
        if start is not None or end is not None:
            if start == end:
                return b""
            options["headers"] = {"Range": await self._process_limits(url, start, end)}
        session = await self.set_session()
        async with session.get(self.encode_url(url), **options) as response:
            self._raise_not_found_for_status(response, url)
            if 300 <= response.status < 400:
                raise BiaError(ErrorCode.SOURCE_FORBIDDEN, "Redirects are not allowed for remote sources.", field="ref")
            budget = _budget.get()
            if budget is None:
                budget = _ByteBudget(16 * 1024**2)
            too_large = BiaError(
                ErrorCode.INPUT_TOO_LARGE,
                "Remote response exceeds the download budget.",
                field="plane.level",
                recovery="Use a coarser pyramid level or a smaller region.",
            )
            if response.content_length is not None and response.content_length > budget.remaining:
                raise too_large
            data = bytearray()
            while not response.content.at_eof():
                if budget.remaining == 0:
                    raise too_large
                block = await response.content.read(min(65536, budget.remaining))
                budget.remaining -= len(block)
                data.extend(block)
            return bytes(data)


# Certificates are verified by the operating system's trust store (truststore), the
# same policy httpx2 uses for the MCP bridge and the probes. OpenSSL's own path
# building over the Windows store can pick an expired cross-signed root that the OS
# verifier skips, which made valid servers (idr.openmicroscopy.org) fail verification.
TLS_CONTEXT = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


async def _client(**kwargs: object) -> aiohttp.ClientSession:
    """aiohttp session factory for fsspec; the connector carries :data:`TLS_CONTEXT`."""
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=TLS_CONTEXT), **kwargs)  # type: ignore[arg-type]


HTTP = _HTTPFileSystem(
    get_client=_client,
    asynchronous=True,
    skip_instance_cache=True,
    allow_redirects=False,
    client_kwargs={
        "timeout": aiohttp.ClientTimeout(connect=10, total=60),
        "trust_env": False,
        "auto_decompress": False,
        "headers": {"Accept-Encoding": "identity"},
    },
)


def close_session() -> None:
    """Close the shared aiohttp session on zarr's I/O loop; idempotent.

    Registered with ``atexit`` after zarr's own loop cleanup, so it runs first
    (handlers run last-in, first-out) while that loop still accepts work.
    """
    session = HTTP._session
    HTTP._session = None
    if session is None or session.closed:
        return
    try:
        sync(session.close())
    except Exception:
        logging.getLogger(__name__).debug("closing the shared HTTP session failed", exc_info=True)


atexit.register(close_session)


def remote_error(host: str, exc: Exception) -> BiaError:
    if isinstance(exc, BiaError):
        return exc
    if isinstance(exc, aiohttp.ClientResponseError):
        if exc.status == 404:
            return BiaError(ErrorCode.SOURCE_INVALID, f"Image data was not found on {host}.", field="ref")
        return BiaError(ErrorCode.SOURCE_UNREACHABLE, f"Request to {host} failed (HTTP {exc.status}).", field="ref")
    if isinstance(exc, FileNotFoundError):
        return BiaError(ErrorCode.SOURCE_INVALID, f"Image data was not found on {host}.", field="ref")
    if isinstance(exc, (aiohttp.ClientError, OSError, TimeoutError)):
        return BiaError(ErrorCode.SOURCE_UNREACHABLE, f"Could not reach {host}.", field="ref")
    return BiaError(ErrorCode.SOURCE_INVALID, f"Invalid image data on {host}.", field="ref")


def get_json(url: str, *, missing_ok: bool = False) -> dict[str, object] | list[object] | None:
    try:
        value = json.loads(sync(HTTP._cat_file(url)))
        if not isinstance(value, (dict, list)):
            raise ValueError("Expected a JSON object or array.")
        return value
    except Exception as exc:
        if missing_ok and isinstance(exc, FileNotFoundError):
            return None
        raise remote_error(urlsplit(url).hostname or "remote host", exc) from None
