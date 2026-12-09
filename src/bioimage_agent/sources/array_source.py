"""Shared axis, validation and chunk traversal for image readers."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from itertools import product
from math import isfinite, prod
from threading import RLock
from typing import Literal, Protocol

import numpy as np

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ChannelInfo, ImageMetadata, LevelInfo
from bioimage_agent.settings import Settings

from .cache import DECODED

PALETTE = ("#22D3EE", "#FF3EA5", "#FFB020", "#8B5CF6", "#22C55E")
AXES = frozenset("tczyx")
UNIT_FACTORS = dict.fromkeys(("µm", "um", "micrometer", "micrometre"), 1.0) | {
    "nm": 0.001,
    "nanometer": 0.001,
    "nanometre": 0.001,
    "mm": 1000.0,
    "millimeter": 1000.0,
    "millimetre": 1000.0,
    "m": 1e6,
    "meter": 1e6,
    "metre": 1e6,
}


def micrometres(value: object, unit: object) -> float | None:
    if not isinstance(value, (str, int, float)) or not isinstance(unit, str):
        return None
    factor = UNIT_FACTORS.get(unit.strip().lower().replace("μ", "µ"))
    if factor is None:
        return None
    try:
        size = float(value) * factor
    except (ValueError, OverflowError):
        return None
    return size if isfinite(size) and size > 0 else None


def default_channel(index: int, count: int) -> ChannelInfo:
    return ChannelInfo(index=index, name=f"C{index}", color="#FFFFFF" if count == 1 else PALETTE[index % len(PALETTE)])


class ChunkArray(Protocol):
    @property
    def shape(self) -> tuple[int, ...]: ...
    @property
    def chunks(self) -> tuple[int, ...]: ...
    @property
    def dtype(self) -> np.dtype: ...
    def __getitem__(self, selection: tuple[slice, ...]) -> np.ndarray: ...


class ArrayLevel:
    def __init__(self, array: ChunkArray, axes: Sequence[str]) -> None:
        self.array = array
        self.axes = tuple(axes)
        if (
            len(self.axes) != len(array.shape)
            or any(self.axes.count(axis) > 1 for axis in AXES)
            or not {"y", "x"}.issubset(self.axes)
            or any(axis not in AXES and size != 1 for axis, size in zip(self.axes, array.shape, strict=True))
            or any(size < 1 for size in array.shape)
            or array.dtype.kind not in "buif"
        ):
            raise ValueError("Unsupported image axes, shape or dtype.")
        self.sizes = dict(zip(self.axes, array.shape, strict=True))

    def size(self, axis: str) -> int:
        return self.sizes.get(axis, 1)


def level_info(levels: Sequence[ArrayLevel]) -> list[LevelInfo]:
    base = levels[0]
    for level in levels:
        if any(level.size(axis) != base.size(axis) for axis in "tcz") or any(
            level.size(axis) > base.size(axis) for axis in "yx"
        ):
            raise ValueError("Inconsistent pyramid level shapes.")
    return [
        LevelInfo(
            level=index,
            size_x=level.size("x"),
            size_y=level.size("y"),
            size_z=level.size("z"),
            downsample=base.size("x") / level.size("x"),
        )
        for index, level in enumerate(levels)
    ]


def _index(value: int, size: int, axis: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or not 0 <= value < size:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Expected an index from 0 to {size - 1}.", field=f"plane.{axis}")


class ArraySource:
    def __init__(
        self,
        settings: Settings,
        metadata: ImageMetadata,
        levels: Sequence[ArrayLevel],
        *,
        release: Callable[[], None] = lambda: None,
        download_budget: Callable[[int], AbstractContextManager[None]] | None = None,
        translate_error: Callable[[Exception], BiaError] | None = None,
    ) -> None:
        self._settings = settings
        self._metadata = metadata
        self._levels = tuple(levels)
        self._release = release
        self._download_budget = download_budget
        self._translate_error = translate_error
        self._cache_id = object()
        self._lock = RLock()
        self._closed = False

    @property
    def ref(self) -> str:
        return self._metadata.ref

    def metadata(self) -> ImageMetadata:
        return self._metadata.model_copy(deep=True)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._release()

    def _level(self, t: int, c: int, z: int | Literal["max"], level: int) -> ArrayLevel:
        if self._closed:
            raise BiaError(ErrorCode.SOURCE_INVALID, "The image source is closed.", field="ref")
        _index(level, len(self._levels), "level")
        layout = self._levels[level]
        _index(t, layout.size("t"), "t")
        _index(c, layout.size("c"), "c")
        if z != "max":
            _index(z, layout.size("z"), "z")
        return layout

    def _fits(self, layout: ArrayLevel) -> bool:
        height, width = layout.size("y"), layout.size("x")
        return (
            max(height, width) <= self._settings.max_plane_side and height * width * 4 <= self._settings.max_plane_bytes
        )

    def read_plane(self, t: int, c: int, z: int | Literal["max"], level: int) -> np.ndarray:
        with self._lock:
            layout = self._level(t, c, z, level)
            if not self._fits(layout):
                first = next((index for index, candidate in enumerate(self._levels) if self._fits(candidate)), None)
                recovery = f"Use level {first}." if first is not None else "No pyramid level fits; read regions."
                raise BiaError(
                    ErrorCode.INPUT_TOO_LARGE,
                    "The requested plane exceeds the size limit.",
                    field="plane.level",
                    recovery=recovery,
                )
            return self._read(layout, level, t, c, z, 0, layout.size("y"), 0, layout.size("x"))

    def read_region(self, t: int, c: int, z: int, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        with self._lock:
            layout = self._level(t, c, z, level)
            _index(z, layout.size("z"), "z")
            if any(isinstance(value, bool) or not isinstance(value, (int, np.integer)) for value in (y0, y1, x0, x1)):
                raise BiaError(ErrorCode.INVALID_ARGUMENT, "Region coordinates must be integers.", field="region")
            y0, y1 = max(0, y0), min(layout.size("y"), y1)
            x0, x1 = max(0, x0), min(layout.size("x"), x1)
            if y0 >= y1 or x0 >= x1:
                raise BiaError(ErrorCode.INVALID_ARGUMENT, "Region is empty or inverted.", field="region")
            return self._read(layout, level, t, c, z, y0, y1, x0, x1)

    def _read(
        self,
        layout: ArrayLevel,
        level: int,
        t: int,
        c: int,
        z: int | Literal["max"],
        y0: int,
        y1: int,
        x0: int,
        x1: int,
    ) -> np.ndarray:
        array = layout.array
        bounds = {
            "t": (t, t + 1),
            "c": (c, c + 1),
            "y": (y0, y1),
            "x": (x0, x1),
            "z": (0, layout.size("z")) if z == "max" else (z, z + 1),
        }
        spans = [bounds.get(axis, (0, 1)) for axis in layout.axes]
        grid = [
            range(start // chunk, (end - 1) // chunk + 1)
            for (start, end), chunk in zip(spans, array.chunks, strict=True)
        ]
        limit = self._settings.max_download_bytes
        if self._download_budget is not None:
            estimate = prod(map(len, grid)) * prod(array.chunks) * array.dtype.itemsize
            if estimate > limit:
                raise BiaError(
                    ErrorCode.INPUT_TOO_LARGE,
                    "The requested chunks exceed the remote download budget.",
                    field="plane.level",
                    recovery="Use a coarser pyramid level or a smaller region.",
                )

        height_axis, width_axis = layout.axes.index("y"), layout.axes.index("x")
        depth_axis = layout.axes.index("z") if "z" in layout.axes else None
        output = np.empty((y1 - y0, x1 - x0), dtype=array.dtype)
        try:
            with self._download_budget(limit) if self._download_budget is not None else nullcontext():
                for address in product(*grid):
                    key = (self._cache_id, level, address)
                    starts = [index * chunk for index, chunk in zip(address, array.chunks, strict=True)]
                    ends = [
                        min(start + chunk, size)
                        for start, chunk, size in zip(starts, array.chunks, array.shape, strict=True)
                    ]
                    decoded = DECODED.get(key)
                    if decoded is None:
                        decoded = array[tuple(slice(start, end) for start, end in zip(starts, ends, strict=True))]
                        DECODED.put(key, decoded)
                    lo = [max(start, span[0]) for start, span in zip(starts, spans, strict=True)]
                    hi = [min(end, span[1]) for end, span in zip(ends, spans, strict=True)]
                    pixels = decoded[
                        tuple(slice(a - start, b - start) for a, b, start in zip(lo, hi, starts, strict=True))
                    ]
                    pixels = np.moveaxis(pixels, (height_axis, width_axis), (-2, -1))
                    pixels = pixels.reshape((-1, pixels.shape[-2], pixels.shape[-1]))
                    target = output[
                        lo[height_axis] - y0 : hi[height_axis] - y0, lo[width_axis] - x0 : hi[width_axis] - x0
                    ]
                    if z != "max" or depth_axis is None:
                        target[:] = pixels[0]
                    elif address[depth_axis] == 0:
                        target[:] = pixels.max(axis=0)
                    else:
                        np.maximum(target, pixels.max(axis=0), out=target)
        except BiaError:
            raise
        except Exception as exc:
            if self._translate_error is not None:
                raise self._translate_error(exc) from None
            raise BiaError(ErrorCode.SOURCE_INVALID, "Image pixels could not be decoded.", field="ref") from None
        return output
