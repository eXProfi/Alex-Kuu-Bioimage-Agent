"""Minimal self-contained HTML pages for browser-facing failures (no external assets)."""

from __future__ import annotations

from html import escape

__all__ = ["html_page"]


def html_page(title: str, body_html: str) -> str:
    """Return a small dark page in the Studio palette; ``body_html`` is trusted markup."""
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title)}</title>"
        "<style>body{font:15px/1.5 system-ui,sans-serif;background:#070b18;color:#e2e8f0;"
        "display:grid;place-items:center;min-height:100vh;margin:0}"
        "main{max-width:42rem;padding:2rem;border:1px solid #1d3a6b;background:#0c1328}"
        "h1{font-size:1.25rem;color:#22d3ee;margin-top:0}code{font-family:ui-monospace,monospace;color:#ffb020}"
        "</style></head><body><main>"
        f"<h1>{escape(title)}</h1>{body_html}</main></body></html>"
    )
