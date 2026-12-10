"""Baseline engine: Otsu threshold + distance-transform watershed.

Deterministic, CPU-only and free of model weights: the offline CI engine and the
quality floor the learned engines are compared with. Steps on the normalised
plane (percentiles mapped to [0, 1], not clipped):

1. clip a copy to [0, 1] and threshold it with Otsu's method;
2. fill holes, then drop connected components smaller than ``min_size_px``;
3. Euclidean distance transform of the foreground;
4. markers at local maxima of the distance map (``peak_local_max``) with
   ``min_distance = max(1, floor(d / 2))`` where ``d`` is ``diameter_px`` or 17 px
   (the Cellpose nuclei mean diameter) when it is null. Two touching nuclei of
   diameter ``d`` have distance peaks about ``d`` apart, so an exclusion radius of
   ``d / 2`` keeps both while merging the spurious peaks of one elongated nucleus.
   A component without a peak gets one marker at its distance maximum;
5. watershed on the negated distance map inside the foreground;
6. drop fragments smaller than ``min_size_px`` and relabel sequentially.
"""

from __future__ import annotations

import math

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken, ProgressFn, TileFn
from ..domain.types import EngineDescriptor, SegmentationOutput, SegmentationParams
from ._common import package_version, validate_plane

ENGINE_NAME = "baseline"
MODEL_ID = "otsu-watershed"
DEFAULT_DIAMETER_PX = 17.0

# 4-connectivity for components and watershed, so separate objects never touch only diagonally
# (equal to scipy.ndimage.generate_binary_structure(2, 1)).
_CONNECTIVITY = np.array([[False, True, False], [True, True, True], [False, True, False]])


def min_distance_for(diameter_px: float | None) -> int:
    """Marker exclusion radius in pixels for an expected object diameter (see module docstring)."""
    diameter = DEFAULT_DIAMETER_PX if diameter_px is None else float(diameter_px)
    return max(1, math.floor(diameter / 2.0))


class BaselineEngine:
    """Otsu + distance-transform watershed; implements ``SegmentationEngine``."""

    def __init__(self) -> None:
        self._version = (
            f"bioimage-agent {package_version('bioimage-agent')}, scikit-image {package_version('scikit-image')}"
        )

    @property
    def name(self) -> str:
        return ENGINE_NAME

    def describe(self) -> EngineDescriptor:
        return EngineDescriptor(
            name=ENGINE_NAME,
            version=self._version,
            models=[MODEL_ID],
            available=True,
            reason=None,
            weights_cached=None,
            devices=["cpu"],
            weights=None,
            licence="MIT",
        )

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
        tiles: TileFn | None = None,  # whole-plane algorithm: no tiles to report
    ) -> SegmentationOutput:
        plane = validate_plane(image)
        if params.model != MODEL_ID:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The baseline engine has one model, {MODEL_ID!r}; got {params.model!r}.",
                field="params.model",
            )
        cancel.raise_if_cancelled()
        progress(0.0)
        # SciPy and scikit-image load on first use: CLI commands that never segment start faster.
        from scipy import ndimage
        from skimage.feature import peak_local_max
        from skimage.filters import threshold_otsu
        from skimage.segmentation import relabel_sequential, watershed

        clipped = np.clip(plane, 0.0, 1.0)
        if float(clipped.max()) > float(clipped.min()):
            threshold = float(threshold_otsu(clipped))
            foreground = clipped > threshold
        else:  # a constant plane has no foreground
            threshold = float(clipped.min())
            foreground = np.zeros(plane.shape, dtype=bool)
        foreground = ndimage.binary_fill_holes(foreground)
        components, _ = ndimage.label(foreground, structure=_CONNECTIVITY)
        components = _drop_small(components, params.min_size_px)
        foreground = components > 0
        progress(0.3)
        cancel.raise_if_cancelled()

        min_distance = min_distance_for(params.diameter_px)
        distance = ndimage.distance_transform_edt(foreground)
        peaks = peak_local_max(distance, min_distance=min_distance, labels=components, exclude_border=False)
        markers = np.zeros(plane.shape, dtype=np.int32)
        markers[tuple(peaks.T)] = np.arange(1, len(peaks) + 1, dtype=np.int32)
        component_ids = np.unique(components[components > 0])
        unmarked = np.setdiff1d(component_ids, np.unique(components[markers > 0]))
        if unmarked.size:
            positions = ndimage.maximum_position(distance, components, unmarked)
            for offset, (y, x) in enumerate(positions, start=len(peaks) + 1):
                markers[y, x] = offset
        progress(0.6)
        cancel.raise_if_cancelled()

        labels = watershed(-distance, markers, connectivity=1, mask=foreground)
        labels = _drop_small(labels, params.min_size_px)
        labels, _, _ = relabel_sequential(labels)
        labels = labels.astype(np.uint32, copy=False)
        progress(1.0)

        return SegmentationOutput(
            labels=labels,
            engine_version=self._version,
            model_id=MODEL_ID,
            model_sha256=None,
            device="cpu",
            effective_params={
                "clip": [0.0, 1.0],
                "threshold_method": "otsu",
                "threshold": threshold,
                "fill_holes": True,
                "min_size_px": params.min_size_px,
                "diameter_px": DEFAULT_DIAMETER_PX if params.diameter_px is None else float(params.diameter_px),
                "diameter_source": "default" if params.diameter_px is None else "params",
                "min_distance_px": min_distance,
                "markers": int(markers.max()),
                "connectivity": 1,
            },
        )


def _drop_small(labels: np.ndarray, min_size: int) -> np.ndarray:
    """Zero every label with fewer than ``min_size`` pixels (labels must be compact integers)."""
    if min_size <= 1 or not labels.any():
        return labels
    counts = np.bincount(labels.ravel())
    small = counts < min_size
    small[0] = False
    if not small.any():
        return labels
    out = labels.copy()
    out[small[labels]] = 0
    return out
