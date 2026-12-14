"""Public registry for IDR, OME-Zarr, TIFF, PNG and vendor microscope images.

Format readers (zarr, fsspec/aiohttp, tifffile) load when a source is first
resolved, so listing runs or images does not pay their import cost.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.ports import ImageSource
from bioimage_agent.domain.types import BATCH_MAX_ITEMS, ImageFormat, ImageListItem, SkippedFile
from bioimage_agent.settings import Settings

from .cache import load_json
from .refs import BROWSE_PREFIXES, ParsedRef, allowed_host, confine, parse_ref

__all__ = ["find_images", "parse_ref", "resolve_source", "scan_local_images"]


def resolve_source(ref: str, settings: Settings) -> ImageSource:
    parsed = parse_ref(ref)
    if parsed.kind == "zarr":
        allowed_host(parsed.value, settings)
    if parsed.kind != "file" and settings.offline:
        raise BiaError(ErrorCode.SOURCE_UNREACHABLE, "offline mode", field="ref")
    if parsed.kind == "idr":
        from .http import get_json
        from .idr import resolve_idr
        from .zarr_source import open_zarr

        url, details = resolve_idr(parsed, settings)
        if get_json(f"{url}/.zattrs", missing_ok=True) is None:
            raise BiaError(ErrorCode.SOURCE_INVALID, "IDR image has no public OME-Zarr; use a zarr: URL", field="ref")
        return open_zarr(parsed, url, settings, details=details)
    if parsed.kind == "zarr":
        from .zarr_source import open_zarr

        return open_zarr(parsed, parsed.value, settings)

    root = settings.resolved_data_root
    path = confine(parsed.value, root)
    canonical = ParsedRef("file", path.relative_to(root).as_posix())
    image_format = _file_format(path)
    if image_format == "ome-zarr":
        from .zarr_source import open_zarr

        return open_zarr(canonical, path, settings)
    if image_format in {"ome-tiff", "tiff"}:
        from .tiff_source import open_tiff

        return open_tiff(path, canonical.canonical, settings)
    if image_format == "png":
        from .png_source import open_png

        return open_png(path, canonical.canonical, settings)
    if image_format in {"czi", "nd2", "lif", "oir", "vsi"}:
        from .microscope import open_microscope

        return open_microscope(path, canonical.canonical, settings, image_format)
    raise BiaError(ErrorCode.SOURCE_INVALID, "Unsupported local image format.", field="ref")


def _file_format(path: Path) -> ImageFormat | None:
    name = path.name.lower()
    if path.is_dir():
        return "ome-zarr" if name.endswith(".zarr") else None
    if not path.is_file():
        return None
    if name.endswith(".png"):
        return "png"
    if name.endswith((".ome.tif", ".ome.tiff")):
        return "ome-tiff"
    if name.endswith((".tif", ".tiff")):
        return "tiff"
    return MICROSCOPE_FORMATS.get(path.suffix.lower())


# Kept here (not imported from .microscope) so listing folders never imports the vendor readers.
MICROSCOPE_FORMATS: dict[str, ImageFormat] = {".czi": "czi", ".nd2": "nd2", ".lif": "lif", ".oir": "oir", ".vsi": "vsi"}


def _vsi_companion(path: Path) -> bool:
    """cellSens keeps the pixels of ``name.vsi`` in the folder ``_name_`` beside it."""
    name = path.name
    return (
        len(name) > 2 and name.startswith("_") and name.endswith("_") and path.with_name(f"{name[1:-1]}.vsi").is_file()
    )


def _entries(
    folder: Path,
    root: Path,
    *,
    descend: bool,
    skip: Callable[[Path, str], None] | None = None,
) -> Iterator[tuple[Path, ImageFormat]]:
    try:
        children = list(folder.iterdir())
    except OSError:
        raise BiaError(ErrorCode.SOURCE_INVALID, "Cannot list the selected folder.", field="folder") from None
    for child in children:
        try:
            path = confine(child, root)
            image_format = _file_format(path)
            if image_format == "ome-zarr":
                attrs = load_json(confine(path / ".zattrs", root)) or {}
                multiscales = attrs.get("multiscales")
                if not isinstance(multiscales, list) or not multiscales:
                    if skip:
                        skip(child, "Directory is missing OME-Zarr multiscales metadata.")
                    continue
        except BiaError as exc:
            if skip:
                skip(child, exc.message)
            continue
        if image_format is not None:
            yield path, image_format
        elif path.is_dir():
            if descend and not _vsi_companion(path):
                try:
                    yield from _entries(path, root, descend=False, skip=skip)
                except BiaError as exc:
                    if skip is None:
                        raise
                    skip(child, exc.message)
            elif skip and not _vsi_companion(path):
                skip(child, "Nested folder is outside the folder scan depth.")
        elif skip:
            skip(child, "Unsupported local image format.")


def quick_folder_page(settings: Settings, folder: str) -> tuple[str, str | None, list[str]]:
    root = settings.resolved_data_root
    path = confine(folder, root, field="folder")
    if not path.is_dir():
        raise BiaError(ErrorCode.SOURCE_INVALID, "The selected path is not a directory.", field="folder")
    children: set[str] = set()
    try:
        for child in path.iterdir():
            if not child.is_dir():
                continue
            try:
                target = confine(child, root, field="folder")
            except BiaError:
                continue
            if target.parent == path:
                children.add(target.relative_to(root).as_posix())
    except OSError as exc:
        raise BiaError(ErrorCode.SOURCE_INVALID, "Cannot list the selected directory.", field="folder") from exc
    parent = path.parent.relative_to(root).as_posix() if path != root else None
    return path.relative_to(root).as_posix(), parent, sorted(children, key=lambda value: (value.casefold(), value))


def scan_local_images(settings: Settings, folder: str) -> tuple[str, list[ImageListItem], list[SkippedFile]]:
    """Use the local browser's file discovery and retain reasons for skipped inputs."""
    root = settings.resolved_data_root
    directory = confine(folder, root, field="folder")
    if not directory.is_dir():
        raise BiaError(ErrorCode.SOURCE_INVALID, "The selected folder is not a directory.", field="folder")

    skipped: list[SkippedFile] = []

    def record_skip(path: Path, reason: str) -> None:
        skipped.append(SkippedFile(path=path.relative_to(root).as_posix(), reason=reason))

    items: dict[Path, ImageListItem] = {}
    for path, image_format in _entries(directory, root, descend=True, skip=record_skip):
        if path not in items:
            items[path] = ImageListItem(
                ref=f"file:{path.relative_to(root).as_posix()}", name=path.name, format=image_format
            )
            if len(items) > BATCH_MAX_ITEMS:
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"Quick analysis supports at most {BATCH_MAX_ITEMS} images in a folder.",
                    field="folder",
                    recovery="Choose a folder for one batch.",
                )
    return (
        directory.relative_to(root).as_posix(),
        sorted(items.values(), key=lambda item: (item.ref.casefold(), item.ref)),
        skipped,
    )


def find_images(
    settings: Settings,
    *,
    query: str | None,
    folder: str | None,
    offset: int,
    limit: int,
) -> tuple[list[ImageListItem], int]:
    """List headers and filesystem metadata (or IDR containers through the IDR JSON API), never image pixels."""
    if offset < 0 or limit < 0:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Offset and limit must be non-negative.", field="pagination")
    if query and query.startswith(BROWSE_PREFIXES):
        from .idr import browse_idr

        return browse_idr(query, settings, offset=offset, limit=limit)
    if query and query.startswith(("idr:", "zarr:", "file:")):
        source = resolve_source(query, settings)
        try:
            metadata = source.metadata()
            items = [ImageListItem(ref=metadata.ref, name=metadata.name, format=metadata.format)]
        finally:
            source.close()
        return items[offset : offset + limit], 1

    root = settings.resolved_data_root
    directory = confine(folder or root, root, field="folder")
    if not directory.is_dir():
        raise BiaError(ErrorCode.SOURCE_INVALID, "The selected folder is not a directory.", field="folder")
    items = []
    seen: set[Path] = set()
    needle = (query or "").casefold()
    for path, image_format in _entries(directory, root, descend=True):
        relative = path.relative_to(root).as_posix()
        if path in seen or needle not in relative.casefold():
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        seen.add(path)
        items.append(
            ImageListItem(
                ref=f"file:{relative}",
                name=path.name,
                format=image_format,
                size_bytes=None if image_format == "ome-zarr" else stat.st_size,
                modified=datetime.fromtimestamp(stat.st_mtime, UTC),
            )
        )
    items.sort(key=lambda item: (item.name.casefold(), item.ref.casefold(), item.ref))
    return items[offset : offset + limit], len(items)
