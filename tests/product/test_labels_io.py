"""labels_io: OME-TIFF label files, pixel size round trip and the content hash."""

from __future__ import annotations

import hashlib

import numpy as np
import pytest
import tifffile

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import PixelSize
from bioimage_agent.fixtures import F2_PIXEL_SIZE_UM, synthetic_nuclei, write_synthetic
from bioimage_agent.labels_io import (
    labels_sha256,
    read_labels,
    storage_dtype,
    to_storage_dtype,
    write_labels,
)


def _labels(top: int = 5) -> np.ndarray:
    arr = np.zeros((40, 50), dtype=np.int64)
    arr[2:10, 3:12] = 1
    arr[20:30, 30:45] = top
    return arr


def test_round_trip_with_pixel_size(tmp_path):
    path = tmp_path / "labels.ome.tif"
    pixel = PixelSize(x=0.1625, y=0.325)
    write_labels(path, _labels(), pixel)

    data, read_pixel = read_labels(path)
    assert data.dtype == np.uint16
    assert np.array_equal(data, _labels())
    assert read_pixel == pixel

    with tifffile.TiffFile(path) as tif:
        assert tif.is_ome
        assert tif.series[0].axes == "YX"
        assert int(tif.pages[0].compression) == 8  # ADOBE_DEFLATE (zlib)
        pixels = tifffile.xml2dict(tif.ome_metadata)["OME"]["Image"]["Pixels"]
        assert pixels["PhysicalSizeXUnit"] == "µm"
        assert pixels["PhysicalSizeYUnit"] == "µm"


def test_uint32_when_labels_exceed_uint16(tmp_path):
    path = tmp_path / "big.ome.tif"
    labels = _labels(top=70_000)
    write_labels(path, labels, None)
    data, pixel = read_labels(path)
    assert data.dtype == np.uint32
    assert int(data.max()) == 70_000
    assert pixel is None


def test_written_bytes_are_deterministic(tmp_path):
    a, b = tmp_path / "a.ome.tif", tmp_path / "b.ome.tif"
    write_labels(a, _labels(), PixelSize(x=0.5, y=0.5))
    write_labels(b, _labels(), PixelSize(x=0.5, y=0.5))
    assert a.read_bytes() == b.read_bytes()


def test_storage_dtype_rule():
    assert storage_dtype(np.array([[0, 65_535]], dtype=np.int32)) == np.uint16
    assert storage_dtype(np.array([[0, 65_536]], dtype=np.int32)) == np.uint32
    with pytest.raises(BiaError) as err:
        storage_dtype(np.array([[0, 2**32]], dtype=np.int64))
    assert err.value.code is ErrorCode.INVALID_ARGUMENT


def test_sha256_definition_and_stability():
    labels = to_storage_dtype(_labels())
    expected = hashlib.sha256(b"<u2;40,50;" + labels.astype("<u2").tobytes(order="C")).hexdigest()
    assert labels_sha256(labels) == expected
    # Byte order and memory layout of the input do not matter; values, dtype and shape do.
    assert labels_sha256(labels.astype(">u2")) == expected
    assert labels_sha256(np.asfortranarray(labels)) == expected
    assert labels_sha256(labels.astype(np.uint32)) != expected
    assert labels_sha256(labels.reshape(50, 40)) != expected


def test_hash_matches_after_round_trip(tmp_path):
    path = tmp_path / "labels.ome.tif"
    labels = _labels()
    write_labels(path, labels, None)
    data, _ = read_labels(path)
    assert labels_sha256(data) == labels_sha256(to_storage_dtype(labels))


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        (np.zeros((4, 4), dtype=np.float32), ErrorCode.INVALID_ARGUMENT),
        (np.zeros((2, 4, 4), dtype=np.uint16), ErrorCode.INVALID_ARGUMENT),
        (np.array([[0, -1]], dtype=np.int32), ErrorCode.INVALID_ARGUMENT),
    ],
)
def test_write_rejects_invalid_labels(tmp_path, bad, code):
    with pytest.raises(BiaError) as err:
        write_labels(tmp_path / "x.ome.tif", bad, None)
    assert err.value.code is code
    assert err.value.field == "labels"


def test_read_rejects_unreadable_and_non_label_files(tmp_path):
    text = tmp_path / "not.tif"
    text.write_text("not a tiff", encoding="utf-8")
    floats = tmp_path / "float.tif"
    tifffile.imwrite(floats, np.zeros((8, 8), dtype=np.float32))
    stack = tmp_path / "stack.tif"
    tifffile.imwrite(stack, np.zeros((3, 8, 8), dtype=np.uint16), photometric="minisblack")
    for path in (text, floats, stack, tmp_path / "missing.tif"):
        with pytest.raises(BiaError) as err:
            read_labels(path)
        assert err.value.code is ErrorCode.SOURCE_INVALID, path
        assert err.value.field == "labels"


def test_read_converts_ome_units_to_micrometres(tmp_path):
    path = tmp_path / "nm.ome.tif"
    metadata = {
        "axes": "CYX",
        "PhysicalSizeX": 650.0,
        "PhysicalSizeXUnit": "nm",
        "PhysicalSizeY": 650.0,
        "PhysicalSizeYUnit": "nm",
    }
    tifffile.imwrite(path, np.ones((1, 6, 7), dtype=np.uint8), ome=True, metadata=metadata)
    data, pixel = read_labels(path)
    assert data.shape == (6, 7)
    assert pixel == PixelSize(x=0.65, y=0.65)


def test_f2_ome_tiff_carries_pixel_size(tmp_path):
    path = write_synthetic(tmp_path / "demo" / "f2_synthetic.tif")
    image, pixel = read_labels(path)  # uint16 image: readable by the same OME path
    expected, _ = synthetic_nuclei()
    assert np.array_equal(image, expected)
    assert pixel == PixelSize(x=F2_PIXEL_SIZE_UM, y=F2_PIXEL_SIZE_UM)
    assert write_synthetic(tmp_path / "again.tif").read_bytes() == path.read_bytes()
