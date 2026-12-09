"""Measurement filters, sorting and column selection for ``bia.measurements/1`` tables.

Filter grammar (no expression evaluation; a strict line parser)::

    filter  := clause ( "and" clause )*          -- "and" is case-insensitive
    clause  := column op number
    op      := ">" | ">=" | "<" | "<=" | "==" | "!="
    column  := one of MEASUREMENT_COLUMNS
    number  := finite decimal, optional sign and exponent

A row matches when every clause holds; a missing value (NaN) never matches.
A micrometre column in a run without a pixel size raises ``UNITS_UNAVAILABLE``.
"""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .domain.errors import BiaError, ErrorCode
from .domain.types import MEASUREMENT_COLUMNS

MAX_FILTER_LENGTH = 1024
MAX_CLAUSES = 16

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
    r"(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$"
)
_AND_RE = re.compile(r"\s+and\s+", re.IGNORECASE)

_FILTER_RECOVERY = (
    "Write clauses like 'area_um2 > 30 and circularity >= 0.8': a bia.measurements/1 column, "
    "one of > >= < <= == !=, and a number, joined by 'and'."
)
_UNITS_RECOVERY = "This run has no pixel size; use the *_px columns instead of *_um columns."


def _format_number(value: float) -> str:
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


@dataclass(frozen=True)
class Clause:
    column: str
    op: str
    value: float

    @property
    def text(self) -> str:
        return f"{self.column} {self.op} {_format_number(self.value)}"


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


def parse_filter(text: str | None, *, units_available: bool) -> MeasurementFilter | None:
    """Parse filter text; None or blank text means no filter."""
    if text is None or not text.strip():
        return None
    if len(text) > MAX_FILTER_LENGTH:
        raise _invalid_filter(f"The filter is longer than {MAX_FILTER_LENGTH} characters.")
    parts = _AND_RE.split(text.strip())
    if len(parts) > MAX_CLAUSES:
        raise _invalid_filter(f"The filter has more than {MAX_CLAUSES} clauses.")
    clauses: list[Clause] = []
    for part in parts:
        match = _CLAUSE_RE.match(part)
        if match is None:
            raise _invalid_filter(f"Cannot read the clause {part.strip()!r}.")
        column = check_column(match["column"], field="filter", units_available=units_available)
        value = float(match["number"])
        if not math.isfinite(value):
            raise _invalid_filter(f"The number in {part.strip()!r} is not finite.")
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
