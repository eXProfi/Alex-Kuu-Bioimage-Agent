"""Pure ASGI security middleware for HTTP, WebSocket and the mounted ``/mcp`` endpoint.

Rules (connection packet §4, specification "Authorization"):

1. **Host allow-list for loopback binds** (DNS-rebinding protection): the
   ``Host`` header must be ``127.0.0.1``, ``localhost``, ``[::1]`` or the
   configured bind address, each with the configured port.
2. **Origin**: a WebSocket handshake and any state-changing HTTP request that
   carries an ``Origin`` header must come from the served origin
   (``<scheme>://<Host>``). Clients without ``Origin`` are non-browser clients
   and carry no ambient credentials, so they are judged by rule 4 alone.
3. **Launch URL**: ``GET /?token=<token>`` with the right token sets the
   ``bia_session`` cookie (HttpOnly, SameSite=Strict, Path=/) and redirects to
   ``/`` so the token leaves the address bar.
4. **Token**: when ``settings.token`` is set, every ``/api``, ``/mcp`` and
   ``/api/events`` request needs ``Authorization: Bearer <token>`` or the
   cookie. Comparison is constant-time.

The middleware emits no CORS headers: the web client is same-origin. It adds
``X-Content-Type-Options``, ``X-Frame-Options`` and ``Referrer-Policy`` to
every HTTP response.
"""

from __future__ import annotations

import hmac
import logging
from urllib.parse import parse_qs

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.settings import Settings

from .errors import error_response
from .pages import html_page

__all__ = ["SESSION_COOKIE", "SecurityMiddleware", "allowed_hosts", "is_protected_path"]

SESSION_COOKIE = "bia_session"
_LOOPBACK_NAMES = ("127.0.0.1", "localhost", "[::1]")
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
)

logger = logging.getLogger(__name__)


def allowed_hosts(settings: Settings) -> frozenset[str] | None:
    """Accepted ``Host`` header values, or ``None`` when any host is accepted (non-loopback bind)."""
    if not settings.is_loopback_bind:
        return None
    bind = settings.host.lower()
    if ":" in bind and not bind.startswith("["):
        bind = f"[{bind}]"  # IPv6 literal as it appears in a Host header
    names = {*_LOOPBACK_NAMES, bind}
    hosts = {f"{name}:{settings.port}" for name in names}
    if settings.port == 80:
        hosts |= names
    return frozenset(hosts)


def is_protected_path(path: str) -> bool:
    """True for the REST API, the event stream and the MCP endpoint."""
    first = path.lstrip("/").split("/", 1)[0]
    return first in {"api", "mcp"}


def _bearer(headers: Headers) -> str | None:
    value = headers.get("authorization")
    if not value:
        return None
    scheme, _, credentials = value.partition(" ")
    if scheme.lower() != "bearer" or not credentials.strip():
        return None
    return credentials.strip()


def _same(candidate: str | None, expected: str) -> bool:
    if candidate is None:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def _served_origin(scope: Scope, host: str) -> str:
    scheme = {"ws": "http", "wss": "https"}.get(scope.get("scheme", "http"), scope.get("scheme", "http"))
    return f"{scheme}://{host}".lower()


class SecurityMiddleware:
    """Enforce host, origin and token rules before any route runs."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self._hosts = allowed_hosts(settings)
        self._token = settings.token.get_secret_value() if settings.token is not None else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host = headers.get("host", "").strip().lower()
        path: str = scope.get("path", "/")

        rejection = self._check_host(host) or self._check_origin(scope, headers, host)
        if rejection is None and scope["type"] == "http" and path == "/" and scope.get("method") in ("GET", "HEAD"):
            launch = self._launch(scope)
            if launch is not None:
                await self._send_http(launch, scope, receive, send)
                return
        if rejection is None and self._token is not None and is_protected_path(path):
            rejection = self._check_token(headers)

        if rejection is not None:
            logger.warning(
                "request rejected",
                extra={"path": path, "reason": rejection.field, "transport": scope["type"]},
            )
            if scope["type"] == "websocket":
                # Closing before accept makes the server answer the handshake with HTTP 403.
                await send({"type": "websocket.close", "code": 1008, "reason": rejection.message[:120]})
                return
            await self._send_http(error_response(rejection.payload()), scope, receive, send)
            return

        if scope["type"] == "http":
            await self.app(scope, receive, self._with_security_headers(send))
        else:
            await self.app(scope, receive, send)

    # ------------------------------------------------------------------ checks

    def _check_host(self, host: str) -> BiaError | None:
        if self._hosts is None or host in self._hosts:
            return None
        return BiaError(
            ErrorCode.UNAUTHORIZED,
            "The Host header is not allowed for a loopback-bound server (DNS-rebinding protection).",
            field="host",
            recovery="Open the Studio at http://127.0.0.1:<port>/ or http://localhost:<port>/.",
        )

    def _check_origin(self, scope: Scope, headers: Headers, host: str) -> BiaError | None:
        origin = headers.get("origin")
        if origin is None:
            return None
        state_changing = scope["type"] == "websocket" or scope.get("method", "GET") not in _SAFE_METHODS
        if not state_changing or origin.strip().lower() == _served_origin(scope, host):
            return None
        return BiaError(
            ErrorCode.UNAUTHORIZED,
            "Cross-origin requests are not accepted; the Studio must be served from this origin.",
            field="origin",
            recovery="Use the web client served by this server.",
        )

    def _check_token(self, headers: Headers) -> BiaError | None:
        assert self._token is not None
        cookie = cookie_parser(headers.get("cookie", "")).get(SESSION_COOKIE)
        if _same(_bearer(headers), self._token) or _same(cookie, self._token):
            return None
        return BiaError(
            ErrorCode.UNAUTHORIZED,
            "A bearer token or a Studio session is required.",
            field="authorization",
        )

    # ------------------------------------------------------------------ launch URL

    def _launch(self, scope: Scope) -> Response | None:
        query = parse_qs(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
        if "token" not in query:
            return None
        if self._token is not None and not _same(query["token"][-1], self._token):
            return HTMLResponse(
                html_page(
                    "Launch link not valid",
                    "<p>This launch link does not match the running server. Use the URL printed by "
                    "<code>bia serve</code> (or <code>run.bat</code>) for this server instance.</p>",
                ),
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
        response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
        if self._token is not None:
            response.set_cookie(
                SESSION_COOKIE,
                self._token,
                httponly=True,
                samesite="strict",
                path="/",
                secure=scope.get("scheme") == "https",
            )
        return response

    # ------------------------------------------------------------------ plumbing

    async def _send_http(self, response: Response, scope: Scope, receive: Receive, send: Send) -> None:
        await response(scope, receive, self._with_security_headers(send))

    @staticmethod
    def _with_security_headers(send: Send) -> Send:
        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                for name, value in _SECURITY_HEADERS:
                    key = name.decode("latin-1")
                    if key not in response_headers:
                        response_headers.append(key, value.decode("latin-1"))
            await send(message)

        return wrapped
