"""Helpers shared by the engines: input validation and package versions."""

from __future__ import annotations

from importlib import metadata

import numpy as np

from ..domain.errors import BiaError, ErrorCode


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
