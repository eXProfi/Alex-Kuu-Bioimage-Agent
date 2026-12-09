"""Instance label images on disk (OME-TIFF) and their content hash.

File contract (specification, "File exchange", instance labels for viewers):
one 2-D ``YX`` plane, ``uint16`` when the largest label fits, otherwise
``uint32``; 0 is background; ``PhysicalSizeX/Y`` in µm in the OME-XML when the
run has a pixel size; zlib compression. Files are byte-for-byte deterministic
for equal labels and pixel size (the OME UUID is derived from the content), so
re-running an identical segmentation also reproduces the artifact SHA-256.

:func:`labels_sha256` identifies label *content* independently of the file
container and is what ``bia reproduce`` compares. Hash labels in their storage
dtype (:func:`to_storage_dtype`) so an in-memory array and the array read back
from ``labels.ome.tif`` give the same digest.
"""

from __future__ import annotations

import hashlib
import math
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import tifffile

from .domain.errors import BiaError, ErrorCode
from .domain.types import PixelSize

UINT16_MAX = 65_535
UINT32_MAX = 4_294_967_295

# Sanity bound for label files read from disk (8192 × 8192 uint32 = 256 MiB).
# Analysed planes are limited to 4096 × 4096 by Settings, so stored runs stay far below it.
MAX_LABEL_PIXELS = 8192 * 8192

_UUID_NAMESPACE = uuid.UUID("5f0c6c1e-3a52-4f0b-9a63-2a8f3b0d6e11")

# Length units accepted in OME PhysicalSize*Unit, as the power of ten that converts them to µm.
# Converting by an exact power of ten (division for sub-µm units) keeps e.g. 650 nm == 0.65 µm exactly.
_UNIT_EXPONENT_TO_UM: dict[str, int] = {
    "µm": 0,  # MICRO SIGN, the OME default
    "μm": 0,  # GREEK SMALL LETTER MU
    "um": 0,
    "micron": 0,
    "micrometer": 0,
    "micrometre": 0,
    "nm": -3,
    "nanometer": -3,
    "Å": -4,
    "pm": -6,
    "mm": 3,
    "millimeter": 3,
    "cm": 4,
    "m": 6,
}


def _require_label_array(labels: Any, field: str = "labels") -> np.ndarray:
    if not isinstance(labels, np.ndarray) or labels.ndim != 2:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Labels must be a 2-D NumPy array.", field=field)
    if not np.issubdtype(labels.dtype, np.integer):
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT, f"Labels must have an integer dtype, not {labels.dtype}.", field=field
        )
    if labels.size and np.issubdtype(labels.dtype, np.signedinteger) and int(labels.min()) < 0:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Labels must be non-negative (0 = background).", field=field)
    return labels


def storage_dtype(labels: np.ndarray) -> np.dtype:
    """``uint16`` when the largest label is ≤ 65535, otherwise ``uint32``."""
    _require_label_array(labels)
    top = int(labels.max()) if labels.size else 0
    if top > UINT32_MAX:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Largest label {top} does not fit in uint32.", field="labels")
    return np.dtype(np.uint16) if top <= UINT16_MAX else np.dtype(np.uint32)


def to_storage_dtype(labels: np.ndarray) -> np.ndarray:
    """Return ``labels`` in the dtype :func:`write_labels` stores (no copy when already in it)."""
    return np.ascontiguousarray(labels, dtype=storage_dtype(labels))


def labels_sha256(labels: np.ndarray) -> str:
    """SHA-256 of label content: header ``"<dtype.str>;<h>,<w>;"`` then C-order little-endian bytes.

    Example header for a 256 × 256 ``uint16`` array: ``b"<u2;256,256;"``. Equal values in
    different dtypes hash differently; see the module note about :func:`to_storage_dtype`.
    """
    arr = _require_label_array(labels)
    little = np.ascontiguousarray(arr, dtype=arr.dtype.newbyteorder("<"))
    digest = hashlib.sha256()
    digest.update(f"{little.dtype.str};{','.join(str(n) for n in little.shape)};".encode("ascii"))
    digest.update(memoryview(little).cast("B"))
    return digest.hexdigest()


def write_labels(path: Path, labels: np.ndarray, pixel_size: PixelSize | None) -> None:
    """Write a 2-D label image as a zlib-compressed OME-TIFF (axes ``YX``)."""
    stored = to_storage_dtype(labels)
    metadata: dict[str, Any] = {
        "axes": "YX",
        "Name": "labels",
        "Creator": "bioimage-agent",
        "UUID": str(_content_uuid(stored, pixel_size)),
    }
    if pixel_size is not None:
        metadata.update(
            PhysicalSizeX=float(pixel_size.x),
            PhysicalSizeXUnit="µm",
            PhysicalSizeY=float(pixel_size.y),
            PhysicalSizeYUnit="µm",
        )
    tifffile.imwrite(
        Path(path),
        stored,
        ome=True,
        photometric="minisblack",
        compression="zlib",
        metadata=metadata,
    )


def read_labels(path: Path) -> tuple[np.ndarray, PixelSize | None]:
    """Read a 2-D label image (OME-TIFF or plain TIFF) and its OME pixel size, if any.

    Singleton axes are dropped. Failures raise ``SOURCE_INVALID`` (field ``labels``);
    a plane above :data:`MAX_LABEL_PIXELS` raises ``INPUT_TOO_LARGE``.
    """
    path = Path(path)
    try:
        with tifffile.TiffFile(path) as tif:
            if not tif.series:
                raise _invalid(path, "contains no image series")
            series = tif.series[0]
            shape = tuple(int(n) for n in series.shape if int(n) != 1)
            if len(shape) != 2:
                raise _invalid(path, f"is not a single 2-D plane (shape {tuple(series.shape)})")
            if not np.issubdtype(series.dtype, np.integer):
                raise _invalid(path, f"has non-integer dtype {series.dtype}")
            if shape[0] * shape[1] > MAX_LABEL_PIXELS:
                raise BiaError(
                    ErrorCode.INPUT_TOO_LARGE,
                    f"Label image {path.name} has {shape[1]} × {shape[0]} pixels, above the "
                    f"{MAX_LABEL_PIXELS} pixel limit.",
                    field="labels",
                )
            data = series.asarray().reshape(shape)
            pixel_size = _ome_pixel_size(tif.ome_metadata) if tif.is_ome else None
    except BiaError:
        raise
    except (OSError, ValueError, tifffile.TiffFileError) as exc:
        raise _invalid(path, f"cannot be read ({type(exc).__name__}: {exc})") from exc
    if np.issubdtype(data.dtype, np.signedinteger) and data.size and int(data.min()) < 0:
        raise _invalid(path, "contains negative labels")
    return np.ascontiguousarray(data), pixel_size


def _invalid(path: Path, reason: str) -> BiaError:
    return BiaError(ErrorCode.SOURCE_INVALID, f"Label image {path.name} {reason}.", field="labels")


def _content_uuid(stored: np.ndarray, pixel_size: PixelSize | None) -> uuid.UUID:
    size = "none" if pixel_size is None else f"{float(pixel_size.x)!r},{float(pixel_size.y)!r}"
    return uuid.uuid5(_UUID_NAMESPACE, f"{labels_sha256(stored)};{size}")


def _ome_pixel_size(ome_xml: str | None) -> PixelSize | None:
    """``PhysicalSizeX/Y`` of the first OME image in µm; ``None`` when absent or unusable."""
    if not ome_xml:
        return None
    try:
        ome = tifffile.xml2dict(ome_xml).get("OME", {})
    except Exception:  # malformed XML only means "no pixel size", never a failed read
        return None
    image = ome.get("Image")
    if isinstance(image, list):
        image = image[0] if image else None
    pixels = image.get("Pixels") if isinstance(image, dict) else None
    if not isinstance(pixels, dict):
        return None
    x = _to_um(pixels.get("PhysicalSizeX"), pixels.get("PhysicalSizeXUnit"))
    y = _to_um(pixels.get("PhysicalSizeY"), pixels.get("PhysicalSizeYUnit"))
    if x is None or y is None:
        return None
    return PixelSize(x=x, y=y)


def _to_um(value: object, unit: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    exponent = _UNIT_EXPONENT_TO_UM.get(str(unit).strip() if unit is not None else "µm")
    if exponent is None or not math.isfinite(number) or number <= 0:
        return None
    return number * 10**exponent if exponent >= 0 else number / 10 ** (-exponent)
