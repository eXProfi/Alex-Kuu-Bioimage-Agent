"""measure: bia.measurements/1 columns, unit identities, empty runs and the CSV round trip."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import MEASUREMENT_COLUMNS, PixelSize
from bioimage_agent.fixtures import synthetic_nuclei
from bioimage_agent.measure import COLUMN_DTYPES, UNIT_COLUMNS, empty_table, measure, read_csv, write_csv


def _two_objects() -> tuple[np.ndarray, np.ndarray]:
    labels = np.zeros((20, 30), dtype=np.uint16)
    labels[5:9, 10:16] = 3  # 4 rows × 6 columns, interior
    labels[0:2, 25:30] = 7  # touches the top and right borders
    intensity = np.arange(600, dtype=np.uint16).reshape(20, 30)
    return labels, intensity


def _assert_schema(df: pd.DataFrame) -> None:
    assert tuple(df.columns) == MEASUREMENT_COLUMNS
    assert {c: str(t) for c, t in df.dtypes.items()} == COLUMN_DTYPES


def test_known_objects():
    labels, intensity = _two_objects()
    df = measure(labels, intensity, PixelSize(x=0.5, y=0.5))
    _assert_schema(df)
    assert df["label"].tolist() == [3, 7]
    rect, edge = df.iloc[0], df.iloc[1]

    assert rect["area_px"] == 24
    assert (rect["centroid_x_px"], rect["centroid_y_px"]) == (12.5, 6.5)
    assert (rect["centroid_x_um"], rect["centroid_y_um"]) == (6.25, 3.25)
    bbox = [rect[c] for c in ("bbox_min_x_px", "bbox_min_y_px", "bbox_max_x_px", "bbox_max_y_px")]
    assert bbox == [10, 5, 16, 9]  # max is exclusive
    assert rect["touches_border"] == 0
    assert edge["touches_border"] == 1

    values = intensity[labels == 3].astype(np.float64)
    assert rect["integrated_intensity"] == values.sum()
    assert rect["mean_intensity"] == pytest.approx(values.mean())
    assert (rect["min_intensity"], rect["max_intensity"]) == (values.min(), values.max())
    assert rect["circularity"] == pytest.approx(4 * math.pi * 24 / rect["perimeter_px"] ** 2)
    assert rect["equivalent_diameter_um"] == pytest.approx(math.sqrt(4 * rect["area_um2"] / math.pi))
    assert -math.pi / 2 <= rect["orientation_rad"] <= math.pi / 2


@pytest.mark.parametrize("pixel", [PixelSize(x=0.5, y=0.5), PixelSize(x=0.1083, y=0.1371)])
def test_area_um2_is_exactly_area_px_times_pixel_area(pixel):
    image, labels = synthetic_nuclei()
    df = measure(labels, image, pixel)
    _assert_schema(df)
    assert len(df) == int(labels.max())
    assert (df["area_um2"] == df["area_px"] * pixel.x * pixel.y).all()
    assert (df["area_px"] == np.bincount(labels.ravel())[1:]).all()


def test_unit_columns_are_nan_without_pixel_size():
    image, labels = synthetic_nuclei()
    df = measure(labels, image, None)
    _assert_schema(df)
    assert df[list(UNIT_COLUMNS)].isna().all().all()
    px_columns = [c for c in MEASUREMENT_COLUMNS if c not in UNIT_COLUMNS]
    assert df[px_columns].notna().all().all()


def test_empty_labels_give_zero_rows_with_schema():
    df = measure(np.zeros((16, 16), dtype=np.uint16), np.ones((16, 16), dtype=np.uint16), PixelSize(x=1, y=1))
    assert len(df) == 0
    _assert_schema(df)
    pd.testing.assert_frame_equal(df, empty_table())


def test_single_pixel_object_has_zero_circularity():
    labels = np.zeros((5, 5), dtype=np.uint8)
    labels[2, 2] = 1
    df = measure(labels, np.ones((5, 5)), None)
    assert df.loc[0, "perimeter_px"] == 0
    assert df.loc[0, "circularity"] == 0


def test_sparse_large_label_values():
    labels = np.zeros((10, 10), dtype=np.uint32)
    labels[1:4, 1:4] = 4_000_000_000
    labels[6:8, 6:9] = 2
    df = measure(labels, np.full((10, 10), 2.5), None)
    assert df["label"].tolist() == [2, 4_000_000_000]
    assert df["area_px"].tolist() == [6, 9]
    assert df["integrated_intensity"].tolist() == [15.0, 22.5]


def test_csv_round_trip_is_exact(tmp_path):
    image, labels = synthetic_nuclei()
    for pixel in (PixelSize(x=0.1083, y=0.1371), None):
        df = measure(labels, image, pixel)
        path = tmp_path / "measurements.csv"
        write_csv(df, path)
        pd.testing.assert_frame_equal(read_csv(path), df, check_exact=True)

    text = path.read_bytes().decode("utf-8")
    header, first = text.split("\n")[:2]
    assert header == ",".join(MEASUREMENT_COLUMNS)
    fields = dict(zip(MEASUREMENT_COLUMNS, first.split(","), strict=True))
    assert fields["label"] == "1"
    assert fields["area_um2"] == ""  # NaN is an empty field
    assert "." in fields["centroid_x_px"]
    assert "\r" not in text


def test_csv_round_trip_of_empty_table(tmp_path):
    path = tmp_path / "empty.csv"
    write_csv(empty_table(), path)
    pd.testing.assert_frame_equal(read_csv(path), empty_table())


def test_invalid_inputs():
    labels, intensity = _two_objects()
    cases = [
        (lambda: measure(labels.astype(np.float32), intensity, None), "labels"),
        (lambda: measure(-labels.astype(np.int32), intensity, None), "labels"),
        (lambda: measure(labels, intensity[:-1], None), "intensity"),
        (lambda: measure(labels[None], intensity, None), "labels"),
    ]
    for call, field in cases:
        with pytest.raises(BiaError) as err:
            call()
        assert err.value.code is ErrorCode.INVALID_ARGUMENT
        assert err.value.field == field


def test_csv_errors(tmp_path):
    with pytest.raises(BiaError) as err:
        write_csv(pd.DataFrame({"label": [1]}), tmp_path / "x.csv")
    assert err.value.code is ErrorCode.INVALID_ARGUMENT

    bad = tmp_path / "bad.csv"
    bad.write_text("label,area\n1,2\n", encoding="utf-8")
    with pytest.raises(BiaError) as err:
        read_csv(bad)
    assert err.value.code is ErrorCode.INTERNAL
