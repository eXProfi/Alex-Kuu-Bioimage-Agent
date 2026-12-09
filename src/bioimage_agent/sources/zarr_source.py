"""Read local and HTTPS NGFF 0.4 images through Zarr v2 stores."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import zarr
from zarr.storage import FsspecStore, LocalStore

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ImageMetadata
from bioimage_agent.settings import Settings

from .array_source import ArrayLevel, ArraySource, level_info
from .http import HTTP, download_budget, remote_error
from .ngff import channels_from_attrs, parse_ngff, text
from .refs import ParsedRef, allowed_host, confine


class _ConfinedStore(LocalStore):
    def __init__(self, path: Path, data_root: Path) -> None:
        super().__init__(path, read_only=True)
        self._data_root = data_root

    async def get(self, key: str, prototype: Any = None, byte_range: Any = None) -> Any:
        try:
            confine(self.root / key, self._data_root)
        except BiaError as exc:
            if exc.code is ErrorCode.SOURCE_INVALID:
                return None
            raise
        return await super().get(key, prototype=prototype, byte_range=byte_range)


def open_zarr(
    ref: ParsedRef,
    location: Path | str,
    settings: Settings,
    *,
    details: dict[str, str] | None = None,
) -> ArraySource:
    host = allowed_host(location, settings) if isinstance(location, str) else None
    store = (
        _ConfinedStore(location, settings.resolved_data_root)
        if isinstance(location, Path)
        else FsspecStore(HTTP, path=location, read_only=True)
    )
    try:
        group = zarr.open_group(store=store, mode="r", zarr_format=2, use_consolidated=False)
        attrs = group.attrs.asdict()
        ngff = parse_ngff(attrs)
        levels = [ArrayLevel(group[path], ngff.axes) for path in ngff.paths]
        base = levels[0]
        omero = attrs.get("omero")
        descriptive = (details or {}, attrs, omero if isinstance(omero, dict) else {})

        def property_text(*keys: str) -> str | None:
            return next((value for source in descriptive for key in keys if (value := text(source.get(key)))), None)

        fallback_name = (
            location.name if isinstance(location, Path) else unquote(urlsplit(location).path.rsplit("/", 1)[1])
        )
        metadata = ImageMetadata(
            ref=ref.canonical,
            name=property_text("name") or ngff.name or fallback_name,
            source=ref.kind,
            format="ome-zarr",
            original_axes="".join(ngff.axes),
            size_t=base.size("t"),
            size_c=base.size("c"),
            size_z=base.size("z"),
            size_y=base.size("y"),
            size_x=base.size("x"),
            dtype=base.array.dtype.name,
            levels=level_info(levels),
            channels=channels_from_attrs(attrs, base.size("c"), integer_data=base.array.dtype.kind in "iu"),
            pixel_size=ngff.pixel_size,
            url=str(location),
            licence=property_text("licence", "license"),
            study=property_text("study"),
            organism=property_text("organism", "species"),
        )
    except Exception as exc:
        store.close()
        if isinstance(exc, BiaError):
            raise
        if host is not None:
            raise remote_error(host, exc) from None
        raise BiaError(ErrorCode.SOURCE_INVALID, "Invalid NGFF 0.4 image.", field="ref") from None
    return ArraySource(
        settings,
        metadata,
        levels,
        release=store.close,
        download_budget=download_budget if host is not None else None,
        translate_error=partial(remote_error, host) if host is not None else None,
    )
