"""Helpers shared by the engines: input validation, package versions, PyTorch threads
and pinned-file downloads."""

from __future__ import annotations

import glob
import hashlib
import logging
import os
import ssl
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken

logger = logging.getLogger(__name__)

MAX_TORCH_THREADS = 8

_CHUNK_BYTES = 1 << 20
_CONNECT_TIMEOUT_S = 10.0
_READ_TIMEOUT_S = 60.0  # per read; cellpose.org can be slow (about 100 KB/s observed)
# A live download rewrites its partial file at least once per read timeout, so a partial
# file untouched for this long was left by a killed process (SIGKILL, container stop).
STALE_PARTIAL_S = 15 * 60.0


@dataclass(frozen=True)
class PinnedFile:
    """A downloadable file identified by its exact size and SHA-256."""

    name: str
    size: int
    sha256: str


class _DownloadFailed(Exception):
    """A download that finished but cannot be used (status, size or hash)."""


def validate_plane(image: np.ndarray) -> np.ndarray:
    """Return the normalised plane as contiguous float32; reject non-2-D or non-finite input."""
    if not isinstance(image, np.ndarray) or image.ndim != 2 or image.size == 0:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The engine input must be a non-empty 2-D plane.", field="image")
    plane = np.ascontiguousarray(image, dtype=np.float32)
    if not np.isfinite(plane).all():
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT, "The normalised plane contains NaN or infinite values.", field="image"
        )
    return plane


def package_version(name: str) -> str:
    """Installed distribution version, or ``"unknown"``; never imports the package."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "unknown"


def torch_threads() -> int:
    """PyTorch intra-op threads used for every model run in this process."""
    return max(1, min(os.cpu_count() or 1, MAX_TORCH_THREADS))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def file_matches(path: Path, pinned: PinnedFile) -> bool:
    """True when ``path`` has the pinned size and SHA-256 (size first, so a wrong size costs no hashing)."""
    return path.stat().st_size == pinned.size and sha256_file(path) == pinned.sha256


def remove_stale_partials(directory: Path, pinned: PinnedFile, *, max_age_s: float = STALE_PARTIAL_S) -> list[Path]:
    """Delete ``.<name>.*.part`` files of ``pinned`` in ``directory`` not modified for ``max_age_s``.

    ``download_pinned`` removes its own partial file on every error it sees, but not after
    the process is killed. A younger partial file may belong to a download still running
    in another process and is kept; one that cannot be deleted (open on Windows) is kept too.
    """
    removed: list[Path] = []
    now = time.time()
    for path in directory.glob(f".{glob.escape(pinned.name)}.*.part"):
        try:
            if now - path.stat().st_mtime < max_age_s:
                continue
            path.unlink()
        except OSError as exc:
            logger.debug("Could not remove partial download %s: %s", path, exc)
            continue
        logger.info("Removed partial download %s left by an interrupted process", path)
        removed.append(path)
    return removed


def download_pinned(
    url: str,
    destination: Path,
    pinned: PinnedFile,
    *,
    label: str,
    cancel: CancelToken,
    report: Callable[[int], None],
) -> None:
    """Stream ``url`` to a temporary file beside ``destination``, check it against ``pinned``
    and move it into place atomically.

    TLS certificates are verified against the operating system's trust store
    (``truststore``), the policy of the image sources. Any failure (network, HTTP
    status, size or hash) raises ``MODEL_UNAVAILABLE`` and leaves no partial file;
    ``report`` receives the number of bytes received so far. Partial files of the same
    pinned file left by a killed process are removed first (see :func:`remove_stale_partials`).
    """
    import httpx  # loaded only when a file is missing, to keep server start fast
    import truststore

    logger.info("Downloading %s %s (%d bytes) to %s", label, url, pinned.size, destination)
    partial: Path | None = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        remove_stale_partials(destination.parent, pinned)
        handle, name = tempfile.mkstemp(prefix=f".{pinned.name}.", suffix=".part", dir=destination.parent)
        partial = Path(name)
        digest = hashlib.sha256()
        received = 0
        timeout = httpx.Timeout(_READ_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S)
        tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with (
            os.fdopen(handle, "wb") as out,
            httpx.Client(timeout=timeout, follow_redirects=True, verify=tls) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code != 200:
                raise _DownloadFailed(f"HTTP status {response.status_code}")
            for chunk in response.iter_bytes(_CHUNK_BYTES):
                cancel.raise_if_cancelled()
                received += len(chunk)
                if received > pinned.size:
                    raise _DownloadFailed(f"the response is larger than the pinned {pinned.size} bytes")
                digest.update(chunk)
                out.write(chunk)
                report(received)
        if received != pinned.size:
            raise _DownloadFailed(f"received {received} of {pinned.size} bytes")
        if digest.hexdigest() != pinned.sha256:
            raise _DownloadFailed("the content does not match the pinned SHA-256")
        os.replace(partial, destination)
        partial = None
    except BiaError:
        raise
    except (httpx.HTTPError, OSError, _DownloadFailed) as exc:
        raise BiaError(
            ErrorCode.MODEL_UNAVAILABLE,
            f"Could not download {label} {pinned.name} from {url}: {type(exc).__name__}: {exc}",
        ) from exc
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
    logger.info("Downloaded %s %s (sha256 %s)", label, pinned.name, pinned.sha256)
