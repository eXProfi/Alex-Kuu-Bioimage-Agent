"""Per-object measurements (``bia.measurements/1``) and their CSV form.

Column definitions (order and names are :data:`MEASUREMENT_COLUMNS`):

* ``*_px`` values are in analysis-plane pixels, the grid of ``labels.ome.tif``.
  Coordinates use pixel indices (the centre of the first pixel is 0), as in
  scikit-image and napari; ``bbox_max_*`` are exclusive (half-open box).
* ``*_um`` / ``*_um2`` values use the analysis pixel size and are NaN (an empty
  CSV field) when the run has no pixel size. ``area_um2`` is computed from the
  integer pixel count as ``area_px * x * y``, so it equals that product exactly.
  Lengths (perimeter, axis lengths) scale by ``sqrt(x * y)``, which is exact for
  square pixels; ``equivalent_diameter_um`` is ``sqrt(4 * area_um2 / pi)``.
* ``perimeter_px`` is scikit-image's ``perimeter`` (4-connected boundary
  estimate); ``circularity`` is ``4 * pi * area_px / perimeter_px**2`` and 0 when
  the perimeter is 0. It is not clipped, so very small objects can exceed 1.
* ``orientation_rad`` follows scikit-image: the angle in [-pi/2, pi/2] between
  the image row axis (y) and the major axis.
* Intensities are raw values of the plane given as ``intensity`` (not the
  normalised plane); ``integrated_intensity`` is their sum over the object.
* ``touches_border`` is 1 when any object pixel lies on the outermost row or column.

Integer columns (``label``, ``area_px``, ``bbox_*``, ``touches_border``) are
``int64``; every other column is ``float64``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .domain.errors import BiaError, ErrorCode
from .domain.types import MEASUREMENT_COLUMNS, PixelSize

INTEGER_COLUMNS: frozenset[str] = frozenset(
    {"label", "area_px", "bbox_min_x_px", "bbox_min_y_px", "bbox_max_x_px", "bbox_max_y_px", "touches_border"}
)
UNIT_COLUMNS: tuple[str, ...] = tuple(c for c in MEASUREMENT_COLUMNS if c.endswith(("_um", "_um2")))
COLUMN_DTYPES: dict[str, str] = {c: ("int64" if c in INTEGER_COLUMNS else "float64") for c in MEASUREMENT_COLUMNS}

_MAX_LABEL = 4_294_967_295  # uint32, the widest label dtype written to labels.ome.tif

_REGIONPROPS = (
    "label",
    "centroid",
    "perimeter",
    "axis_major_length",
    "axis_minor_length",
    "eccentricity",
    "solidity",
    "orientation",
    "bbox",
    "intensity_mean",
    "intensity_min",
    "intensity_max",
)


def empty_table() -> pd.DataFrame:
    """A zero-row table with the measurement columns and dtypes."""
    return pd.DataFrame({c: pd.Series([], dtype=COLUMN_DTYPES[c]) for c in MEASUREMENT_COLUMNS})


def measure(labels: np.ndarray, intensity: np.ndarray, pixel_size: PixelSize | None) -> pd.DataFrame:
    """Measure every labelled object; rows are ordered by label."""
    labels, intensity = _validate(labels, intensity)
    if not labels.any():
        return empty_table()

    labels, original_ids = _compact(labels)
    from skimage.measure import regionprops_table  # loaded on first measurement, not at CLI start

    props = regionprops_table(labels, intensity_image=intensity, properties=_REGIONPROPS)
    compact_ids = props["label"].astype(np.int64)
    flat = labels.ravel().astype(np.intp, copy=False)
    area_px = np.bincount(flat)[compact_ids].astype(np.int64)
    integrated = np.bincount(flat, weights=intensity.ravel().astype(np.float64, copy=False))[compact_ids]
    label_ids = compact_ids if original_ids is None else original_ids[compact_ids].astype(np.int64)

    perimeter = props["perimeter"].astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        circularity = np.where(perimeter > 0, 4.0 * math.pi * area_px / np.square(perimeter), 0.0)

    min_y = props["bbox-0"].astype(np.int64)
    min_x = props["bbox-1"].astype(np.int64)
    max_y = props["bbox-2"].astype(np.int64)
    max_x = props["bbox-3"].astype(np.int64)
    height, width = labels.shape
    touches = ((min_y == 0) | (min_x == 0) | (max_y == height) | (max_x == width)).astype(np.int64)

    centroid_x = props["centroid-1"].astype(np.float64)
    centroid_y = props["centroid-0"].astype(np.float64)
    major = props["axis_major_length"].astype(np.float64)
    minor = props["axis_minor_length"].astype(np.float64)
    equivalent_diameter = np.sqrt(4.0 * area_px / math.pi)

    if pixel_size is None:
        centroid_x_um, centroid_y_um, area_um2, perimeter_um, equivalent_diameter_um, major_um, minor_um = (
            np.full(label_ids.shape, np.nan) for _ in range(7)
        )
    else:
        px_x, px_y = float(pixel_size.x), float(pixel_size.y)
        length = math.sqrt(px_x * px_y)
        centroid_x_um = centroid_x * px_x
        centroid_y_um = centroid_y * px_y
        area_um2 = area_px.astype(np.float64) * px_x * px_y
        perimeter_um = perimeter * length
        equivalent_diameter_um = np.sqrt(4.0 * area_um2 / math.pi)
        major_um = major * length
        minor_um = minor * length

    columns = {
        "label": label_ids,
        "centroid_x_px": centroid_x,
        "centroid_y_px": centroid_y,
        "centroid_x_um": centroid_x_um,
        "centroid_y_um": centroid_y_um,
        "area_px": area_px,
        "area_um2": area_um2,
        "perimeter_px": perimeter,
        "perimeter_um": perimeter_um,
        "equivalent_diameter_px": equivalent_diameter,
        "equivalent_diameter_um": equivalent_diameter_um,
        "major_axis_px": major,
        "minor_axis_px": minor,
        "major_axis_um": major_um,
        "minor_axis_um": minor_um,
        "eccentricity": props["eccentricity"],
        "solidity": props["solidity"],
        "circularity": circularity,
        "orientation_rad": props["orientation"],
        "bbox_min_x_px": min_x,
        "bbox_min_y_px": min_y,
        "bbox_max_x_px": max_x,
        "bbox_max_y_px": max_y,
        "mean_intensity": props["intensity_mean"],
        "min_intensity": props["intensity_min"],
        "max_intensity": props["intensity_max"],
        "integrated_intensity": integrated,
        "touches_border": touches,
    }
    return pd.DataFrame({c: np.asarray(columns[c]).astype(COLUMN_DTYPES[c], copy=False) for c in MEASUREMENT_COLUMNS})


def write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write a measurement table: UTF-8, comma, header, dot decimal, NaN as an empty field.

    Floats are written in their shortest round-trip form, so :func:`read_csv`
    returns exactly the values that were measured.
    """
    if tuple(df.columns) != MEASUREMENT_COLUMNS:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "The table does not have the bia.measurements/1 columns in order.",
            field="table",
        )
    df.to_csv(Path(path), index=False, encoding="utf-8", sep=",", decimal=".", na_rep="", lineterminator="\n")


def read_csv(path: Path) -> pd.DataFrame:
    """Read a table written by :func:`write_csv` back with the measurement dtypes."""
    path = Path(path)
    try:
        df = pd.read_csv(
            path,
            sep=",",
            encoding="utf-8",
            dtype=COLUMN_DTYPES,
            keep_default_na=False,
            na_values={c: [""] for c in MEASUREMENT_COLUMNS if c not in INTEGER_COLUMNS},
        )
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise BiaError(
            ErrorCode.INTERNAL, f"Measurement table {path.name} cannot be read: {exc}", field="measurements"
        ) from exc
    if tuple(df.columns) != MEASUREMENT_COLUMNS:
        raise BiaError(
            ErrorCode.INTERNAL,
            f"Measurement table {path.name} does not have the bia.measurements/1 columns.",
            field="measurements",
        )
    return df


def _validate(labels: np.ndarray, intensity: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(labels, np.ndarray) or labels.ndim != 2 or not np.issubdtype(labels.dtype, np.integer):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Labels must be a 2-D integer array.", field="labels")
    if not isinstance(intensity, np.ndarray) or intensity.shape != labels.shape:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "The intensity plane must be an array with the same shape as the labels.",
            field="intensity",
        )
    if not (np.issubdtype(intensity.dtype, np.integer) or np.issubdtype(intensity.dtype, np.floating)):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The intensity plane must be numeric.", field="intensity")
    if labels.size and np.issubdtype(labels.dtype, np.signedinteger) and int(labels.min()) < 0:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Labels must be non-negative (0 = background).", field="labels")
    if labels.size and int(labels.max()) > _MAX_LABEL:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Labels must not exceed {_MAX_LABEL}.", field="labels")
    return np.ascontiguousarray(labels), np.ascontiguousarray(intensity)


def _compact(labels: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Renumber very large label values to 1..N so per-label buffers stay O(pixels).

    Returns the compact labels and the original value of each compact label
    (index 0 is background), or ``None`` when the labels are already compact enough.
    """
    if int(labels.max()) <= labels.size:
        return labels, None
    ids, inverse = np.unique(labels, return_inverse=True)
    if ids[0] != 0:
        ids = np.concatenate(([0], ids))
        inverse = inverse + 1
    return inverse.reshape(labels.shape).astype(np.uint32), ids
