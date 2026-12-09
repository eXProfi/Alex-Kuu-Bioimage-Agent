"""Ports: the narrow interfaces the App composes. Implementations live in
``sources``, ``engines`` and ``store``; interfaces (api, mcp_server, cli) never
import those implementations directly, only the App.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Literal, Protocol, runtime_checkable

import numpy as np

from .errors import BiaError, ErrorCode
from .types import EngineDescriptor, ImageMetadata, SegmentationOutput, SegmentationParams

ProgressFn = Callable[[float], None]
"""Reports progress of the current stage as a fraction in [0, 1]."""


class CancelToken:
    """Cooperative cancellation flag checked at stage boundaries."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise BiaError(ErrorCode.CANCELLED, "The job was cancelled.")


@runtime_checkable
class ImageSource(Protocol):
    """Read-only access to one image. Arrays use the 5-D (t, c, z, y, x) convention.

    Implementations enforce the size limits from Settings and raise BiaError with
    INPUT_TOO_LARGE, SOURCE_UNREACHABLE or SOURCE_INVALID. They are safe to call
    from several threads (viewer tiles and the compute worker read concurrently).
    """

    @property
    def ref(self) -> str: ...

    def metadata(self) -> ImageMetadata: ...

    def read_plane(self, t: int, c: int, z: int | Literal["max"], level: int) -> np.ndarray:
        """Return one 2-D (y, x) plane at a pyramid level in its native dtype."""
        ...

    def read_region(self, t: int, c: int, z: int, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        """Return a 2-D window [y0:y1, x0:x1] (level coordinates, clipped to bounds)."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class SegmentationEngine(Protocol):
    """Instance segmentation of one normalised 2-D plane.

    ``image`` is float32 scaled so that the configured percentiles map to [0, 1];
    values outside that range are kept, not clipped. Engines must be deterministic
    for equal inputs, parameters and device. They may only be called from the
    single compute worker thread, which owns model instances.
    """

    @property
    def name(self) -> str: ...

    def describe(self) -> EngineDescriptor: ...

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
    ) -> SegmentationOutput: ...
