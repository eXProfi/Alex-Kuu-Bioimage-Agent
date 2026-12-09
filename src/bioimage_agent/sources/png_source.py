"""Metadata-only PNG opening with lazy pixel decoding through Pillow."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ImageMetadata
from bioimage_agent.settings import Settings

from .array_source import ArrayLevel, ArraySource, default_channel, level_info


class _PngArray:
    def __init__(self, path: Path, mode: str, width: int, height: int) -> None:
        self._path = path
        self._mode = mode
        count = len(mode) if mode in {"RGB", "RGBA", "LA"} else 1
        self.shape = (height, width, count) if count > 1 else (height, width)
        self.chunks = self.shape  # PNG uses a single compressed stream.
        self.dtype = np.dtype("uint16" if mode == "I;16" else "uint8")

    def __getitem__(self, selection: tuple[slice, ...]) -> np.ndarray:
        with Image.open(self._path, formats=["PNG"]) as image:
            if image.mode != self._mode:
                image = image.convert(self._mode)
            return np.asarray(image, dtype=self.dtype)[selection]


def open_png(path: Path, ref: str, settings: Settings) -> ArraySource:
    try:
        with Image.open(path, formats=["PNG"]) as image:
            mode = image.mode
            if mode == "1":
                mode = "L"
            elif mode in {"I", "I;16", "I;16B", "I;16L"}:
                mode = "I;16"
            elif mode not in {"L", "LA", "RGB", "RGBA"}:
                mode = "RGBA" if "transparency" in image.info else "RGB"
            array = _PngArray(path, mode, *image.size)
        axes = "yxc" if len(array.shape) == 3 else "yx"
        base = ArrayLevel(array, axes)
        metadata = ImageMetadata(
            ref=ref,
            name=path.name,
            source="file",
            format="png",
            original_axes=axes,
            size_t=1,
            size_c=base.size("c"),
            size_z=1,
            size_y=base.size("y"),
            size_x=base.size("x"),
            dtype=array.dtype.name,
            levels=level_info([base]),
            url=str(path),
            channels=[default_channel(index, base.size("c")) for index in range(base.size("c"))],
        )
    except (OSError, ValueError, Image.DecompressionBombError):
        raise BiaError(ErrorCode.SOURCE_INVALID, "Invalid or unsupported PNG image.", field="ref") from None
    return ArraySource(settings, metadata, [base])
