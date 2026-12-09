"""Parse the image-level NGFF 0.4 multiscales and optional OMERO metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import isfinite
from urllib.parse import unquote

from bioimage_agent.domain.types import ChannelInfo, PixelSize

from .array_source import default_channel, micrometres


@dataclass(frozen=True, slots=True)
class NgffImage:
    axes: tuple[str, ...]
    paths: tuple[str, ...]
    pixel_size: PixelSize | None
    name: str | None


def text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_ngff(attrs: dict[str, object]) -> NgffImage:
    multiscales = attrs.get("multiscales")
    if not isinstance(multiscales, list) or not multiscales or not isinstance(multiscales[0], dict):
        raise ValueError("Missing NGFF multiscales.")
    multiscale = multiscales[0]
    if multiscale.get("version") != "0.4":
        raise ValueError("Expected NGFF 0.4 multiscales.")
    axes, datasets = multiscale.get("axes"), multiscale.get("datasets")
    if not isinstance(axes, list) or not isinstance(datasets, list) or not datasets:
        raise ValueError("Missing NGFF axes or datasets.")
    names: list[str] = []
    units: list[object] = []
    for axis in axes:
        name = text(axis.get("name")) if isinstance(axis, dict) else text(axis)
        if name is None:
            raise ValueError("Invalid NGFF axis.")
        names.append(name.lower())
        units.append(axis.get("unit") if isinstance(axis, dict) else None)
    paths: list[str] = []
    for dataset in datasets:
        path = dataset.get("path") if isinstance(dataset, dict) else None
        if (
            not isinstance(path, str)
            or re.search(r"[:\\?#\x00-\x1f]", unquote(path))
            or any(component in ("", ".", "..") for component in unquote(path).split("/"))
        ):
            raise ValueError("Invalid NGFF dataset path.")
        paths.append(path)
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate NGFF dataset paths.")

    scales = [1.0] * len(names)
    found_scale = False
    for transforms in (datasets[0].get("coordinateTransformations"), multiscale.get("coordinateTransformations")):
        if transforms is None:
            continue
        if not isinstance(transforms, list):
            raise ValueError("Invalid NGFF coordinate transformations.")
        for transform in transforms:
            if not isinstance(transform, dict):
                raise ValueError("Invalid NGFF coordinate transformation.")
            if transform.get("type") != "scale":
                continue
            scale = transform.get("scale")
            if (
                not isinstance(scale, list)
                or len(scale) != len(names)
                or any(
                    isinstance(item, bool) or not isinstance(item, (int, float)) or not isfinite(item) or item <= 0
                    for item in scale
                )
            ):
                raise ValueError("Invalid NGFF coordinate scale.")
            scales = [left * right for left, right in zip(scales, scale, strict=True)]
            found_scale = True

    calibrated = {name: micrometres(scale, unit) for name, scale, unit in zip(names, scales, units, strict=True)}
    x_size, y_size = calibrated.get("x"), calibrated.get("y")
    pixel_size = PixelSize(x=x_size, y=y_size, z=calibrated.get("z")) if found_scale and x_size and y_size else None
    omero = attrs.get("omero")
    name = text(multiscale.get("name")) or (text(omero.get("name")) if isinstance(omero, dict) else None)
    return NgffImage(tuple(names), tuple(paths), pixel_size, name or text(attrs.get("name")))


def channels_from_attrs(attrs: dict[str, object], count: int, *, integer_data: bool = False) -> list[ChannelInfo]:
    """Channel names, colours and display windows from ``omero``.

    For integer pixel data a window inside [0, 1] is a writer placeholder (the
    float-intensity convention), not a display range; it is ignored so the display
    falls back to percentiles of the plane.
    """
    omero = attrs.get("omero")
    entries = omero.get("channels") if isinstance(omero, dict) else None
    channels: list[ChannelInfo] = []
    for index in range(count):
        channel = default_channel(index, count)
        entry = entries[index] if isinstance(entries, list) and index < len(entries) else None
        if isinstance(entry, dict):
            color = entry.get("color")
            if isinstance(color, str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}", color):
                channel.color = "#" + color.lstrip("#").upper()
            channel.name = text(entry.get("label")) or text(entry.get("name")) or channel.name
            window = entry.get("window")
            if isinstance(window, dict):
                start, end = window.get("start"), window.get("end")
                numeric = isinstance(start, (int, float)) and isinstance(end, (int, float))
                placeholder = integer_data and numeric and end <= 1
                if numeric and not placeholder and isfinite(start) and isfinite(end) and start < end:
                    channel.window = (float(start), float(end))
        channels.append(channel)
    return channels
