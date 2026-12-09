"""TIFF series zero, with bounded strip/tile reads and OME calibration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import tifffile
import zarr

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ImageMetadata, PixelSize
from bioimage_agent.settings import Settings

from .array_source import ArrayLevel, ArraySource, default_channel, level_info, micrometres
from .ngff import text


def _first(value: Any) -> dict[str, Any]:
    if isinstance(value, list) and value:
        value = value[0]
    return value if isinstance(value, dict) else {}


def _ome_image(xml: str | None) -> dict[str, Any]:
    if not xml or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        return {}
    return _first(tifffile.xml2dict(xml).get("OME", {}).get("Image"))


def _axes(series: tifffile.TiffPageSeries) -> str:
    axes = series.axes.lower()
    if "s" in axes and ("c" not in axes or series.shape[axes.index("c")] == 1):
        axes = axes.replace("c", "_").replace("s", "c")
    if "z" not in axes:
        # Plain multipage TIFF often marks its page axis Q or I instead of Z.
        for axis in ("q", "i"):
            if axes.count(axis) == 1:
                axes = axes.replace(axis, "z")
                break
    return axes


def open_tiff(path: Path, ref: str, settings: Settings) -> ArraySource:
    tiff: tifffile.TiffFile | None = None
    stores: list[zarr.abc.store.Store] = []

    def close() -> None:
        try:
            for store in stores:
                store.close()
        finally:
            if tiff is not None:
                tiff.close()

    try:
        tiff = tifffile.TiffFile(path, _multifile=False)
        series = tiff.series[0]
        levels: list[ArrayLevel] = []
        for index, pyramid_level in enumerate(series.levels):
            store = series.aszarr(level=index)
            stores.append(store)
            levels.append(ArrayLevel(zarr.open_array(store=store, mode="r"), _axes(pyramid_level)))
        base = levels[0]
        image = _ome_image(tiff.ome_metadata)
        pixels = _first(image.get("Pixels"))
        sizes = {
            axis: micrometres(pixels.get(f"PhysicalSize{axis}"), pixels.get(f"PhysicalSize{axis}Unit", "µm"))
            for axis in "XYZ"
        }
        pixel_size = PixelSize(x=sizes["X"], y=sizes["Y"], z=sizes["Z"]) if sizes["X"] and sizes["Y"] else None
        entries = pixels.get("Channel", [])
        entries = entries if isinstance(entries, list) else [entries]
        channels = [default_channel(index, base.size("c")) for index in range(base.size("c"))]
        for channel, entry in zip(channels, entries, strict=False):
            if isinstance(entry, dict):
                channel.name = text(entry.get("Name")) or channel.name
        metadata = ImageMetadata(
            ref=ref,
            name=text(image.get("Name")) or path.name,
            source="file",
            format="ome-tiff" if tiff.is_ome else "tiff",
            original_axes=series.axes.lower(),
            size_t=base.size("t"),
            size_c=base.size("c"),
            size_z=base.size("z"),
            size_y=base.size("y"),
            size_x=base.size("x"),
            dtype=base.array.dtype.name,
            levels=level_info(levels),
            channels=channels,
            pixel_size=pixel_size,
            url=str(path),
        )
    except Exception:
        close()
        raise BiaError(ErrorCode.SOURCE_INVALID, "Invalid or unsupported TIFF image.", field="ref") from None
    return ArraySource(settings, metadata, levels, release=close)
