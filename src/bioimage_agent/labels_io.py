"""Instance label images on disk (OME-TIFF) and their content hash.

File contract (specification, "File exchange", instance labels for viewers):
one 2-D ``YX`` plane, ``uint16`` when the largest label fits, otherwise
``uint32``; 0 is background; ``PhysicalSizeX/Y`` in µm in the OME-XML when the
run has a pixel size; zlib compression. Files are byte-for-byte deterministic
for equal labels and pixel size (the OME UUID is derived from the content), so
re-running an identical segmentation also reproduces the artifact SHA-256.

:func:`read_label_file` reads an edited label image handed back by a viewer
(OME-TIFF, TIFF, PNG or NumPy ``.npy``; specification "File exchange", edited
labels back into the Studio). :func:`write_ome_zarr` writes the analysed plane
with its labels as an NGFF 0.4 image whose ``labels/`` group (image-label)
napari-ome-zarr and ome-zarr-py open together with the image.

:func:`labels_sha256` identifies label *content* independently of the file
container and is what ``bia reproduce`` compares. Hash labels in their storage
dtype (:func:`to_storage_dtype`) so an in-memory array and the array read back
from ``labels.ome.tif`` give the same digest.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import tifffile

from .domain.errors import BiaError, ErrorCode
from .domain.types import LabelFileFormat, PixelSize

UINT16_MAX = 65_535
UINT32_MAX = 4_294_967_295

# Sanity bound for label files read from disk (8192 × 8192 uint32 = 256 MiB).
# Analysed planes are limited to 4096 × 4096 by Settings, so stored runs stay far below it.
MAX_LABEL_PIXELS = 8192 * 8192

# Recovery for edited label files a client uploads (field ``file``).
LABEL_FILE_RECOVERY = (
    "Save the edited labels layer as an integer OME-TIFF/TIFF, 8- or 16-bit greyscale PNG or .npy "
    "holding one 2-D plane of the run's size."
)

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
    return _read_tiff(path, _Check(path.name, "labels"))


@dataclass(frozen=True)
class _Check:
    """Who is read (file name), which request field errors name, and the shape required, if any."""

    name: str
    field: str
    expected: tuple[int, int] | None = None

    def invalid(self, reason: str) -> BiaError:
        return BiaError(
            ErrorCode.SOURCE_INVALID,
            f"Label image {self.name} {reason}.",
            field=self.field,
            recovery=LABEL_FILE_RECOVERY if self.field == "file" else None,
        )

    def plane(self, shape: tuple[int, ...]) -> tuple[int, int]:
        """The 2-D shape left after dropping singleton axes, checked from the header before any decoding.

        ``SOURCE_INVALID`` when it is not one plane, ``INPUT_TOO_LARGE`` above
        :data:`MAX_LABEL_PIXELS`, ``INVALID_ARGUMENT`` when it differs from ``expected``.
        """
        plane = tuple(int(n) for n in shape if int(n) != 1)
        if len(plane) != 2:
            raise self.invalid(f"is not a single 2-D plane (shape {tuple(int(n) for n in shape)})")
        if plane[0] * plane[1] > MAX_LABEL_PIXELS:
            raise BiaError(
                ErrorCode.INPUT_TOO_LARGE,
                f"Label image {self.name} has {plane[1]} × {plane[0]} pixels, "
                f"above the {MAX_LABEL_PIXELS} pixel limit.",
                field=self.field,
                recovery=LABEL_FILE_RECOVERY if self.field == "file" else None,
            )
        if self.expected is not None and plane != self.expected:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Label image {self.name} is {plane[1]} × {plane[0]} px; the run analysed a "
                f"{self.expected[1]} × {self.expected[0]} px plane.",
                field=self.field,
                recovery="Save the edited labels layer of this run at its original size (bia view opens it).",
            )
        return plane[0], plane[1]


def _read_tiff(source: Path | io.BytesIO, check: _Check) -> tuple[np.ndarray, PixelSize | None]:
    try:
        with tifffile.TiffFile(source) as tif:
            if not tif.series:
                raise check.invalid("contains no image series")
            series = tif.series[0]
            shape = check.plane(series.shape)
            if series.dtype.kind not in "biu":  # bool: 1-bit masks (tifffile, Fiji, scikit-image)
                raise check.invalid(f"has non-integer dtype {series.dtype}")
            data = series.asarray().reshape(shape)
            pixel_size = _ome_pixel_size(tif.ome_metadata) if tif.is_ome else None
    except BiaError:
        raise
    except (OSError, ValueError, tifffile.TiffFileError) as exc:
        raise check.invalid(f"cannot be read ({type(exc).__name__}: {exc})") from exc
    if data.dtype.kind == "b":
        data = data.astype(np.uint8)
    if np.issubdtype(data.dtype, np.signedinteger) and data.size and int(data.min()) < 0:
        raise check.invalid("contains negative labels")
    return np.ascontiguousarray(data), pixel_size


# --------------------------------------------------------------------------- edited label files


LABEL_FILE_SUFFIXES: dict[str, LabelFileFormat] = {
    ".ome.tif": "ome-tiff",
    ".ome.tiff": "ome-tiff",
    ".tif": "tiff",
    ".tiff": "tiff",
    ".png": "png",
    ".npy": "npy",
}


def base_name(file_name: str) -> str:
    """Last component of a file name given with ``/`` or ``\\`` separators (uploads name client paths)."""
    return re.split(r"[\\/]", file_name.strip())[-1]


def label_file_format(file_name: str) -> LabelFileFormat:
    """Format of an edited label file from its name; ``INVALID_ARGUMENT`` for other suffixes."""
    lower = base_name(file_name).lower()
    for suffix, fmt in LABEL_FILE_SUFFIXES.items():  # ``.ome.tif`` is tested before ``.tif``
        if lower.endswith(suffix):
            return fmt
    raise BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"{base_name(file_name) or 'The file'} is not a supported label file.",
        field="file",
        recovery="Save the labels as OME-TIFF (.ome.tif), TIFF (.tif), 16-bit PNG (.png) or NumPy (.npy).",
    )


def read_label_file(
    data: bytes, file_name: str, expected_shape: tuple[int, int] | None = None
) -> tuple[np.ndarray, LabelFileFormat]:
    """Decode an edited 2-D label image from file bytes; the format follows the file name.

    Accepted: OME-TIFF and TIFF (any integer or bool dtype), PNG (8- or 16-bit greyscale,
    1-bit or 32-bit integer mode), NumPy ``.npy`` (integer or boolean array, loaded
    without pickle). Singleton axes are dropped. The plane shape and dtype are checked
    from the file header before the pixels are decoded, so a small compressed file
    cannot make the reader allocate more than ``expected_shape`` × 8 bytes: a shape
    other than ``expected_shape`` raises ``INVALID_ARGUMENT``, more than
    :data:`MAX_LABEL_PIXELS` pixels ``INPUT_TOO_LARGE``, negative, non-integer or
    unreadable content ``SOURCE_INVALID``; every error names field ``file``.
    """
    name = base_name(file_name)
    fmt = label_file_format(name)
    check = _Check(name, "file", None if expected_shape is None else (int(expected_shape[0]), int(expected_shape[1])))
    if fmt in ("ome-tiff", "tiff"):
        array, _ = _read_tiff(io.BytesIO(data), check)
    elif fmt == "npy":
        array = _read_npy(data, check)
    else:
        array = _read_png(data, check)
    if array.dtype.kind == "b":
        array = array.astype(np.uint8)
    if not np.issubdtype(array.dtype, np.integer):
        raise check.invalid(f"has non-integer dtype {array.dtype}")
    if array.size and np.issubdtype(array.dtype, np.signedinteger) and int(array.min()) < 0:
        raise check.invalid("contains negative labels")
    if array.size and int(array.max()) > UINT32_MAX:
        raise check.invalid(f"has labels above {UINT32_MAX}")
    return np.ascontiguousarray(array), fmt


def _read_npy(data: bytes, check: _Check) -> np.ndarray:
    buffer = io.BytesIO(data)
    try:
        version = np.lib.format.read_magic(buffer)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(buffer)
        elif version == (2, 0):
            shape, _, dtype = np.lib.format.read_array_header_2_0(buffer)
        else:  # 3.0 only carries UTF-8 field names of structured (non-label) dtypes
            raise check.invalid(f"uses .npy format version {version[0]}.{version[1]}; save it with numpy.save")
        if dtype.kind not in "biu":
            raise check.invalid(f"has non-integer dtype {dtype}")
        plane = check.plane(tuple(shape))
        buffer.seek(0)
        array = np.load(buffer, allow_pickle=False)
    except BiaError:
        raise
    except (OSError, ValueError, EOFError) as exc:
        raise check.invalid(f"cannot be read as a NumPy array ({type(exc).__name__}: {exc})") from exc
    if not isinstance(array, np.ndarray):
        raise check.invalid("does not contain a single NumPy array")
    return array.reshape(plane)


def _read_png(data: bytes, check: _Check) -> np.ndarray:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "PNG":
                raise check.invalid(f"is a {image.format} file, not PNG")
            if image.mode not in ("L", "I", "I;16", "I;16B", "1"):
                raise check.invalid(f"is a {image.mode} PNG; labels need a single greyscale channel")
            plane = check.plane((image.height, image.width))  # header size, before decoding
            array = np.asarray(image)
    except BiaError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise check.invalid(f"cannot be read as PNG ({type(exc).__name__}: {exc})") from exc
    return array.reshape(plane)


# --------------------------------------------------------------------------- OME-Zarr export

OME_ZARR_LABELS_NAME = "segmentation"
_ZARR_CHUNK = 1024


def write_ome_zarr(
    path: Path,
    plane: np.ndarray,
    labels: np.ndarray,
    pixel_size: PixelSize | None,
    *,
    image_name: str,
    channel_name: str | None,
    window: tuple[float, float] | None,
) -> None:
    """Write ``plane`` as an NGFF 0.4 image (Zarr v2, axes ``yx``) with ``labels/segmentation``.

    The label image carries ``image-label`` metadata (version 0.4, ``source.image = "../../"``),
    the image an ``omero`` channel with ``channel_name`` and the display ``window``. Both use
    a ``scale`` transformation in micrometres when ``pixel_size`` is known, otherwise 1 (pixels).
    ``path`` must not exist.
    """
    import zarr
    from zarr.storage import LocalStore

    if plane.ndim != 2 or plane.shape != labels.shape:
        raise BiaError(ErrorCode.INTERNAL, "The OME-Zarr export needs a 2-D plane and labels of the same shape.")
    stored = to_storage_dtype(labels)
    root = zarr.open_group(store=LocalStore(Path(path)), mode="w-", zarr_format=2)
    root.attrs.update(
        {
            "multiscales": [_multiscales(image_name, pixel_size)],
            "omero": _omero(plane, channel_name, window),
        }
    )
    _write_array(root, "0", np.ascontiguousarray(plane))
    labels_group = root.create_group("labels")
    labels_group.attrs.update({"labels": [OME_ZARR_LABELS_NAME]})
    label_group = labels_group.create_group(OME_ZARR_LABELS_NAME)
    label_group.attrs.update(
        {
            "multiscales": [_multiscales(OME_ZARR_LABELS_NAME, pixel_size)],
            "image-label": {"version": "0.4", "source": {"image": "../../"}},
        }
    )
    _write_array(label_group, "0", stored)


def _multiscales(name: str, pixel_size: PixelSize | None) -> dict[str, Any]:
    unit = {"unit": "micrometer"} if pixel_size is not None else {}
    scale = [float(pixel_size.y), float(pixel_size.x)] if pixel_size is not None else [1.0, 1.0]
    return {
        "version": "0.4",
        "name": name,
        "axes": [{"name": "y", "type": "space", **unit}, {"name": "x", "type": "space", **unit}],
        "datasets": [{"path": "0", "coordinateTransformations": [{"type": "scale", "scale": scale}]}],
    }


def _omero(plane: np.ndarray, channel_name: str | None, window: tuple[float, float] | None) -> dict[str, Any]:
    finite = plane[np.isfinite(plane)] if plane.dtype.kind == "f" else plane
    low, high = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
    start, end = window if window is not None and window[1] > window[0] else (low, high)
    return {
        "version": "0.4",
        "channels": [
            {
                "label": channel_name or "channel 0",
                "color": "FFFFFF",
                "active": True,
                "window": {"start": float(start), "end": float(end), "min": low, "max": high},
            }
        ],
        "rdefs": {"model": "greyscale"},
    }


def _write_array(group: Any, name: str, data: np.ndarray) -> None:
    chunks = tuple(min(_ZARR_CHUNK, n) for n in data.shape)
    array = group.create_array(
        name,
        shape=data.shape,
        chunks=chunks,
        dtype=data.dtype,
        chunk_key_encoding={"name": "v2", "separator": "/"},
    )
    array[...] = data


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
