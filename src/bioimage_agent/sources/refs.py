"""Reference parsing and source-location policy."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import SourceKind
from bioimage_agent.settings import Settings

# find_images queries that browse IDR containers instead of naming one image (sources.idr.browse_idr).
BROWSE_PREFIXES: tuple[str, ...] = ("idr-study:", "idr-project:", "idr-dataset:")


@dataclass(frozen=True, slots=True)
class ParsedRef:
    kind: SourceKind
    value: str

    @property
    def canonical(self) -> str:
        """For a file, confinement supplies the canonical root-relative value."""
        return f"{self.kind}:{self.value}"


def _invalid_ref() -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT, "Expected idr:<positive integer>, zarr:<HTTPS URL> or file:<path>.", field="ref"
    )


def parse_ref(ref: str) -> ParsedRef:
    kind, separator, value = ref.partition(":")
    if not separator or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise _invalid_ref()
    if kind == "idr":
        if not re.fullmatch(r"[0-9]+", value) or not (value := value.lstrip("0")):
            raise _invalid_ref()
        return ParsedRef("idr", value)
    if kind == "file":
        return ParsedRef("file", value.replace("\\", "/"))
    if kind != "zarr" or any(char.isspace() for char in value) or "\\" in value:
        raise _invalid_ref()
    try:
        url = urlsplit(value)
    except ValueError:
        raise _invalid_ref() from None
    if not url.scheme:
        raise _invalid_ref()
    if url.scheme != "https" or url.username is not None or url.password is not None:
        raise BiaError(ErrorCode.SOURCE_FORBIDDEN, "Zarr sources require HTTPS without user information.", field="ref")
    try:
        host, port = url.hostname, url.port
    except ValueError:
        raise _invalid_ref() from None
    path = url.path.rstrip("/")
    if not host or not path or "?" in value or "#" in value or "%" in host:
        raise _invalid_ref()
    netloc = f"[{host}]" if ":" in host else host
    if not re.fullmatch(re.escape(netloc) + r"(?::[0-9]+)?", url.netloc, re.IGNORECASE):
        raise _invalid_ref()
    if port not in (None, 443):
        netloc = f"{netloc}:{port}"
    return ParsedRef("zarr", urlunsplit(("https", netloc, path, "", "")))


def allowed_host(url: str, settings: Settings) -> str:
    host = urlsplit(parse_ref(f"zarr:{url}").value).hostname
    if host is None or host not in {allowed.lower() for allowed in settings.allowed_hosts}:
        raise BiaError(ErrorCode.SOURCE_FORBIDDEN, "The remote source host is not allowed.", field="ref")
    return host


def confine(path: str | Path, root: Path, *, field: str = "ref") -> Path:
    """Check both the lexical location and the resolved symlink target."""
    forbidden = BiaError(ErrorCode.SOURCE_FORBIDDEN, "Path is outside the data root.", field=field)
    candidate = Path(path)
    if candidate.drive and not candidate.is_absolute():
        raise forbidden
    candidate = root / candidate
    if not candidate.is_relative_to(root):
        raise forbidden
    depth = 0
    for part in candidate.relative_to(root).parts:
        depth += -1 if part == ".." else 1
        if depth < 0:
            raise forbidden
    try:
        if not candidate.resolve().is_relative_to(root):
            raise forbidden
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise BiaError(ErrorCode.SOURCE_INVALID, "Source path cannot be opened.", field=field) from None
    if not resolved.is_relative_to(root):
        raise forbidden
    return resolved
