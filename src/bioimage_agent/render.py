"""Deterministic image, segmentation label and review PNGs."""

from __future__ import annotations

import colorsys
from io import BytesIO
from math import ceil, isfinite

import numpy as np
from PIL import Image

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.ports import ImageSource
from bioimage_agent.domain.types import ChannelRender, LabelTileMode

TILE_SIZE = 256
__all__ = [
    "TILE_SIZE",
    "display_window",
    "label_color",
    "render_crop",
    "render_image_tile",
    "render_label_tile",
    "render_overlay",
    "render_plane",
]


def _integer(value: object) -> bool:
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool)


def _tile_axes(width: int, height: int, scale: int, tx: int, ty: int) -> tuple[np.ndarray, np.ndarray]:
    if not _integer(scale) or scale < 1 or int(scale) & (int(scale) - 1):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Scale must be a positive power of two.", field="scale")
    stride = TILE_SIZE * int(scale)

    def edges(index: int, extent: int, field: str) -> np.ndarray:
        if not _integer(index) or index < 0 or int(index) * stride >= extent:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Tile is outside the image extent.", field=field)
        start = int(index) * stride
        count = (min(stride, extent - start) + int(scale) - 1) // int(scale)
        return np.array([min(start + int(scale) * step, extent) for step in range(count + 1)], dtype=np.int64)

    return edges(tx, width, "tx"), edges(ty, height, "ty")


def _png(pixels: np.ndarray) -> bytes:
    with BytesIO() as output:
        Image.fromarray(pixels).save(output, format="PNG", compress_level=6)
        return output.getvalue()


def _area_axis(image: np.ndarray, edges: np.ndarray, axis: int) -> np.ndarray:
    """Integrate a piecewise-constant pixel signal at possibly fractional edges."""
    rows = np.moveaxis(image, axis, -1)
    if edges.size == rows.shape[-1] + 1 and np.array_equal(edges, np.arange(edges.size)):
        return image
    edges = np.clip(edges, 0, rows.shape[-1])
    indices = np.floor(edges).astype(np.intp)
    sums = np.empty((*rows.shape[:-1], rows.shape[-1] + 1), dtype=np.float64)
    sums[..., 0] = 0
    np.cumsum(rows, axis=-1, dtype=np.float64, out=sums[..., 1:])
    integrals = sums[..., indices] + (edges - indices) * rows[..., np.minimum(indices, rows.shape[-1] - 1)]
    return np.moveaxis(np.diff(integrals, axis=-1) / np.diff(edges), -1, axis)


def _area(image: np.ndarray, x_edges: np.ndarray, y_edges: np.ndarray) -> np.ndarray:
    return _area_axis(_area_axis(image, x_edges, 1), y_edges, 0)


def _gray(values: np.ndarray, low: float, high: float) -> np.ndarray:
    if not isfinite(low) or not isfinite(high) or high <= low:
        return np.zeros(values.shape, dtype=np.float32)
    with np.errstate(over="ignore", invalid="ignore"):
        unit = np.clip((values.astype(np.float64, copy=False) - low) / (high - low), 0.0, 1.0)
    return np.nan_to_num(unit, copy=False)


def _uint8(values: np.ndarray) -> np.ndarray:
    return np.rint(np.clip(values, 0, 1) * 255).astype(np.uint8)


def render_image_tile(
    source: ImageSource,
    *,
    t: int,
    z: int,
    scale: int,
    tx: int,
    ty: int,
    channels: list[ChannelRender],
) -> bytes:
    """Composite one tile from the finest matching pixel grid at the target scale."""
    metadata = source.metadata()
    x_edges, y_edges = _tile_axes(metadata.size_x, metadata.size_y, scale, tx, ty)
    level = max(
        (candidate for candidate in metadata.levels if candidate.downsample <= scale),
        key=lambda candidate: candidate.downsample,
    )
    x_local = x_edges * (level.size_x / metadata.size_x)
    y_local = y_edges * (level.size_y / metadata.size_y)
    x0, x1 = int(x_local[0]), min(level.size_x, ceil(x_local[-1]))
    y0, y1 = int(y_local[0]), min(level.size_y, ceil(y_local[-1]))
    tile = np.zeros((y_edges.size - 1, x_edges.size - 1, 3), dtype=np.float32)
    for channel in channels:
        plane = source.read_region(t, channel.index, z, level.level, y0, y1, x0, x1)
        # Average intensity before applying the display window.
        finite = (
            np.nan_to_num(plane, nan=channel.low, posinf=channel.high, neginf=channel.low)
            if (plane.dtype.kind == "f")
            else plane
        )
        values = _area(finite, x_local - x0, y_local - y0)
        rgb = np.array(tuple(bytes.fromhex(channel.color[1:])), dtype=np.float32) / 255
        tile += _gray(values, channel.low, channel.high)[..., None] * rgb
    return _png(_uint8(tile))


def label_color(label: int) -> tuple[int, int, int]:
    """Golden-ratio hue progression with integer phase for stable large label IDs."""
    if label <= 0:
        return (0, 0, 0)
    hue = ((int(label) * 0x9E3779B97F4A7C15) & ((1 << 64) - 1)) / (1 << 64)
    red, green, blue = colorsys.hsv_to_rgb(hue, 0.72, 0.96)
    return round(red * 255), round(green * 255), round(blue * 255)


def _check_labels(labels: np.ndarray) -> None:
    if labels.ndim != 2 or not labels.size or labels.dtype.kind not in "ui":
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Expected a non-empty 2-D integer label image.", field="labels")


def _paint(image: np.ndarray, labels: np.ndarray, mask: np.ndarray, alpha: int | None = None) -> None:
    """Colour selected values without allocating a dense table indexed by label ID."""
    if np.any(mask):
        unique, inverse = np.unique(labels[mask], return_inverse=True)
        palette = np.asarray([label_color(int(label)) for label in unique], dtype=np.uint8)
        image[..., :3][mask] = palette[inverse]
        if alpha is not None:
            image[..., 3][mask] = alpha


def _nearest(edges: np.ndarray, downsample: float, size: int) -> np.ndarray:
    centers = edges[:-1] + (edges[1:] - edges[:-1]) * 0.5
    return np.minimum(np.floor(centers / downsample).astype(np.intp), size - 1)


def render_label_tile(
    labels: np.ndarray,
    *,
    downsample: float,
    scale: int,
    tx: int,
    ty: int,
    mode: LabelTileMode,
    highlight: int | None,
) -> bytes:
    """Colour the nearest-neighbour label tile, with a one-pixel contour halo."""
    _check_labels(labels)
    if not isfinite(downsample) or downsample < 1:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Downsample must be finite and at least one.", field="downsample")
    if mode not in ("fill", "contour"):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Unknown label tile mode.", field="mode")
    height, width = (ceil(size * downsample) for size in labels.shape)
    x_edges, y_edges = _tile_axes(width, height, scale, tx, ty)

    def halo(edges: np.ndarray, extent: int) -> tuple[np.ndarray, slice]:
        left, right = edges[0] > 0, edges[-1] < extent
        padded = ([max(0, int(edges[0]) - int(scale))] if left else []) + edges.tolist()
        if right:
            padded.append(min(extent, int(edges[-1]) + int(scale)))
        return np.asarray(padded), slice(0 if left else 1, None if right else -1)

    x_halo, x_space = halo(x_edges, width)
    y_halo, y_space = halo(y_edges, height)
    padded = np.zeros((y_edges.size + 1, x_edges.size + 1), dtype=labels.dtype)
    padded[y_space, x_space] = labels[
        np.ix_(_nearest(y_halo, downsample, labels.shape[0]), _nearest(x_halo, downsample, labels.shape[1]))
    ]
    selected = padded[1:-1, 1:-1]
    tile = np.zeros((*selected.shape, 4), dtype=np.uint8)
    boundary = inner_boundaries(padded)[1:-1, 1:-1] if mode == "contour" or highlight is not None else None
    mask = (selected > 0) & boundary if mode == "contour" and boundary is not None else selected > 0
    _paint(tile, selected, mask, alpha=110 if mode == "fill" else 255)
    if highlight is not None and highlight > 0 and boundary is not None:
        focus = selected == highlight
        tile[focus] = (34, 211, 238, 140)
        tile[focus & boundary] = (255, 255, 255, 255)
    return _png(tile)


def render_overlay(
    plane: np.ndarray,
    labels: np.ndarray,
    *,
    low_pct: float = 1.0,
    high_pct: float = 99.8,
    max_side: int = 1024,
) -> bytes:
    """Render palette-coloured, output-pixel contours over a calibrated display window."""
    _check_labels(labels)
    if plane.ndim == 3 and plane.shape[0] and plane.shape[1:] == labels.shape:
        plane = plane[0]
    elif plane.ndim == 3 and plane.shape[-1] and plane.shape[:2] == labels.shape:
        plane = plane[..., 0]
    if plane.shape != labels.shape or plane.dtype.kind not in "buif":
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Plane and labels must share the same spatial shape.", field="plane")
    if not 0 <= low_pct < high_pct <= 100:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Expected 0 ≤ low < high ≤ 100.", field="percentiles")
    if not _integer(max_side) or max_side < 1:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Maximum side must be a positive integer.", field="max_side")

    finite = plane[np.isfinite(plane)]
    low, high = np.percentile(finite.astype(np.float64, copy=False), (low_pct, high_pct)) if finite.size else (0, 0)
    gray = _gray(plane, low, high)
    height, width = labels.shape
    longest = max(height, width)
    if longest > max_side:
        x_edges = np.linspace(0, width, max(1, round(width * max_side / longest)) + 1)
        y_edges = np.linspace(0, height, max(1, round(height * max_side / longest)) + 1)
        gray = _area(gray, x_edges, y_edges)
        labels = labels[np.ix_(_nearest(y_edges, 1, height), _nearest(x_edges, 1, width))]
    rgb = np.repeat(_uint8(gray)[..., None], 3, axis=-1)
    boundary = inner_boundaries(np.pad(labels, 1))[1:-1, 1:-1]
    _paint(rgb, labels, (labels > 0) & boundary)
    return _png(rgb)


def display_window(plane: np.ndarray, low_pct: float, high_pct: float) -> tuple[float, float]:
    """Percentile display window ``(low, high)`` of the finite plane values (``(0, 0)`` when none)."""
    if not 0 <= low_pct < high_pct <= 100:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Expected 0 ≤ low < high ≤ 100.", field="percentiles")
    finite = plane[np.isfinite(plane)]
    if not finite.size:
        return 0.0, 0.0
    low, high = np.percentile(finite.astype(np.float64, copy=False), (low_pct, high_pct))
    return float(low), float(high)


def render_plane(plane: np.ndarray, *, low_pct: float = 1.0, high_pct: float = 99.8) -> bytes:
    """8-bit grey PNG of a 2-D plane at full analysis resolution, percentile window ``low_pct``–``high_pct``."""
    if plane.ndim != 2 or plane.dtype.kind not in "buif":
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The plane must be a 2-D numeric array.", field="plane")
    low, high = display_window(plane, low_pct, high_pct)
    return _png(_uint8(_gray(plane, low, high)))


def render_crop(
    plane: np.ndarray,
    labels: np.ndarray,
    box: tuple[int, int, int, int],
    outline: list[int],
    *,
    window: tuple[float, float],
    size: int = 96,
    margin: int = 4,
) -> bytes:
    """Square PNG thumbnail of ``box`` = ``(min_x, min_y, max_x, max_y)`` (analysis pixels, max exclusive).

    The box grows by ``margin`` and to a square around its centre (clipped to the plane), is
    resampled to ``size`` px with nearest-neighbour labels, and shows the plane in grey with the
    contours of the ``outline`` labels in their palette colours and other labels in dim grey.
    """
    _check_labels(labels)
    if plane.shape != labels.shape:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Plane and labels must share the same spatial shape.", field="plane")
    height, width = labels.shape
    x0, y0, x1, y1 = (int(v) for v in box)
    side = max(x1 - x0, y1 - y0) + 2 * margin
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = max(1, min(side, width, height))
    left = int(min(max(round(cx - side / 2.0), 0), width - side))
    top = int(min(max(round(cy - side / 2.0), 0), height - side))
    picks = np.minimum((np.arange(size) * side / size).astype(np.int64), side - 1)
    rows, cols = top + picks, left + picks
    crop_labels = labels[np.ix_(rows, cols)]
    crop_plane = plane[np.ix_(rows, cols)]
    rgb = np.repeat(_uint8(_gray(crop_plane, *window))[..., None], 3, axis=-1)
    boundary = inner_boundaries(np.pad(crop_labels, 1))[1:-1, 1:-1]
    wanted = np.isin(crop_labels, np.asarray(outline, dtype=crop_labels.dtype))
    rgb[boundary & ~wanted] = (120, 128, 140)
    _paint(rgb, crop_labels, boundary & wanted)
    return _png(rgb)


def inner_boundaries(labels: np.ndarray) -> np.ndarray:
    """Labelled pixels with a 4-neighbour of a different label.

    Equals ``skimage.segmentation.find_boundaries(labels, connectivity=1,
    mode="inner")`` (whose grey morphology reflects at the array edge, so the
    edge itself is never a boundary) without importing scikit-image on the tile path.
    """
    edge = np.zeros(labels.shape, dtype=bool)
    vertical = labels[1:, :] != labels[:-1, :]
    edge[1:, :] |= vertical
    edge[:-1, :] |= vertical
    horizontal = labels[:, 1:] != labels[:, :-1]
    edge[:, 1:] |= horizontal
    edge[:, :-1] |= horizontal
    return edge & (labels != 0)
