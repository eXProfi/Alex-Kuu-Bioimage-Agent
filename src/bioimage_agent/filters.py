"""Measurement filters (``bia.filter/1``), sorting, column selection and table views.

Filter grammar ``bia.filter/1`` (no expression evaluation; a strict line parser)::

    filter  := clause ( "and" clause )*          -- "and" is case-insensitive
    clause  := column op number
    op      := ">" | ">=" | "<" | "<=" | "==" | "!="
    column  := one of MEASUREMENT_COLUMNS (case-insensitive)
    number  := finite decimal, optional sign and exponent (ASCII digits; white space is ASCII too)

A row matches when every clause holds; a missing value (NaN) never matches.
A micrometre column in a run without a pixel size raises ``UNITS_UNAVAILABLE``.
The grammar is documented in ``schemas/measurements.md``; the MCP
``measurements`` tool, the REST API, the CLI and the Studio all use this parser.

The view helpers below (histogram bins, scatter sample, CSV chunks) compute
what the Studio's Measurements tab shows, so a browser never loads every row
of a large table to draw a chart.
"""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .domain.errors import BiaError, ErrorCode
from .domain.types import MEASUREMENT_COLUMNS, ColumnSummary, HistogramBins, ScatterSample

MAX_FILTER_LENGTH = 1024
MAX_CLAUSES = 16
MAX_SUMMARY_BINS = 200
MAX_SCATTER_POINTS = 10_000
CSV_CHUNK_ROWS = 1_000  # each to_csv call holds the interpreter lock (~70 ms per 1000 rows of 28 columns)
_SCATTER_SEED = 0

UM_COLUMNS: frozenset[str] = frozenset(c for c in MEASUREMENT_COLUMNS if c.endswith(("_um", "_um2")))
PX_DEFAULT_COLUMNS: tuple[str, ...] = tuple(c for c in MEASUREMENT_COLUMNS if c not in UM_COLUMNS)

OPERATORS: dict[str, Callable[[object, object], object]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}

_CLAUSE_RE = re.compile(
    r"^\s*(?P<column>[A-Za-z_][A-Za-z0-9_]*)\s*(?P<op>>=|<=|==|!=|>|<)\s*"
    r"(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$",
    re.ASCII,  # digits and white space of the grammar are ASCII only, as in the Studio's parser
)
_AND_RE = re.compile(r"\s+and\s+", re.IGNORECASE | re.ASCII)
_SPACE = " \t\n\r\f\v"  # the white space of \s under re.ASCII

_FILTER_RECOVERY = (
    "Write clauses like 'area_um2 > 30 and circularity >= 0.8': a bia.measurements/1 column, "
    "one of > >= < <= == !=, and a number, joined by 'and'."
)
_UNITS_RECOVERY = "This run has no pixel size; use the *_px columns instead of *_um columns."


def format_number(value: float) -> str:
    """Canonical number text: integers without a decimal point, other values in shortest round-trip form."""
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


@dataclass(frozen=True)
class Clause:
    column: str
    op: str
    value: float

    @property
    def text(self) -> str:
        return f"{self.column} {self.op} {format_number(self.value)}"


@dataclass(frozen=True)
class MeasurementFilter:
    clauses: tuple[Clause, ...]

    @property
    def canonical(self) -> str:
        """Normalised filter text (single spaces, lower-case ``and``)."""
        return " and ".join(c.text for c in self.clauses)

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(c.column for c in self.clauses))

    def mask(self, table: pd.DataFrame) -> np.ndarray:
        """Boolean row mask of ``table``; NaN values never match."""
        keep = np.ones(len(table), dtype=bool)
        for clause in self.clauses:
            values = pd.to_numeric(table[clause.column], errors="coerce").to_numpy(dtype=np.float64)
            with np.errstate(invalid="ignore"):
                keep &= ~np.isnan(values) & np.asarray(OPERATORS[clause.op](values, clause.value), dtype=bool)
        return keep


class FilterTextError(BiaError):
    """A rejected filter; ``span`` is the ``[start, end)`` of the offending clause in the text, if known."""

    def __init__(self, error: BiaError, span: tuple[int, int] | None) -> None:
        super().__init__(error.code, error.message, field=error.field, recovery=error.recovery)
        self.span = span


def _invalid_filter(message: str) -> BiaError:
    return BiaError(ErrorCode.INVALID_ARGUMENT, message, field="filter", recovery=_FILTER_RECOVERY)


def check_column(name: str, *, field: str, units_available: bool) -> str:
    """Return the canonical column name or raise INVALID_ARGUMENT / UNITS_UNAVAILABLE for ``field``."""
    column = name.strip().lower()
    if column not in MEASUREMENT_COLUMNS:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown measurement column {name!r}.",
            field=field,
            recovery="Use one of: " + ", ".join(MEASUREMENT_COLUMNS) + ".",
        )
    if column in UM_COLUMNS and not units_available:
        raise BiaError(
            ErrorCode.UNITS_UNAVAILABLE,
            f"Column {column!r} needs a physical pixel size, which this run does not have.",
            field=field,
            recovery=_UNITS_RECOVERY,
        )
    return column


def _clause_spans(text: str) -> list[tuple[int, int]]:
    """``[start, end)`` of every clause between the ``and`` separators, trimmed of white space."""
    spans: list[tuple[int, int]] = []
    start = 0
    for separator in [*_AND_RE.finditer(text), None]:
        end = separator.start() if separator is not None else len(text)
        part = text[start:end]
        left = start + (len(part) - len(part.lstrip(_SPACE)))
        right = max(left, end - (len(part) - len(part.rstrip(_SPACE))))
        spans.append((left, right))
        if separator is not None:
            start = separator.end()
    return spans


def parse_filter(text: str | None, *, units_available: bool) -> MeasurementFilter | None:
    """Parse ``bia.filter/1`` text; None or blank text means no filter.

    Raises :class:`FilterTextError` (a ``BiaError`` with field ``filter``) naming the first bad clause.
    """
    if text is None or not text.strip(_SPACE):
        return None
    if len(text) > MAX_FILTER_LENGTH:
        raise FilterTextError(_invalid_filter(f"The filter is longer than {MAX_FILTER_LENGTH} characters."), None)
    spans = _clause_spans(text)
    if len(spans) > MAX_CLAUSES:
        raise FilterTextError(_invalid_filter(f"The filter has more than {MAX_CLAUSES} clauses."), None)
    clauses: list[Clause] = []
    for start, end in spans:
        part = text[start:end]
        match = _CLAUSE_RE.match(part)
        if match is None:
            raise FilterTextError(_invalid_filter(f"Cannot read the clause {part!r}."), (start, end))
        try:
            column = check_column(match["column"], field="filter", units_available=units_available)
        except BiaError as error:
            raise FilterTextError(error, (start, end)) from None
        value = float(match["number"])
        if not math.isfinite(value):
            raise FilterTextError(_invalid_filter(f"The number in {part!r} is not finite."), (start, end))
        clauses.append(Clause(column=column, op=match["op"], value=value))
    return MeasurementFilter(clauses=tuple(clauses))


def parse_sort(sort: str | None, *, units_available: bool) -> str | None:
    if sort is None or not sort.strip():
        return None
    return check_column(sort, field="sort", units_available=units_available)


def parse_columns(columns: Sequence[str] | None, *, units_available: bool) -> list[str]:
    """Validate requested columns (order kept, duplicates removed).

    The default is every column, minus the micrometre columns when the run
    has no pixel size (they would be empty). Explicitly requested micrometre
    columns without a pixel size raise ``UNITS_UNAVAILABLE``.
    """
    if columns is None:
        return list(MEASUREMENT_COLUMNS if units_available else PX_DEFAULT_COLUMNS)
    names = [c for c in columns if c.strip()]
    if not names:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "columns is empty.", field="columns")
    checked = [check_column(c, field="columns", units_available=units_available) for c in names]
    return list(dict.fromkeys(checked))


def sort_table(table: pd.DataFrame, column: str | None, descending: bool) -> pd.DataFrame:
    """Stable sort by one column with ``label`` as the tie-breaker; missing values last."""
    if column is None:
        return table.sort_values("label", kind="mergesort") if "label" in table.columns else table
    keys = [column] if column == "label" else [column, "label"]
    ascending = [not descending] + [True] * (len(keys) - 1)
    return table.sort_values(keys, ascending=ascending, kind="mergesort", na_position="last")


# --------------------------------------------------------------------------- table views


def finite_values(table: pd.DataFrame, column: str) -> np.ndarray:
    values = pd.to_numeric(table[column], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    return values[np.isfinite(values)]


def column_summary(table: pd.DataFrame, column: str) -> ColumnSummary:
    values = finite_values(table, column)
    if values.size == 0:
        return ColumnSummary(column=column)
    return ColumnSummary(
        column=column,
        min=float(values.min()),
        max=float(values.max()),
        mean=float(values.mean()),
        median=float(np.median(values)),
    )


def histogram_bins(table: pd.DataFrame, keep: np.ndarray, column: str, bins: int) -> HistogramBins:
    """Counts of all and of matching rows over ``bins`` equal bins spanning all finite values.

    The edges depend only on the whole table, so they stay fixed while a filter changes.
    """
    values = pd.to_numeric(table[column], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    finite = np.isfinite(values)
    if not finite.any():
        return HistogramBins(column=column, edges=[], all=[], matched=[])
    low, high = float(values[finite].min()), float(values[finite].max())
    if high <= low:
        low, high = low - 0.5, high + 0.5
    edges = np.linspace(low, high, bins + 1)
    all_counts, _ = np.histogram(values[finite], bins=edges)
    matched_counts, _ = np.histogram(values[finite & keep], bins=edges)
    return HistogramBins(
        column=column,
        edges=[float(e) for e in edges],
        all=[int(c) for c in all_counts],
        matched=[int(c) for c in matched_counts],
    )


def scatter_sample(matched: pd.DataFrame, x: str, y: str, limit: int) -> ScatterSample:
    """``(x, y, label)`` of matching rows with finite values; a seeded random subset above ``limit``."""
    xs = pd.to_numeric(matched[x], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    ys = pd.to_numeric(matched[y], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
    labels = matched["label"].to_numpy(dtype=np.int64)
    usable = np.flatnonzero(np.isfinite(xs) & np.isfinite(ys))
    available = int(usable.size)
    sampled = available > limit
    if sampled:
        usable = np.sort(np.random.default_rng(_SCATTER_SEED).choice(usable, size=limit, replace=False))
    points = [(float(xs[i]), float(ys[i]), int(labels[i])) for i in usable]
    return ScatterSample(x=x, y=y, points=points, available=available, sampled=sampled)


def csv_chunks(table: pd.DataFrame, columns: Sequence[str]) -> Iterator[bytes]:
    """The rows of ``table`` as ``bia.measurements/1`` CSV text (header first), in chunks of rows."""
    selected = table[list(columns)]
    options = {"index": False, "sep": ",", "decimal": ".", "na_rep": "", "lineterminator": "\n"}
    if len(selected) == 0:
        yield selected.to_csv(**options).encode("utf-8")  # type: ignore[arg-type]
        return
    for start in range(0, len(selected), CSV_CHUNK_ROWS):
        part = selected.iloc[start : start + CSV_CHUNK_ROWS]
        yield part.to_csv(header=start == 0, **options).encode("utf-8")  # type: ignore[arg-type]
