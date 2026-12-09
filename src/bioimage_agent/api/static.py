"""Serve the built web client (``web/dist``) with an ``index.html`` fallback for client routes.

Lookup order for the client directory: ``settings.web_dir``; ``web_dist``
packaged inside ``bioimage_agent``; the repository ``web/dist`` (editable
install, resolved from this file); ``/app/web/dist`` (container image). The
first directory holding ``index.html`` wins; it is re-checked per request so a
client built after start-up is picked up without a restart.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path, PurePosixPath

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, HTMLResponse, Response

from bioimage_agent.settings import Settings

from .pages import html_page

__all__ = ["StaticClient", "web_dir_candidates"]

_PACKAGE_DIR = Path(__file__).resolve().parents[1]
_REPO_WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
_CONTAINER_WEB_DIST = Path("/app/web/dist")

# Explicit types: the Windows registry can map .js to text/plain, which breaks module scripts.
_MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".wasm": "application/wasm",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
}
_RESERVED_PREFIXES = frozenset({"api", "mcp", "health"})


def web_dir_candidates(settings: Settings) -> list[Path]:
    """Directories searched for the built client, in priority order."""
    candidates = [] if settings.web_dir is None else [settings.web_dir]
    candidates += [_PACKAGE_DIR / "web_dist", _REPO_WEB_DIST, _CONTAINER_WEB_DIST]
    return candidates


def _media_type(path: Path) -> str:
    known = _MEDIA_TYPES.get(path.suffix.lower())
    if known is not None:
        return known
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class StaticClient:
    """Resolve and serve files of the built client; never serves outside the client directory."""

    def __init__(self, settings: Settings) -> None:
        self._candidates = web_dir_candidates(settings)

    def root(self) -> Path | None:
        for candidate in self._candidates:
            try:
                if (candidate / "index.html").is_file():
                    return candidate.resolve()
            except OSError:
                continue
        return None

    def response(self, path: str) -> Response:
        """Response for a non-API GET of ``path`` (URL path without the leading slash)."""
        segments = [s for s in PurePosixPath("/" + path).parts if s not in ("/", "")]
        if segments and segments[0] in _RESERVED_PREFIXES:
            # Unknown API path: a JSON 404, never the HTML shell.
            raise HTTPException(status_code=404)
        root = self.root()
        if root is None:
            return self._not_built()
        if any(s in ("..", ".") or "\\" in s or ":" in s for s in segments):
            raise HTTPException(status_code=404)
        if segments:
            candidate = root.joinpath(*segments).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return self._file(candidate, immutable=segments[0] == "assets")
            if "." in segments[-1]:
                # A missing asset must not be answered with the HTML shell.
                raise HTTPException(status_code=404)
        return self._file(root / "index.html", immutable=False)

    @staticmethod
    def _file(path: Path, *, immutable: bool) -> FileResponse:
        cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
        return FileResponse(path, media_type=_media_type(path), headers={"Cache-Control": cache})

    def _not_built(self) -> HTMLResponse:
        searched = "".join(f"<li><code>{p}</code></li>" for p in self._candidates)
        body = (
            "<p>The server is running, but the web client has not been built.</p>"
            "<p>Build it with <code>build.bat</code> (or <code>pnpm --dir web install</code> and "
            "<code>pnpm --dir web build</code>), or set <code>BIA_WEB_DIR</code> to a built "
            "<code>web/dist</code> directory. The REST API (<code>/api</code>) and the MCP endpoint "
            "(<code>/mcp</code>) are available.</p>"
            f"<p>Searched:</p><ul>{searched}</ul>"
        )
        return HTMLResponse(
            html_page("Web client not built", body), status_code=503, headers={"Cache-Control": "no-store"}
        )
