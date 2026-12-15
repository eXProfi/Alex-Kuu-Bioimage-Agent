"""Find the data-root folder a browser drop refers to (task_0013, control C15).

Browsers expose neither absolute paths nor, without uploading, file contents.
A folder dragged from the operating system or chosen with a directory picker
yields its name and the relative names and sizes of its files. This module
searches the configured data root for folders with that name and compares
their complete file listings (relative path and size) with the browser's. Only
directory entries under the data root are listed: symbolic links and junctions
are neither followed nor counted, no file is opened, and client paths are
compared as strings, never joined to a server path. The search visits at most
``MAX_DIRECTORIES`` directories and ``MAX_DEPTH`` levels.
"""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path
from typing import Final

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import DroppedFile, LocatedFolder
from bioimage_agent.settings import Settings

from .refs import confine

__all__ = ["MAX_DEPTH", "MAX_DIRECTORIES", "locate_folder"]

MAX_DIRECTORIES: Final = 20_000
MAX_DEPTH: Final = 8
_MAX_CANDIDATES: Final = 10


def _check_relative(path: str) -> None:
    parts = path.split("/")
    if "\\" in path or ":" in path or any(part in {"", ".", ".."} for part in parts):
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "Dropped file names must be relative '/'-separated paths without '.', '..' or drive letters.",
            field="files",
        )


def _plain_dir(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir(follow_symlinks=False) and not entry.is_junction() and not entry.is_symlink()
    except OSError:
        return False


def _listing(folder: Path, limit: int) -> dict[str, int] | None:
    """Relative path → size of every regular file below ``folder``; ``None`` above ``limit`` files."""
    found: dict[str, int] = {}
    pending: deque[tuple[Path, str]] = deque([(folder, "")])
    while pending:
        directory, prefix = pending.popleft()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    name = f"{prefix}{entry.name}"
                    if _plain_dir(entry):
                        pending.append((Path(entry.path), f"{name}/"))
                        continue
                    try:
                        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                            continue
                        found[name] = entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
                    if len(found) > limit:
                        return None
        except OSError:
            return None
    return found


def locate_folder(settings: Settings, name: str, files: list[DroppedFile]) -> LocatedFolder:
    """The unique folder under the data root named ``name`` whose files equal ``files``."""
    if "/" in name or "\\" in name or name in {".", ".."}:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The dropped folder name is not a single name.", field="name")
    wanted: dict[str, int] = {}
    for item in files:
        _check_relative(item.path)
        if item.path in wanted:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"{item.path} is listed twice.", field="files")
        wanted[item.path] = item.size

    root = settings.resolved_data_root
    candidates: list[Path] = [root] if root.name == name else []
    visited = 0
    truncated = False
    queue: deque[tuple[Path, int]] = deque([(root, 0)])
    while queue:
        directory, depth = queue.popleft()
        visited += 1
        if visited > MAX_DIRECTORIES:
            truncated = True
            break
        try:
            with os.scandir(directory) as entries:
                children = [entry for entry in entries if _plain_dir(entry)]
        except OSError:
            continue
        for entry in children:
            path = Path(entry.path)
            if entry.name == name:
                candidates.append(path)
            # OME-Zarr stores are images, not folders of images: do not walk their chunk trees.
            if depth + 1 < MAX_DEPTH and not entry.name.lower().endswith(".zarr"):
                queue.append((path, depth + 1))

    matches: list[str] = []
    names: list[str] = []
    for candidate in candidates:
        try:
            resolved = confine(candidate.relative_to(root), root, field="folder")
        except BiaError:
            continue
        relative = resolved.relative_to(root).as_posix()
        if len(names) < _MAX_CANDIDATES:
            names.append(relative)
        if _listing(resolved, len(wanted)) == wanted:
            matches.append(relative)

    if len(matches) > 1:
        return LocatedFolder(status="ambiguous", candidates=matches[:_MAX_CANDIDATES], searched=visited)
    if truncated:
        # A further match may lie beyond the bound, so a single match is not known to be unique.
        return LocatedFolder(status="search_limit", candidates=names, searched=MAX_DIRECTORIES)
    if matches:
        return LocatedFolder(status="found", folder=matches[0], candidates=names, searched=visited)
    return LocatedFolder(status="not_found", candidates=names, searched=visited)
