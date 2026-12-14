"""Settle new files in a confined microscope output directory."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from watchfiles import watch

from .domain.errors import BiaError, ErrorCode
from .domain.types import ImageListItem, SkippedFile, WatchFolderStatus
from .settings import Settings
from .sources import scan_local_images
from .sources.refs import confine

logger = logging.getLogger(__name__)


class FolderWatch:
    def __init__(
        self,
        settings: Settings,
        folder: str,
        settle_seconds: float,
        advance: Callable[[list[ImageListItem]], dict[str, str] | None],
    ) -> None:
        root = settings.resolved_data_root
        self._directory = confine(folder, root, field="folder")
        if not self._directory.is_dir():
            raise BiaError(ErrorCode.SOURCE_INVALID, "Watch folder is not a directory.", field="folder")
        self._settings = settings
        self._settle_seconds = settle_seconds
        self._advance = advance
        self.status = WatchFolderStatus(folder=self._directory.relative_to(root).as_posix(), active=True)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="bia-watch-folder", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        observed: dict[str, tuple[tuple[int, int, int], float]] = {}
        handled: dict[str, tuple[int, int, int]] = {}
        issues: dict[str, str] = {}
        folder = self.status.folder or "."
        try:
            for _ in watch(self._directory, stop_event=self._stop, rust_timeout=1000, yield_on_timeout=True):
                if self._stop.is_set():
                    break
                _, items, _ = scan_local_images(self._settings, folder)
                now = time.monotonic()
                seen: dict[str, tuple[tuple[int, int, int], float]] = {}
                ready: list[ImageListItem] = []
                pending = 0
                for item in items:
                    path = confine(item.ref.removeprefix("file:"), self._settings.resolved_data_root)
                    if not path.is_file():
                        continue
                    try:
                        stat = path.stat()
                    except FileNotFoundError:
                        continue
                    stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                    previous = observed.get(item.ref)
                    since = previous[1] if previous and previous[0] == stamp else now
                    seen[item.ref] = (stamp, since)
                    if handled.get(item.ref) == stamp:
                        continue
                    pending += 1
                    if stat.st_size > 0 and now - since >= self._settle_seconds:
                        ready.append(item)
                observed = seen
                handled = {ref: stamp for ref, stamp in handled.items() if ref in observed}
                error = None
                try:
                    processed = self._advance(ready)
                except BiaError as exc:
                    error = exc.message
                    processed = None
                if processed is not None:
                    for item in ready:
                        handled[item.ref] = observed[item.ref][0]
                        issues.pop(item.ref, None)
                    issues.update(processed)
                    pending -= len(ready)
                issues = {ref: reason for ref, reason in issues.items() if ref in observed}
                self.status = WatchFolderStatus(
                    folder=folder,
                    active=True,
                    pending=pending,
                    error=error,
                    skipped=[
                        SkippedFile(path=ref.removeprefix("file:"), reason=reason)
                        for ref, reason in sorted(issues.items())
                    ],
                )
        except (BiaError, OSError) as exc:
            self.status = self.status.model_copy(update={"error": str(exc)})
        except Exception:
            logger.exception("Folder watch failed")
            self.status = self.status.model_copy(update={"error": "Folder watch stopped unexpectedly."})
        finally:
            self.status = self.status.model_copy(update={"active": False, "pending": 0})
