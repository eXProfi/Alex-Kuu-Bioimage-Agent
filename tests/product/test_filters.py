"""Measurement filter parser, sort/column validation and page cursors."""

from __future__ import annotations

import base64
import json

import numpy as np
import pandas as pd
import pytest

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import MEASUREMENT_COLUMNS
from bioimage_agent.filters import (
    MAX_CLAUSES,
    UM_COLUMNS,
    FilterTextError,
    histogram_bins,
    parse_columns,
    parse_filter,
    parse_sort,
    sort_table,
)
from bioimage_agent.paging import decode_cursor, encode_cursor, next_cursor, query_digest, read_cursor


@pytest.mark.parametrize(
    ("text", "canonical"),
    [
        ("area_px > 30", "area_px > 30"),
        ("AREA_PX>=30.5 AND circularity < 0.9", "area_px >= 30.5 and circularity < 0.9"),
        ("  area_um2 <= 1e2  and  label != 3 ", "area_um2 <= 100 and label != 3"),
        ("orientation_rad == -0.25", "orientation_rad == -0.25"),
        ("mean_intensity > .5 and touches_border == 0", "mean_intensity > 0.5 and touches_border == 0"),
    ],
)
def test_filter_accepts_the_grammar(text: str, canonical: str) -> None:
    parsed = parse_filter(text, units_available=True)
    assert parsed is not None
    assert parsed.canonical == canonical
    assert parse_filter(parsed.canonical, units_available=True) == parsed


@pytest.mark.parametrize(
    "text",
    [
        "area",
        "volume_px > 3",
        "area_px > abc",
        "area_px >> 3",
        "area_px = 3",
        "area_px > 3 or label < 2",
        "area_px > 3 and",
        "and area_px > 3",
        "area_px > 3 andlabel < 2",
        "__import__('os').system('x')",
        "area_px > 1e400",
        "area_px > nan",
        "area_px > 3; label < 2",
        "x" * 1100,
        " and ".join(["label > 1"] * (MAX_CLAUSES + 1)),
        "area_px > \u0663\u0660",  # Arabic-Indic digits: the grammar's digits are ASCII
        "area_px > \uff13\uff10",  # full-width digits
        "area_px\u3000>\u30001",  # ideographic spaces around the operator
        "area_px > 1\u3000and\u3000label > 1",  # ideographic spaces around "and"
        "\u3000",  # Unicode white space is not blank text
    ],
)
def test_filter_rejects_everything_else(text: str) -> None:
    with pytest.raises(BiaError) as error:
        parse_filter(text, units_available=True)
    assert error.value.code is ErrorCode.INVALID_ARGUMENT
    assert error.value.field == "filter"
    assert error.value.recovery


def test_blank_filter_means_no_filter() -> None:
    assert parse_filter(None, units_available=False) is None
    assert parse_filter("   ", units_available=False) is None


def test_micrometre_columns_need_a_pixel_size() -> None:
    assert "area_um2" in UM_COLUMNS and "area_px" not in UM_COLUMNS
    with pytest.raises(BiaError) as error:
        parse_filter("area_px > 3 and area_um2 > 30", units_available=False)
    assert (error.value.code, error.value.field) == (ErrorCode.UNITS_UNAVAILABLE, "filter")
    with pytest.raises(BiaError) as error:
        parse_sort("perimeter_um", units_available=False)
    assert (error.value.code, error.value.field) == (ErrorCode.UNITS_UNAVAILABLE, "sort")
    with pytest.raises(BiaError) as error:
        parse_columns(["label", "centroid_x_um"], units_available=False)
    assert (error.value.code, error.value.field) == (ErrorCode.UNITS_UNAVAILABLE, "columns")
    assert parse_filter("area_um2 > 30", units_available=True) is not None


def test_sort_and_column_validation() -> None:
    assert parse_sort(None, units_available=True) is None
    assert parse_sort("Area_PX", units_available=True) == "area_px"
    with pytest.raises(BiaError) as error:
        parse_sort("size", units_available=True)
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "sort")
    assert parse_columns(None, units_available=True) == list(MEASUREMENT_COLUMNS)
    assert not set(parse_columns(None, units_available=False)) & UM_COLUMNS
    assert parse_columns(["label", "area_px", "label"], units_available=True) == ["label", "area_px"]
    for bad in (["label", "bogus"], [], [" "]):
        with pytest.raises(BiaError) as error:
            parse_columns(bad, units_available=True)
        assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "columns")


def test_mask_and_sort_semantics() -> None:
    table = pd.DataFrame(
        {
            "label": [1, 2, 3, 4],
            "area_px": [10, 40, 40, 25],
            "area_um2": [2.5, 10.0, np.nan, 6.25],
        }
    )
    flt = parse_filter("area_px >= 25 and area_um2 != 6.25", units_available=True)
    assert flt is not None
    # NaN never matches, even for "!=".
    assert table[flt.mask(table)]["label"].tolist() == [2]
    ordered = sort_table(table, "area_px", descending=True)
    assert ordered["label"].tolist() == [2, 3, 4, 1]  # ties broken by ascending label
    assert sort_table(table, "area_um2", descending=False)["label"].tolist() == [1, 4, 2, 3]  # NaN last


# --------------------------------------------------------------------------- cursors


def test_cursor_round_trip_and_end_of_list() -> None:
    digest = query_digest("measurements", "run_x", "area_px > 3", None, False, ["label"])
    assert digest == query_digest("measurements", "run_x", "area_px > 3", None, False, ["label"])
    assert digest != query_digest("measurements", "run_x", "area_px > 4", None, False, ["label"])
    cursor = next_cursor(0, 50, 120, digest)
    assert cursor is not None and "=" not in cursor and "/" not in cursor and "+" not in cursor
    assert decode_cursor(cursor, digest) == 50
    offset, tag = read_cursor(cursor)
    assert offset == 50 and tag is not None and tag != digest
    assert next_cursor(100, 20, 120, digest) is None
    assert next_cursor(0, 0, 0, digest) is None
    assert decode_cursor(None, digest) == 0


def test_cursor_bound_to_other_arguments_expires() -> None:
    cursor = encode_cursor(25, query_digest("runs", None, "run_new"))
    with pytest.raises(BiaError) as error:
        decode_cursor(cursor, query_digest("runs", None, "run_newer"))
    assert (error.value.code, error.value.field) == (ErrorCode.CURSOR_EXPIRED, "cursor")


def test_cursor_with_an_edited_offset_expires() -> None:
    digest = query_digest("images", "idr-dataset:7754", None, 11)
    cursor = encode_cursor(5, digest)
    data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    tampered = base64.urlsafe_b64encode(json.dumps({"o": 0, "q": data["q"]}).encode()).decode().rstrip("=")
    assert decode_cursor(cursor, digest) == 5
    with pytest.raises(BiaError) as error:
        decode_cursor(tampered, digest)
    assert error.value.code is ErrorCode.CURSOR_EXPIRED


@pytest.mark.parametrize(
    "cursor",
    [
        "not base64!",
        base64.urlsafe_b64encode(b"[1, 2]").decode(),
        base64.urlsafe_b64encode(json.dumps({"o": -1, "q": "x"}).encode()).decode(),
        base64.urlsafe_b64encode(json.dumps({"o": True, "q": "x"}).encode()).decode(),
        base64.urlsafe_b64encode(json.dumps({"o": 1, "q": "x", "extra": 1}).encode()).decode(),
        "A" * 300,
    ],
)
def test_malformed_cursor_is_an_invalid_argument(cursor: str) -> None:
    with pytest.raises(BiaError) as error:
        decode_cursor(cursor, "x")
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "cursor")


@pytest.mark.parametrize(
    ("text", "span"),
    [
        ("area_px > abc", (0, 13)),
        ("label > 1 and area_px = 3", (14, 25)),
        ("label > 1 AND   volume_px > 3  ", (16, 29)),
        ("label > 1 and and label < 4", (14, 27)),
        ("label > 1 and ", (14, 14)),
        ("label > 1 and area_px > 1e400", (14, 29)),
    ],
)
def test_filter_errors_carry_the_span_of_the_bad_clause(text: str, span: tuple[int, int]) -> None:
    with pytest.raises(FilterTextError) as error:
        parse_filter(text, units_available=True)
    assert error.value.span == span and error.value.field == "filter"
    assert error.value.code is ErrorCode.INVALID_ARGUMENT


def test_units_error_carries_the_span_and_limits_have_none() -> None:
    with pytest.raises(FilterTextError) as error:
        parse_filter("area_px > 3 and Area_UM2 > 30", units_available=False)
    assert error.value.code is ErrorCode.UNITS_UNAVAILABLE and error.value.span == (16, 29)
    with pytest.raises(FilterTextError) as error:
        parse_filter(" and ".join(["label > 1"] * (MAX_CLAUSES + 1)), units_available=True)
    assert error.value.span is None


def test_histogram_bins_keep_edges_of_the_whole_table() -> None:
    table = pd.DataFrame({"label": [1, 2, 3, 4, 5], "area_px": [10.0, 20.0, np.nan, 30.0, 40.0]})
    keep = np.array([False, True, True, True, False])
    bins = histogram_bins(table, keep, "area_px", 3)
    assert bins.edges == [10.0, 20.0, 30.0, 40.0]
    assert bins.all == [1, 1, 2] and bins.matched == [0, 1, 1]  # NaN is never counted
    constant = histogram_bins(table.assign(area_px=7.0), keep, "area_px", 2)
    assert constant.edges == [6.5, 7.0, 7.5] and constant.all == [0, 5] and constant.matched == [0, 3]
    empty = histogram_bins(table.assign(area_px=np.nan), keep, "area_px", 2)
    assert (empty.edges, empty.all, empty.matched) == ([], [], [])


def test_non_ascii_digits_are_rejected_with_the_span_of_the_clause() -> None:
    with pytest.raises(FilterTextError) as error:
        parse_filter("label > 1 and area_px > \u0663\u0660", units_available=True)
    assert (error.value.code, error.value.field, error.value.span) == (ErrorCode.INVALID_ARGUMENT, "filter", (14, 26))
