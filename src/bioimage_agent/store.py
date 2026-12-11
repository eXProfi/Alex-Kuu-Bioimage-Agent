"""Filesystem run store under ``BIA_RUNS_DIR`` (run manifest ``bia.run/1``).

Layout::

    <runs_dir>/<run_id>/manifest.json, labels.ome.tif, measurements.csv, overlay.png, run.log.jsonl
    <runs_dir>/<run_id>/labels.ome.zarr/   NGFF image + labels/ group (local OME-Zarr inputs only)
    <runs_dir>/.partial/<run_id>/          run being written (one directory rename commits it)
    <runs_dir>/.partial/<run_id>.owner     store instance that writes it
    <runs_dir>/.jobs/<job_id>.json         job records (written by the JobManager)
    <runs_dir>/.owners/<instance>.lock     OS-locked while that store instance is alive
    <runs_dir>/.filters/<run_id>.json      saved measurement filters of a run (mutable user state, never in the run)
    <runs_dir>/.prune.lock                 held by a prune and by a job submission naming a parent_run

Several processes may share one store (the server and standalone CLI
invocations). Each :class:`FsRunStore` holds an exclusive OS lock on its own
``.owners`` file for its lifetime, so the startup sweep removes only partial
runs whose writer is gone, and job recovery cancels only records whose owner is
gone. A committed run is never modified; listing validates every manifest and
skips directories that are not valid runs.

A directory artifact (``labels.ome.zarr``) is listed like a file: ``bytes`` is
the sum of its file sizes and ``sha256`` the tree digest of
:func:`directory_digest`. The REST API serves it as a ZIP archive.
"""

from __future__ import annotations

import errno
import hashlib
import io
import logging
import os
import re
import secrets
import shutil
import sys
import threading
import time
import zipfile
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import ValidationError

from . import labels_io, measure
from .domain.errors import BiaError, ErrorCode
from .domain.types import (
    ArtifactInfo,
    EvalReport,
    PruneCandidate,
    RunManifest,
    RunSummary,
    SavedFilter,
    SavedFilters,
    StoreUsage,
)

logger = logging.getLogger(__name__)

MIB = 1024 * 1024

RUN_ID_RE = re.compile(r"^run_\d{8}T\d{6}Z_[0-9a-f]{8}$")
_OWNER_ID_RE = re.compile(r"^[0-9a-f]{12}$")
_ARTIFACT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

MANIFEST_NAME = "manifest.json"
LABELS_NAME = "labels.ome.tif"
MEASUREMENTS_NAME = "measurements.csv"
OVERLAY_NAME = "overlay.png"
LOG_NAME = "run.log.jsonl"
OME_ZARR_NAME = "labels.ome.zarr"
OME_ZARR_MEDIA_TYPE = "application/x-ome-zarr"

# Artifact files in manifest order with their media types.
ARTIFACT_MEDIA_TYPES: dict[str, str] = {
    LABELS_NAME: "image/tiff",
    MEASUREMENTS_NAME: "text/csv",
    OVERLAY_NAME: "image/png",
    LOG_NAME: "application/x-ndjson",
    OME_ZARR_NAME: OME_ZARR_MEDIA_TYPE,
}
DIRECTORY_ARTIFACTS = frozenset({OME_ZARR_NAME})

PARTIAL_DIR = ".partial"
JOBS_DIR = ".jobs"
OWNERS_DIR = ".owners"
PRUNE_LOCK_NAME = ".prune.lock"

_RENAME_ATTEMPTS = 20
_RENAME_DELAY_S = 0.05
_RESERVED_IDS_KEPT = 4096


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def directory_digest(path: Path) -> tuple[int, str]:
    """``(total bytes, tree SHA-256)`` of a directory artifact.

    The digest is the SHA-256 of one line ``<relative POSIX path>\t<bytes>\t<file SHA-256>\n``
    per regular file, sorted by path; directories themselves contribute nothing.
    """
    lines: list[str] = []
    total = 0
    for file in sorted((f for f in path.rglob("*") if f.is_file()), key=lambda f: f.relative_to(path).as_posix()):
        size = file.stat().st_size
        total += size
        lines.append(f"{file.relative_to(path).as_posix()}\t{size}\t{sha256_file(file)}\n")
    return total, hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def zip_directory(path: Path) -> bytes:
    """The directory as a ZIP archive whose single top-level folder is ``path.name`` (stored, not deflated)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for file in sorted(f for f in path.rglob("*") if f.is_file()):
            archive.write(file, f"{path.name}/{file.relative_to(path).as_posix()}")
    return buffer.getvalue()


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _file_bytes(entry: os.DirEntry[str]) -> int:
    try:
        return entry.stat(follow_symlinks=False).st_size
    except OSError:
        return 0


def _tree_bytes(path: Path) -> int:
    """Bytes of the regular files below ``path`` (links are not followed; vanished files count 0)."""
    total = 0
    stack = [path]
    while stack:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                stack.append(Path(entry.path))
            elif entry.is_file(follow_symlinks=False):
                total += _file_bytes(entry)
    return total


def new_run_id(now: datetime | None = None) -> str:
    """``run_<YYYYMMDDTHHMMSSZ>_<8 hex>`` in UTC."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"run_{moment:%Y%m%dT%H%M%SZ}_{secrets.token_hex(4)}"


def replace_with_retry(src: Path, dst: Path) -> None:
    """``os.replace`` that retries transient Windows sharing violations (indexers, antivirus)."""
    for attempt in range(_RENAME_ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _RENAME_ATTEMPTS - 1:
                raise
            time.sleep(_RENAME_DELAY_S)


def _rename_dir_with_retry(src: Path, dst: Path) -> None:
    for attempt in range(_RENAME_ATTEMPTS):
        try:
            os.rename(src, dst)
            return
        except FileExistsError:
            raise
        except PermissionError:
            if attempt == _RENAME_ATTEMPTS - 1:
                raise
            time.sleep(_RENAME_DELAY_S)
        except OSError as exc:
            if exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
                raise FileExistsError(str(dst)) from exc
            raise


# --------------------------------------------------------------------------- process ownership

if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class _OwnerLock:
    """Exclusive OS lock held on ``<owners_dir>/<instance_id>.lock`` while the store is open.

    The operating system releases the lock when the process dies, so a lock
    that can be acquired means its owner is gone.
    """

    def __init__(self, owners_dir: Path, instance_id: str) -> None:
        self.path = owners_dir / f"{instance_id}.lock"
        self._fd: int | None = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        if not _try_lock(self._fd):
            os.close(self._fd)
            self._fd = None
            raise BiaError(ErrorCode.INTERNAL, f"Cannot lock the run store owner file {self.path}.")

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            _unlock(self._fd)
        except OSError:
            logger.debug("owner lock already released", exc_info=True)
        os.close(self._fd)
        self._fd = None
        try:
            self.path.unlink()
        except OSError:
            logger.debug("owner lock file %s not removed", self.path, exc_info=True)


def owner_alive(owners_dir: Path, owner_id: str) -> bool:
    """True when the store instance ``owner_id`` still holds its OS lock."""
    if not _OWNER_ID_RE.match(owner_id):
        return False
    path = owners_dir / f"{owner_id}.lock"
    try:
        fd = os.open(path, os.O_RDWR)
    except FileNotFoundError:
        return False
    except OSError:
        return True  # cannot inspect it; assume alive rather than destroy its work
    try:
        if _try_lock(fd):
            _unlock(fd)
            return False
        return True
    finally:
        os.close(fd)


class StoreLock:
    """Reentrant lock shared by every thread and process that opens the same lock file.

    A thread lock orders the threads of this process; an exclusive OS lock on
    ``path`` orders the processes. The operating system drops the OS lock when
    a process dies, so a crash never leaves the store locked.
    """

    _POLL_S = 0.02

    def __init__(self, path: Path) -> None:
        self.path = path
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._fd: int | None = None

    def acquire(self, timeout_s: float | None = None) -> bool:
        """Wait up to ``timeout_s`` (forever when ``None``, not at all when 0); True when held."""
        deadline = None if timeout_s is None else time.monotonic() + max(timeout_s, 0.0)
        if not self._thread_lock.acquire(timeout=-1 if timeout_s is None else max(timeout_s, 0.0)):
            return False
        if self._depth:
            self._depth += 1
            return True
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            self._thread_lock.release()
            raise
        while not _try_lock(fd):
            if deadline is not None and time.monotonic() >= deadline:
                os.close(fd)
                self._thread_lock.release()
                return False
            time.sleep(self._POLL_S)
        self._fd, self._depth = fd, 1
        return True

    def __enter__(self) -> StoreLock:
        self.acquire()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()

    def release(self) -> None:
        self._depth -= 1
        if self._depth == 0 and self._fd is not None:
            fd, self._fd = self._fd, None
            try:
                _unlock(fd)
            except OSError:
                logger.debug("store lock %s already released", self.path, exc_info=True)
            os.close(fd)
        self._thread_lock.release()


class ProcessLock:
    """Exclusive OS lock on ``path`` held across threads: any thread of the holder may release it.

    For a slot held for the length of a background task (a training run starts on a request
    thread and ends on a reader thread); callers order their own threads. The operating
    system drops the lock when the process dies.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None
        self._guard = threading.Lock()

    def try_acquire(self) -> bool:
        with self._guard:
            if self._fd is not None:
                return False
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
            if not _try_lock(fd):
                os.close(fd)
                return False
            self._fd = fd
            return True

    def release(self) -> None:
        with self._guard:
            fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _unlock(fd)
        except OSError:
            logger.debug("process lock %s already released", self.path, exc_info=True)
        os.close(fd)


# --------------------------------------------------------------------------- caches


class LruCache[K, V]:
    """Thread-safe LRU bounded by entry count and by the summed ``size_of`` of its values."""

    def __init__(self, max_entries: int, max_bytes: int, size_of: Callable[[V], int]) -> None:
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._size_of = size_of
        self._items: OrderedDict[K, tuple[V, int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get_or_load(self, key: K, load: Callable[[], V]) -> V:
        with self._lock:
            hit = self._items.get(key)
            if hit is not None:
                self._items.move_to_end(key)
                return hit[0]
        value = load()  # outside the lock: loads are slow; a duplicate concurrent load is harmless
        size = self._size_of(value)
        with self._lock:
            hit = self._items.get(key)
            if hit is not None:
                self._items.move_to_end(key)
                return hit[0]
            if size <= self._max_bytes:
                self._items[key] = (value, size)
                self._bytes += size
                while len(self._items) > self._max_entries or self._bytes > self._max_bytes:
                    _, (_, evicted) = self._items.popitem(last=False)
                    self._bytes -= evicted
        return value

    def discard(self, key: K) -> None:
        with self._lock:
            hit = self._items.pop(key, None)
            if hit is not None:
                self._bytes -= hit[1]

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


# --------------------------------------------------------------------------- drafts and index


class RunDraft:
    """A run being written under ``.partial/<run_id>/``; paths of the canonical artifacts."""

    def __init__(self, run_id: str, directory: Path) -> None:
        self.run_id = run_id
        self.directory = directory

    @property
    def labels_path(self) -> Path:
        return self.directory / LABELS_NAME

    @property
    def measurements_path(self) -> Path:
        return self.directory / MEASUREMENTS_NAME

    @property
    def overlay_path(self) -> Path:
        return self.directory / OVERLAY_NAME

    @property
    def log_path(self) -> Path:
        return self.directory / LOG_NAME

    @property
    def ome_zarr_path(self) -> Path:
        return self.directory / OME_ZARR_NAME

    def artifacts(self) -> list[ArtifactInfo]:
        """ArtifactInfo (size, SHA-256) of every canonical artifact present, in manifest order."""
        found: list[ArtifactInfo] = []
        for name, media_type in ARTIFACT_MEDIA_TYPES.items():
            path = self.directory / name
            if name in DIRECTORY_ARTIFACTS and path.is_dir():
                size, digest = directory_digest(path)
                found.append(ArtifactInfo(name=name, media_type=media_type, bytes=size, sha256=digest))
            elif path.is_file():
                found.append(
                    ArtifactInfo(name=name, media_type=media_type, bytes=path.stat().st_size, sha256=sha256_file(path))
                )
        return found


@dataclass(frozen=True)
class _Entry:
    manifest: RunManifest
    summary: RunSummary
    bytes: int


def _labels_size(value: np.ndarray) -> int:
    return int(value.nbytes)


def _table_size(value: pd.DataFrame) -> int:
    return int(value.memory_usage(index=True, deep=False).sum())


@dataclass(frozen=True)
class PruneResult:
    """What :meth:`FsRunStore.prune` selected and did."""

    delete: list[PruneCandidate]  # deleted, or to be deleted by the same call without dry_run
    kept_parents: list[PruneCandidate]  # old, kept because a kept run names them as parent_run
    kept_active: list[PruneCandidate]  # old, kept because a queued or running job names them
    done: list[str]
    errors: list[str]


class FsRunStore:
    """Durable, append-only run store; thread-safe."""

    def __init__(
        self,
        root: Path,
        *,
        on_created: Callable[[RunSummary], None] | None = None,
        on_removed: Callable[[list[str]], None] | None = None,
        labels_cache_entries: int = 8,
        labels_cache_bytes: int = 512 * MIB,
        measurements_cache_entries: int = 16,
        measurements_cache_bytes: int = 256 * MIB,
    ) -> None:
        self.root = Path(root).resolve()
        self.partial_dir = self.root / PARTIAL_DIR
        self.jobs_dir = self.root / JOBS_DIR
        self.owners_dir = self.root / OWNERS_DIR
        for directory in (self.root, self.partial_dir, self.jobs_dir, self.owners_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.instance_id = secrets.token_hex(6)
        self._owner_lock = _OwnerLock(self.owners_dir, self.instance_id)
        self._on_created = on_created
        self._on_removed = on_removed
        # Orders prunes against job submissions that name a parent_run, across processes.
        self.prune_lock = StoreLock(self.root / PRUNE_LOCK_NAME)
        self._lock = threading.RLock()
        self._index: dict[str, _Entry] = {}
        self._ordered: list[str] | None = None
        self._invalid: set[str] = set()
        self._reserved: OrderedDict[str, None] = OrderedDict()
        self._labels: LruCache[str, np.ndarray] = LruCache(labels_cache_entries, labels_cache_bytes, _labels_size)
        self._tables: LruCache[str, pd.DataFrame] = LruCache(
            measurements_cache_entries, measurements_cache_bytes, _table_size
        )
        self._watcher: threading.Thread | None = None
        self._watch_stop = threading.Event()
        self._closed = False
        self.sweep()
        self._scan(notify=False)

    # -- ownership and sweep ----------------------------------------------------

    def owner_alive(self, owner_id: str) -> bool:
        """True for this instance and for any other live store instance on the same directory."""
        return owner_id == self.instance_id or owner_alive(self.owners_dir, owner_id)

    def sweep(self) -> list[str]:
        """Remove partial runs whose writer is gone and stale owner lock files; return removed run IDs."""
        removed: list[str] = []
        for entry in list(os.scandir(self.partial_dir)):
            if entry.name.endswith(".owner"):
                continue
            owner_file = self.partial_dir / f"{entry.name}.owner"
            owner = _read_owner(owner_file)
            if owner is not None and self.owner_alive(owner):
                continue
            path = Path(entry.path)
            try:
                if entry.is_dir(follow_symlinks=False):
                    shutil.rmtree(path)
                else:
                    path.unlink()
                owner_file.unlink(missing_ok=True)
                removed.append(entry.name)
            except OSError:
                logger.warning("could not sweep partial run %s", path, exc_info=True)
        for owner_file in self.partial_dir.glob("*.owner"):
            if not (self.partial_dir / owner_file.name[: -len(".owner")]).exists():
                owner = _read_owner(owner_file)
                if owner is None or not self.owner_alive(owner):
                    owner_file.unlink(missing_ok=True)
        for lock_file in self.owners_dir.glob("*.lock"):
            owner = lock_file.stem
            if owner != self.instance_id and not owner_alive(self.owners_dir, owner):
                try:
                    lock_file.unlink()
                except OSError:
                    logger.debug("stale owner file %s kept", lock_file, exc_info=True)
        if removed:
            logger.info("swept %d partial run(s): %s", len(removed), ", ".join(sorted(removed)))
        return removed

    # -- writing ----------------------------------------------------------------

    def reserve_run_id(self) -> str:
        """A new run ID unused in this store (committed, partial or reserved in this process)."""
        with self._lock:
            while True:
                run_id = new_run_id()
                if (
                    run_id not in self._reserved
                    and run_id not in self._index
                    and not (self.root / run_id).exists()
                    and not (self.partial_dir / run_id).exists()
                ):
                    self._reserved[run_id] = None
                    while len(self._reserved) > _RESERVED_IDS_KEPT:
                        self._reserved.popitem(last=False)
                    return run_id

    def begin(self, run_id: str) -> RunDraft:
        """Create ``.partial/<run_id>/`` owned by this instance."""
        _require_run_id(run_id)
        directory = self.partial_dir / run_id
        if (self.root / run_id).exists():
            raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} is already committed; runs are immutable.")
        owner_file = self.partial_dir / f"{run_id}.owner"
        # The owner marker exists before the directory, so a concurrent sweep never sees an unowned draft.
        try:
            with owner_file.open("x", encoding="ascii") as fh:
                fh.write(self.instance_id)
        except FileExistsError:
            raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} is already being written.") from None
        try:
            directory.mkdir()
        except FileExistsError:
            owner_file.unlink(missing_ok=True)
            raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} is already being written.") from None
        return RunDraft(run_id, directory)

    def discard(self, run_id: str) -> None:
        """Delete the partial run (no effect when absent)."""
        _require_run_id(run_id)
        directory = self.partial_dir / run_id
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
        (self.partial_dir / f"{run_id}.owner").unlink(missing_ok=True)

    def commit(self, run_id: str, manifest: RunManifest) -> RunManifest:
        """Write ``manifest.json`` into the partial run and publish it with one directory rename."""
        _require_run_id(run_id)
        if manifest.run_id != run_id:
            raise BiaError(ErrorCode.INTERNAL, f"Manifest run_id {manifest.run_id} does not match {run_id}.")
        source = self.partial_dir / run_id
        if not source.is_dir():
            raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} has no partial directory to commit.")
        for artifact in manifest.artifacts:
            path = source / artifact.name
            directory = artifact.name in DIRECTORY_ARTIFACTS and path.is_dir()
            if not _ARTIFACT_NAME_RE.match(artifact.name) or not (directory or path.is_file()):
                raise BiaError(ErrorCode.INTERNAL, f"Artifact {artifact.name!r} of run {run_id} is missing.")
            size = directory_digest(path)[0] if directory else path.stat().st_size
            if size != artifact.bytes:
                raise BiaError(ErrorCode.INTERNAL, f"Artifact {artifact.name!r} of run {run_id} changed size.")
        manifest_path = source / MANIFEST_NAME
        manifest_path.write_text(manifest.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8")
        for path in source.rglob("*"):
            _fsync(path)
        target = self.root / run_id
        with self._lock:
            if target.exists():
                raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} is already committed; runs are immutable.")
            try:
                _rename_dir_with_retry(source, target)
            except FileExistsError:
                raise BiaError(ErrorCode.INTERNAL, f"Run {run_id} is already committed; runs are immutable.") from None
            (self.partial_dir / f"{run_id}.owner").unlink(missing_ok=True)
            entry = _entry_for(manifest, target)
            self._index[run_id] = entry
            self._ordered = None
            self._reserved.pop(run_id, None)
        logger.info("committed run %s (%s)", run_id, manifest.status)
        self._notify([entry.summary])
        return manifest

    # -- reading ----------------------------------------------------------------

    def get(self, run_id: str) -> RunManifest:
        """The validated manifest; ``RUN_NOT_FOUND`` for unknown, malformed or invalid IDs."""
        if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id):
            raise _not_found(run_id)
        with self._lock:
            entry = self._index.get(run_id)
        if entry is not None:
            return entry.manifest
        if (self.root / run_id).is_dir():  # committed by another process since the last scan
            self.refresh()
            with self._lock:
                entry = self._index.get(run_id)
        if entry is None:
            raise _not_found(run_id)
        return entry.manifest

    def exists(self, run_id: str) -> bool:
        try:
            self.get(run_id)
        except BiaError:
            return False
        return True

    def list(self, ref: str | None = None) -> list[RunSummary]:
        """Run summaries, newest first (by ``created_at``, then run ID)."""
        self.refresh()
        with self._lock:
            ordered = self._order()
            summaries = [self._index[r].summary for r in ordered]
        if ref is not None:
            summaries = [s for s in summaries if s.ref == ref]
        return summaries

    def newest_run_id(self) -> str | None:
        with self._lock:
            ordered = self._order()
            return ordered[0] if ordered else None

    def count(self) -> int:
        with self._lock:
            return len(self._index)

    def total_bytes(self) -> int:
        """Bytes of every committed run (manifest plus listed artifacts)."""
        with self._lock:
            return sum(e.bytes for e in self._index.values())

    def usage(self) -> StoreUsage:
        """Bytes under the store directory by kind (walks the tree) and the free space of its disk."""
        self.refresh()
        runs = logs = other = 0
        for entry in os.scandir(self.root):
            size = _tree_bytes(Path(entry.path)) if entry.is_dir(follow_symlinks=False) else _file_bytes(entry)
            if RUN_ID_RE.match(entry.name) and entry.is_dir(follow_symlinks=False):
                log = _file_size(Path(entry.path) / LOG_NAME)
                logs += log
                runs += size - log
            else:
                other += size
        disk = shutil.disk_usage(self.root)
        with self._lock:
            run_count = len(self._index)
            oldest = min((e.manifest.created_at for e in self._index.values()), default=None)
        return StoreUsage(
            runs_dir=str(self.root),
            run_count=run_count,
            total_bytes=runs + logs + other,
            runs_bytes=runs,
            logs_bytes=logs,
            other_bytes=other,
            disk_total_bytes=disk.total,
            disk_free_bytes=disk.free,
            oldest_run_at=oldest,
        )

    def prune(
        self,
        cutoff: datetime,
        *,
        dry_run: bool,
        force: bool,
        protected: frozenset[str] = frozenset(),
        only: frozenset[str] | None = None,
    ) -> PruneResult:
        """Delete committed runs created before ``cutoff``.

        A run that a kept run names as ``parent_run`` is kept (its lineage stays
        whole) unless ``force``; runs in ``protected`` (parents of queued or
        running jobs) are always kept. With ``only`` (the runs a preview listed),
        every other run counts as kept. Only ``<root>/<run_id>`` directories
        whose name is a run ID and that are not links are touched: each is first
        renamed into ``.partial/`` (one atomic step, so a crash never leaves half
        a run visible; a later sweep removes the remains) and then deleted.
        ``dry_run`` deletes nothing. Callers hold :attr:`prune_lock`.
        """
        self.refresh()
        with self._lock:
            indexed = dict(self._index)
        entries = {r: e for r, e in indexed.items() if self._is_run_directory(r)}
        children: dict[str, list[str]] = {}
        for run_id, entry in entries.items():
            parent = entry.manifest.parent_run
            if parent is not None:
                children.setdefault(parent, []).append(run_id)
        aged = {r for r, e in entries.items() if e.manifest.created_at < cutoff}
        active = aged & protected
        old = {r for r in aged - active if only is None or r in only}
        deletable = set(old)
        if not force:
            changed = True
            while changed:  # a kept child keeps its parent, which may keep the grandparent
                changed = False
                for run_id in list(deletable):
                    if any(child not in deletable for child in children.get(run_id, ())):
                        deletable.discard(run_id)
                        changed = True

        def candidate(run_id: str) -> PruneCandidate:
            entry = entries[run_id]
            kept_children = sorted(c for c in children.get(run_id, ()) if c not in deletable)
            return PruneCandidate(
                run_id=run_id,
                created_at=entry.manifest.created_at,
                status=entry.manifest.status,
                bytes=entry.bytes,
                children=kept_children,
            )

        def order(run_id: str) -> tuple[datetime, str]:
            return entries[run_id].manifest.created_at, run_id

        delete = [candidate(r) for r in sorted(deletable, key=order)]
        kept = [candidate(r) for r in sorted(old - deletable, key=order)]
        kept_active = [candidate(r) for r in sorted(active, key=order)]
        done: list[str] = []
        errors: list[str] = []
        if dry_run:
            return PruneResult(delete, kept, kept_active, done, errors)
        for item in delete:
            try:
                self._delete_run(item.run_id)
                done.append(item.run_id)
            except OSError as exc:
                errors.append(f"{item.run_id}: {type(exc).__name__}: {exc.strerror or exc}")
                logger.warning("could not prune run %s", item.run_id, exc_info=True)
        if done:
            logger.info("pruned %d run(s) created before %s", len(done), cutoff.isoformat())
            self._notify_removed(done)
        return PruneResult(delete, kept, kept_active, done, errors)

    def _is_run_directory(self, run_id: str) -> bool:
        """A real directory directly under root: never a symlink, junction or a path that leaves the store."""
        directory = self.root / run_id
        try:
            return (
                not directory.is_symlink()
                and not directory.is_junction()
                and directory.is_dir()
                and directory.resolve().parent == self.root
            )
        except OSError:
            return False

    def _delete_run(self, run_id: str) -> None:
        _require_run_id(run_id)
        directory = self.root / run_id
        if not self._is_run_directory(run_id):
            raise OSError(errno.ENOENT, "not a run directory of this store")
        trash = self.partial_dir / f".prune-{run_id}-{secrets.token_hex(4)}"
        with self._lock:
            _rename_dir_with_retry(directory, trash)
            self._index.pop(run_id, None)
            self._ordered = None
        # One audit record per run, at WARNING so one-shot CLI prunes (WARNING level) keep it too.
        logger.warning("run %s deleted by prune", run_id, extra={"run_id": run_id})
        self._labels.discard(run_id)
        self._tables.discard(run_id)
        shutil.rmtree(trash, ignore_errors=True)
        # The run's saved measurement filters are user state about this run only: they go with it.
        (self.root / FILTERS_DIR / f"{run_id}.json").unlink(missing_ok=True)

    def run_dir(self, run_id: str) -> Path:
        self.get(run_id)
        return self.root / run_id

    def artifact_path(self, run_id: str, name: str) -> Path:
        """Path of ``manifest.json`` or of an artifact listed in the run's manifest; nothing else."""
        manifest = self.get(run_id)
        listed = [a.name for a in manifest.artifacts]
        if name != MANIFEST_NAME and name not in listed:
            recovery = "Use one of: " + ", ".join([MANIFEST_NAME, *listed]) + "."
            if name == OME_ZARR_NAME:
                recovery = (
                    f"{OME_ZARR_NAME} is written only for runs of a local OME-Zarr image (file:...); "
                    "remote sources are never written. " + recovery
                )
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} has no artifact named {name!r}.",
                field="name",
                recovery=recovery,
            )
        directory = self.root / run_id
        path = directory / name
        present = path.is_dir() if name in DIRECTORY_ARTIFACTS else path.is_file()
        if path.parent != directory or not present:
            raise BiaError(ErrorCode.INTERNAL, f"Artifact {name!r} of run {run_id} is missing from the store.")
        return path

    def labels(self, run_id: str) -> np.ndarray:
        """The run's label image (read-only array, cached)."""
        path = self._require_artifact(run_id, LABELS_NAME)

        def load() -> np.ndarray:
            array, _ = labels_io.read_labels(path)
            array = np.asarray(array)
            array.flags.writeable = False
            return array

        return self._labels.get_or_load(run_id, load)

    def measurements(self, run_id: str) -> pd.DataFrame:
        """The run's measurement table (cached; callers must not modify it in place)."""
        path = self._require_artifact(run_id, MEASUREMENTS_NAME)
        return self._tables.get_or_load(run_id, lambda: measure.read_csv(path))

    # -- discovery --------------------------------------------------------------

    def refresh(self) -> list[RunSummary]:
        """Index runs committed by other processes (and forget removed ones); returns the new runs."""
        return self._scan(notify=True)

    def start_watcher(self, interval_s: float = 1.0) -> None:
        """Poll the store directory in a daemon thread; new runs reach ``on_created``."""
        with self._lock:
            if self._watcher is not None or self._closed:
                return
            self._watch_stop.clear()
            self._watcher = threading.Thread(
                target=self._watch, args=(interval_s,), name="bia-store-watcher", daemon=True
            )
            self._watcher.start()

    def stop_watcher(self) -> None:
        with self._lock:
            watcher, self._watcher = self._watcher, None
        if watcher is not None:
            self._watch_stop.set()
            watcher.join(timeout=5.0)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.stop_watcher()
        self._owner_lock.release()

    # -- internals --------------------------------------------------------------

    def _watch(self, interval_s: float) -> None:
        while not self._watch_stop.wait(interval_s):
            try:
                self.refresh()
            except Exception:
                logger.exception("run store refresh failed")

    def _scan(self, *, notify: bool) -> list[RunSummary]:
        try:
            names = {
                e.name for e in os.scandir(self.root) if RUN_ID_RE.match(e.name) and e.is_dir(follow_symlinks=False)
            }
        except FileNotFoundError:
            names = set()
        added: list[_Entry] = []
        removed: list[str] = []
        with self._lock:
            for gone in sorted(set(self._index) - names):
                removed.append(gone)
                del self._index[gone]
                self._labels.discard(gone)
                self._tables.discard(gone)
                self._ordered = None
            for run_id in sorted(names - set(self._index) - self._invalid):
                entry = self._load(run_id)
                if entry is None:
                    self._invalid.add(run_id)
                    continue
                self._index[run_id] = entry
                self._ordered = None
                added.append(entry)
        summaries = [e.summary for e in added]
        if notify:
            self._notify_removed(removed)
            self._notify(summaries)
        return summaries

    def _load(self, run_id: str) -> _Entry | None:
        directory = self.root / run_id
        try:
            text = (directory / MANIFEST_NAME).read_text(encoding="utf-8")
            manifest = RunManifest.model_validate_json(text)
        except (OSError, ValidationError, ValueError) as exc:
            logger.warning("skipping %s: invalid or unreadable manifest (%s)", directory, exc)
            return None
        if manifest.run_id != run_id:
            logger.warning("skipping %s: manifest names run %s", directory, manifest.run_id)
            return None
        if any(not _ARTIFACT_NAME_RE.match(a.name) or a.name == MANIFEST_NAME for a in manifest.artifacts):
            logger.warning("skipping %s: manifest lists an invalid artifact name", directory)
            return None
        return _entry_for(manifest, directory)

    def _order(self) -> list[str]:
        if self._ordered is None:
            self._ordered = sorted(self._index, key=lambda r: (self._index[r].manifest.created_at, r), reverse=True)
        return self._ordered

    def _notify(self, summaries: list[RunSummary]) -> None:
        if self._on_created is None:
            return
        for summary in summaries:
            try:
                self._on_created(summary)
            except Exception:
                logger.exception("run.created callback failed for %s", summary.run_id)

    def _notify_removed(self, run_ids: list[str]) -> None:
        if self._on_removed is None or not run_ids:
            return
        try:
            self._on_removed(run_ids)
        except Exception:
            logger.exception("run.deleted callback failed for %d run(s)", len(run_ids))

    def _require_artifact(self, run_id: str, name: str) -> Path:
        manifest = self.get(run_id)
        if manifest.artifact(name) is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Run {run_id} has status {manifest.status} and no {name}.",
                field="run_id",
                recovery="Use a succeeded run; call overview for recent run IDs.",
            )
        return self.artifact_path(run_id, name)


def _entry_for(manifest: RunManifest, directory: Path) -> _Entry:
    try:
        manifest_bytes = (directory / MANIFEST_NAME).stat().st_size
    except OSError:
        manifest_bytes = 0
    total = manifest_bytes + sum(a.bytes for a in manifest.artifacts)
    return _Entry(manifest=manifest, summary=RunSummary.from_manifest(manifest), bytes=total)


def _read_owner(path: Path) -> str | None:
    try:
        owner = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return owner if _OWNER_ID_RE.match(owner) else None


def _fsync(path: Path) -> None:
    if not path.is_file():
        return
    with path.open("r+b") as fh:
        os.fsync(fh.fileno())


def _require_run_id(run_id: str) -> None:
    if not RUN_ID_RE.match(run_id):
        raise BiaError(ErrorCode.INTERNAL, f"Malformed run ID {run_id!r}.")


def _not_found(run_id: object) -> BiaError:
    return BiaError(ErrorCode.RUN_NOT_FOUND, f"Run {run_id!s:.80} does not exist.", field="run_id")


# --------------------------------------------------------------------------- evaluation reports

EVALS_DIR = "evals"
EVAL_ID_RE = re.compile(r"^eval_\d{8}T\d{6}Z_[0-9a-f]{8}$")
REPORT_NAME = "report.json"
_STALE_EVAL_PARTIAL_S = 3600.0
EVAL_MEDIA_TYPES: dict[str, str] = {".json": "application/json", ".csv": "text/csv", ".png": "image/png"}


def new_eval_id(now: datetime | None = None) -> str:
    """``eval_<YYYYMMDDTHHMMSSZ>_<8 hex>`` in UTC."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"eval_{moment:%Y%m%dT%H%M%SZ}_{secrets.token_hex(4)}"


class EvalDraft:
    """A report being written under ``evals/.partial/<eval_id>/``."""

    def __init__(self, eval_id: str, directory: Path) -> None:
        self.eval_id = eval_id
        self.directory = directory
        self._artifacts: list[ArtifactInfo] = []

    def write(self, name: str, data: bytes) -> ArtifactInfo:
        if not _ARTIFACT_NAME_RE.match(name) or name == REPORT_NAME:
            raise BiaError(ErrorCode.INTERNAL, f"Invalid evaluation artifact name {name!r}.")
        path = self.directory / name
        path.write_bytes(data)
        info = ArtifactInfo(
            name=name,
            media_type=EVAL_MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        self._artifacts.append(info)
        return info

    @property
    def artifacts(self) -> list[ArtifactInfo]:
        return list(self._artifacts)


class FsEvalStore:
    """Append-only evaluation reports in ``<runs_dir>/evals/<eval_id>/`` (``bia.eval/1``)."""

    def __init__(self, runs_root: Path) -> None:
        self.root = Path(runs_root).resolve() / EVALS_DIR
        self.partial_dir = self.root / PARTIAL_DIR
        self.partial_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._cache: dict[str, EvalReport] = {}
        now = time.time()
        for entry in os.scandir(self.partial_dir):
            try:
                stale = now - entry.stat(follow_symlinks=False).st_mtime > _STALE_EVAL_PARTIAL_S
            except OSError:
                continue
            if stale and entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path, ignore_errors=True)

    def begin(self, eval_id: str) -> EvalDraft:
        if not EVAL_ID_RE.match(eval_id):
            raise BiaError(ErrorCode.INTERNAL, f"Malformed evaluation ID {eval_id!r}.")
        directory = self.partial_dir / eval_id
        directory.mkdir()
        return EvalDraft(eval_id, directory)

    def discard(self, draft: EvalDraft) -> None:
        shutil.rmtree(draft.directory, ignore_errors=True)

    def commit(self, draft: EvalDraft, report: EvalReport) -> EvalReport:
        if report.eval_id != draft.eval_id:
            raise BiaError(ErrorCode.INTERNAL, "Report and draft name different evaluations.")
        (draft.directory / REPORT_NAME).write_text(
            report.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8"
        )
        for path in draft.directory.iterdir():
            _fsync(path)
        _rename_dir_with_retry(draft.directory, self.root / draft.eval_id)
        with self._lock:
            self._cache[report.eval_id] = report
        logger.info("committed evaluation %s", report.eval_id)
        return report

    def list(self) -> list[EvalReport]:
        """Every readable report, newest first."""
        try:
            names = sorted(
                (e.name for e in os.scandir(self.root) if EVAL_ID_RE.match(e.name) and e.is_dir()), reverse=True
            )
        except FileNotFoundError:
            return []
        reports = []
        for name in names:
            try:
                reports.append(self.get(name))
            except BiaError:
                continue
        return reports

    def get(self, eval_id: str) -> EvalReport:
        if not isinstance(eval_id, str) or not EVAL_ID_RE.match(eval_id):
            raise _eval_not_found(eval_id)
        with self._lock:
            cached = self._cache.get(eval_id)
        if cached is not None:
            return cached
        try:
            report = EvalReport.model_validate_json((self.root / eval_id / REPORT_NAME).read_text(encoding="utf-8"))
        except (OSError, ValidationError, ValueError):
            raise _eval_not_found(eval_id) from None
        with self._lock:
            self._cache[eval_id] = report
        return report

    def artifact_path(self, eval_id: str, name: str) -> Path:
        report = self.get(eval_id)
        listed = [a.name for a in report.artifacts]
        if name != REPORT_NAME and name not in listed:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Evaluation {eval_id} has no artifact named {name!r}.",
                field="name",
                recovery="Use one of: " + ", ".join([REPORT_NAME, *listed]) + ".",
            )
        path = self.root / eval_id / name
        if not path.is_file():
            raise BiaError(ErrorCode.INTERNAL, f"Artifact {name!r} of evaluation {eval_id} is missing.")
        return path

    def directory(self, eval_id: str) -> Path:
        self.get(eval_id)
        return self.root / eval_id


def _eval_not_found(eval_id: object) -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"Evaluation {eval_id!s:.80} does not exist.",
        field="eval_id",
        recovery="List evaluations with GET /api/evaluations or bia eval --list.",
    )


# --------------------------------------------------------------------------- saved filters

FILTERS_DIR = ".filters"


class FsSavedFilterStore:
    """Named measurement filters per run in ``<runs_dir>/.filters/<run_id>.json`` (``bia.saved-filters/1``).

    Runs are immutable, so this user state lives beside them, not inside the run
    directory. Each write replaces the whole document atomically; the server is
    the only writer (a concurrent second server would be last-writer-wins).
    """

    def __init__(self, runs_root: Path) -> None:
        self.root = Path(runs_root).resolve() / FILTERS_DIR
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def get(self, run_id: str) -> SavedFilters:
        _require_run_id(run_id)
        with self._lock:
            return self._read(run_id)

    def update(self, run_id: str, change: Callable[[list[SavedFilter]], list[SavedFilter]]) -> SavedFilters:
        """Apply ``change`` to the run's items under the lock and write the result atomically."""
        _require_run_id(run_id)
        with self._lock:
            current = self._read(run_id)
            document = SavedFilters(run_id=run_id, items=change(list(current.items)))
            path = self.root / f"{run_id}.json"
            partial = path.with_name(f".{run_id}.{secrets.token_hex(4)}.json")
            try:
                partial.write_text(document.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8")
                replace_with_retry(partial, path)
            finally:
                partial.unlink(missing_ok=True)
            return document

    def _read(self, run_id: str) -> SavedFilters:
        path = self.root / f"{run_id}.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return SavedFilters(run_id=run_id)
        try:
            document = SavedFilters.model_validate_json(text)
        except ValidationError as exc:
            raise BiaError(
                ErrorCode.INTERNAL,
                f"Saved filters of run {run_id} cannot be read: {exc.errors()[0]['msg']}.",
                field="filters",
                recovery=f"Repair or delete {path}.",
            ) from exc
        if document.run_id != run_id:
            raise BiaError(ErrorCode.INTERNAL, f"{path.name} belongs to run {document.run_id}.", field="filters")
        return document
