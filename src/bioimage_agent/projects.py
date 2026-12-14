"""Experiment documents (``bia.experiment/1``): revisioned plate layouts (task_0014, ``projects``).

The project store is the only mutable domain state of the product. Every
experiment lives in ``<runs_dir>/.projects/<experiment_id>/``:

* ``experiment.json`` — the current document;
* ``revisions/<n>.json`` — every accepted revision (append-only), so an earlier
  layout can be restored (undo) and any statistics result names the revision
  it was computed from;
* ``cache/`` — derived per-run readouts, figures and exports (safe to delete).

An edit names the revision it was made on (``expected_revision``). Under one
exclusive lock per store (threads and processes, :class:`StoreLock`) the
document is re-read; a different current revision rejects the whole edit with
``REVISION_CONFLICT`` and the current revision in the message, so two Studio
tabs, a CLI and an MCP client never overwrite each other. Accepted edits write
the next revision atomically (temporary file → rename).

The layout CSV (``well,condition,compound,concentration,unit,replicate``) is
the exchange format of the plate map. Importing it replaces conditions and
well assignments; conditions are created in order of first appearance and get
the ID :func:`condition_id` of their name. Colours (:func:`recolor`): every
compound has one hue (in order of first appearance) and its concentrations are
shades of it, light (lowest) to dark (highest); conditions without a compound
take :data:`CONDITION_PALETTE` in order. Adding, changing or removing a
condition of a compound without an explicit colour re-shades that compound, so
painting and CSV import give the same colours. Export writes the rows grouped by condition
in legend order, so export → import reproduces the same layout.
"""

from __future__ import annotations

import colorsys
import csv
import io
import json
import logging
import re
import secrets
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from .domain.errors import BiaError, ErrorCode
from .domain.types import (
    LAYOUT_CSV_COLUMNS,
    MAX_LAYOUT_CSV_BYTES,
    PLATE_FORMATS,
    AssignWellsOp,
    Condition,
    CreateExperimentRequest,
    ExcludeWellsOp,
    Exclusion,
    Experiment,
    ExperimentAnalysis,
    ExperimentEdit,
    ExperimentOp,
    ExperimentSummary,
    ImportLayoutOp,
    IncludeWellsOp,
    PlateImportItem,
    RemoveConditionOp,
    RenameOp,
    RestoreOp,
    SetAnalysisOp,
    SetImagesOp,
    SetReferenceOp,
    UpsertConditionOp,
    WellAssignment,
)
from .store import StoreLock, replace_with_retry

__all__ = [
    "COMPOUND_HUES",
    "CONDITION_PALETTE",
    "PROJECTS_DIR",
    "ExperimentStore",
    "condition_id",
    "export_layout_csv",
    "parse_layout_csv",
    "plate_wells",
    "recolor",
    "well_from_name",
    "well_position",
]

logger = logging.getLogger(__name__)

PROJECTS_DIR = ".projects"
_EXPERIMENT_ID = re.compile(r"^exp_\d{8}T\d{6}Z_[0-9a-f]{8}$")
_LOCK_TIMEOUT_S = 30.0
# Legend colours in condition order (cyan, lilac, violet, magenta, amber, then more distinct hues).
# Conditions without a compound (vehicle, untreated, empty controls): distinct, compound-free hues.
CONDITION_PALETTE: tuple[str, ...] = ("#5BC0DE", "#90A4AE", "#F2B90C", "#8D6E63", "#E0E0E0", "#26A69A")
# Hue (degrees) of the n-th compound; its concentrations are shades of it.
COMPOUND_HUES: tuple[int, ...] = (275, 325, 145, 30, 215, 55, 175, 0)


def _shade(hue: int, position: float) -> str:
    """Colour of a compound at ``position`` (0 = lowest concentration, light … 1 = highest, dark)."""
    red, green, blue = colorsys.hls_to_rgb(hue / 360.0, 0.80 - 0.42 * position, 0.78)
    return "#" + "".join(f"{round(v * 255):02X}" for v in (red, green, blue))


def recolor(conditions: list[Condition], compounds: set[str] | None = None) -> None:
    """Shade the conditions of ``compounds`` (all compounds when ``None``) by concentration, in place."""
    order: list[str] = []
    for condition in conditions:
        if condition.compound and condition.compound not in order:
            order.append(condition.compound)
    for number, compound in enumerate(order):
        if compounds is not None and compound not in compounds:
            continue
        hue = COMPOUND_HUES[number % len(COMPOUND_HUES)]
        levels = sorted({c.concentration or 0.0 for c in conditions if c.compound == compound})
        for index, condition in enumerate(conditions):
            if condition.compound == compound:
                rank = levels.index(condition.concentration or 0.0)
                position = rank / (len(levels) - 1) if len(levels) > 1 else 0.5
                conditions[index] = condition.model_copy(update={"color": _shade(hue, position)})


def _control_color(conditions: Sequence[Condition]) -> str:
    return CONDITION_PALETTE[sum(1 for c in conditions if not c.compound) % len(CONDITION_PALETTE)]


# --------------------------------------------------------------------------- plate geometry


def plate_wells(plate_format: int) -> list[str]:
    rows, columns = PLATE_FORMATS[plate_format]
    return [f"{chr(ord('A') + r)}{c + 1:02d}" for r in range(rows) for c in range(columns)]


def well_position(well: str) -> tuple[int, int]:
    """(row index, column index), both 0-based."""
    return ord(well[0]) - ord("A"), int(well[1:]) - 1


def _check_wells(wells: Iterable[str], plate_format: int, field: str) -> None:
    rows, columns = PLATE_FORMATS[plate_format]
    for well in wells:
        row, column = well_position(well)
        if row >= rows or column >= columns:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Well {well} is not on a {plate_format}-well plate.",
                field=field,
                recovery=f"Use rows A–{chr(ord('A') + rows - 1)} and columns 01–{columns:02d}.",
            )


def normalize_well(text: str) -> str | None:
    """``B3``, ``b03``, ``B-03`` → ``B03``; ``None`` when not a well."""
    match = re.fullmatch(r"\s*([A-Pa-p])\s*[-_ ]?\s*0*([1-9]|1[0-9]|2[0-4])\s*", text)
    return f"{match.group(1).upper()}{int(match.group(2)):02d}" if match else None


# File-name patterns of common instruments, tried in order (first match wins):
# Operetta/Harmony r02c03f01, IN Cell "B - 03(fld 2)", "Well B03", "B03_s2"/"B03-02"/"B_03".
_NAME_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"r(?P<row>\d{1,2})c(?P<col>\d{1,2})(?:f(?P<field>\d{1,3}))?", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z])(?P<row>[A-P])\s*-\s*(?P<col>\d{1,2})\s*\(\s*fld\s*(?P<field>\d{1,3})", re.IGNORECASE),
    re.compile(r"well[\s_-]*(?P<row>[A-P])[\s_-]*(?P<col>\d{1,2})(?!\d)", re.IGNORECASE),
    re.compile(
        r"(?<![A-Za-z0-9])(?P<row>[A-P])[\s_-]?(?P<col>\d{1,2})(?!\d)(?:[\s_-]*(?:s|f|fld|site|field)?(?P<field>\d{1,3}))?",
        re.IGNORECASE,
    ),
)


def well_from_name(name: str, plate_format: int, pattern: str | None = None) -> tuple[str, int] | None:
    """Well and field (1-based) from a file name, or ``None``.

    ``pattern`` is an optional regular expression with named groups ``row``
    (letter or number) and ``col`` (and optionally ``field``); without it the
    instrument patterns above are tried. Only wells on the plate are accepted.
    """
    stem = re.sub(r"(\.ome)?\.[A-Za-z0-9]{2,5}$", "", name)
    patterns = [_compile_pattern(pattern)] if pattern else list(_NAME_PATTERNS)
    rows, columns = PLATE_FORMATS[plate_format]
    for regex in patterns:
        for match in regex.finditer(stem):
            row_text, col_text = match.group("row"), match.group("col")
            row = int(row_text) - 1 if row_text.isdigit() else ord(row_text.upper()) - ord("A")
            column = int(col_text) - 1
            if not (0 <= row < rows and 0 <= column < columns):
                continue
            field_text = match.groupdict().get("field")
            field = int(field_text) if field_text and field_text.isdigit() and int(field_text) > 0 else 1
            return f"{chr(ord('A') + row)}{column + 1:02d}", field
    return None


def _compile_pattern(pattern: str) -> re.Pattern[str]:
    if len(pattern) > 200:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT, "The file-name pattern is longer than 200 characters.", field="pattern"
        )
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Invalid file-name pattern: {exc}.", field="pattern") from None
    if not {"row", "col"} <= set(regex.groupindex):
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "The file-name pattern needs the named groups row and col.",
            field="pattern",
            recovery=r"Example: (?P<row>[A-H])(?P<col>\d\d)_s(?P<field>\d)",
        )
    return regex


def assign_fields(items: list[PlateImportItem]) -> None:
    """Number fields within each well (1, 2, …) in name order where no field came from the name."""
    by_well: dict[str, list[PlateImportItem]] = {}
    for item in items:
        if item.well:
            by_well.setdefault(item.well, []).append(item)
    for entries in by_well.values():
        fields = [item.field for item in entries]
        if len(set(fields)) == len(fields) and all(fields):
            continue
        for index, item in enumerate(sorted(entries, key=lambda entry: entry.name.casefold()), start=1):
            item.field = index


# --------------------------------------------------------------------------- conditions and layout CSV


def condition_id(name: str) -> str:
    """Stable lower-case ID of a condition name (``Drug A 0.1 µM`` → ``drug-a-0.1-um``)."""
    text = name.strip().lower().replace("µ", "u").replace("μ", "u")
    text = re.sub(r"[^a-z0-9.]+", "-", text).strip("-.")
    text = re.sub(r"-{2,}", "-", text)[:64].strip("-.")
    return text or "condition"


def _unique_id(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    for index in range(2, 1000):
        candidate = f"{base[:60]}-{index}"
        if candidate not in taken:
            return candidate
    raise BiaError(ErrorCode.INVALID_ARGUMENT, "Too many conditions with the same name.", field="name")


def _number(text: str, *, field: str, line: int) -> float | None:
    text = text.strip()
    if not text:
        return None
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT, f"Line {line}: {field} {text!r} is not a number.", field="csv"
        ) from None
    if not value >= 0 or value == float("inf"):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Line {line}: {field} must be ≥ 0.", field="csv")
    return value


def parse_layout_csv(text: str, plate_format: int) -> tuple[list[Condition], list[WellAssignment]]:
    """Conditions (first-appearance order) and well assignments of a layout CSV.

    Columns ``well,condition,compound,concentration,unit,replicate`` (header
    required, order free, extra columns ignored, comma or semicolon). A
    condition name names one condition: rows that repeat it must agree on
    compound, concentration and unit. Empty ``condition`` leaves a well empty.
    """
    if len(text.encode("utf-8")) > MAX_LAYOUT_CSV_BYTES:
        raise BiaError(ErrorCode.INPUT_TOO_LARGE, "The layout CSV is larger than 256 KiB.", field="csv")
    text = text.lstrip("﻿")
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    header = [name.strip().lower() for name in (reader.fieldnames or [])]
    missing = [column for column in ("well", "condition") if column not in header]
    if missing:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"The layout CSV lacks the column(s) {', '.join(missing)}.",
            field="csv",
            recovery="Use the header " + ",".join(LAYOUT_CSV_COLUMNS) + ".",
        )
    reader.fieldnames = header
    conditions: dict[str, Condition] = {}
    wells: dict[str, WellAssignment] = {}
    rows, columns = PLATE_FORMATS[plate_format]
    for line, row in enumerate(reader, start=2):
        raw_well = (row.get("well") or "").strip()
        if not raw_well and not any((value or "").strip() for value in row.values() if isinstance(value, str)):
            continue
        well = normalize_well(raw_well)
        if well is None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Line {line}: {raw_well!r} is not a well ID.", field="csv")
        r, c = well_position(well)
        if r >= rows or c >= columns:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Line {line}: well {well} is not on a {plate_format}-well plate.",
                field="csv",
            )
        if well in wells:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Line {line}: well {well} is listed twice.", field="csv")
        name = (row.get("condition") or "").strip()
        if not name:
            continue
        if len(name) > 80:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Line {line}: condition name longer than 80.", field="csv")
        compound = (row.get("compound") or "").strip() or None
        concentration = _number(row.get("concentration") or "", field="concentration", line=line)
        unit = (row.get("unit") or "").strip() or None
        replicate_value = _number(row.get("replicate") or "", field="replicate", line=line)
        replicate = int(replicate_value) if replicate_value is not None else 1
        if replicate_value is not None and (replicate != replicate_value or not 1 <= replicate <= 99):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Line {line}: replicate must be 1–99.", field="csv")
        key = name.casefold()
        existing = conditions.get(key)
        if existing is None:
            taken = {condition.id for condition in conditions.values()}
            conditions[key] = Condition(
                id=_unique_id(condition_id(name), taken),
                name=name,
                compound=compound,
                concentration=concentration,
                unit=unit,
                color=_control_color(list(conditions.values())),
            )
        elif (existing.compound, existing.concentration, existing.unit) != (compound, concentration, unit):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Line {line}: condition {name!r} has another compound, concentration or unit than before.",
                field="csv",
            )
        wells[well] = WellAssignment(well=well, condition=conditions[key].id, replicate=replicate)
    if not wells:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "The layout CSV assigns no well.", field="csv")
    ordered = list(conditions.values())
    recolor(ordered)
    return ordered, sorted(wells.values(), key=lambda w: w.well)


def _format_number(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}" if abs(value) < 1e15 else repr(value)


def export_layout_csv(experiment: Experiment) -> str:
    """The layout CSV of an experiment: rows grouped by condition in legend order, then by well."""
    order = {condition.id: index for index, condition in enumerate(experiment.conditions)}
    by_id = {condition.id: condition for condition in experiment.conditions}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(LAYOUT_CSV_COLUMNS)
    for assignment in sorted(experiment.wells, key=lambda w: (order.get(w.condition, 1 << 30), w.well)):
        condition = by_id[assignment.condition]
        writer.writerow(
            [
                assignment.well,
                condition.name,
                condition.compound or "",
                _format_number(condition.concentration),
                condition.unit or "",
                assignment.replicate,
            ]
        )
    return out.getvalue()


def default_reference(conditions: Sequence[Condition]) -> str | None:
    """The vehicle: the first condition without compound or with concentration 0, else the first one."""
    for condition in conditions:
        if condition.compound is None or condition.concentration in (None, 0):
            return condition.id
    return conditions[0].id if conditions else None


# --------------------------------------------------------------------------- edits


def _set_images(doc: Experiment, op: SetImagesOp) -> None:
    _check_wells((image.well for image in op.images), doc.plate_format, "images")
    refs = {image.ref for image in op.images}
    if len(refs) != len(op.images):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "An image is mapped to more than one well.", field="images")
    doc.images = sorted(op.images, key=lambda image: (image.well, image.field, image.ref))


def _apply(doc: Experiment, op: ExperimentOp, *, client: str | None, history: Callable[[int], Experiment]) -> None:
    by_id = {condition.id: condition for condition in doc.conditions}
    if isinstance(op, UpsertConditionOp):
        if op.id is not None and op.id not in by_id:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown condition {op.id!r}.", field="id")
        clash = next(
            (c for c in doc.conditions if c.name.casefold() == op.name.strip().casefold() and c.id != op.id), None
        )
        if clash is not None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"A condition named {op.name!r} already exists.", field="name")
        fields = {
            "name": op.name.strip(),
            "compound": (op.compound or "").strip() or None,
            "concentration": op.concentration,
            "unit": (op.unit or "").strip() or None,
        }
        shaded = {str(fields["compound"])} if fields["compound"] and not op.color else set()
        if op.id is None:
            new = Condition(
                id=_unique_id(condition_id(op.name), set(by_id)),
                color=op.color or _control_color(doc.conditions),
                **fields,
            )
            doc.conditions.append(new)
        else:
            index = next(i for i, c in enumerate(doc.conditions) if c.id == op.id)
            if doc.conditions[index].compound:
                shaded.add(doc.conditions[index].compound)  # its former compound loses a level
            doc.conditions[index] = doc.conditions[index].model_copy(
                update=fields | ({"color": op.color} if op.color else {})
            )
        if shaded:
            recolor(doc.conditions, shaded)
    elif isinstance(op, RemoveConditionOp):
        if op.id not in by_id:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown condition {op.id!r}.", field="id")
        doc.conditions = [c for c in doc.conditions if c.id != op.id]
        doc.wells = [w for w in doc.wells if w.condition != op.id]
        if by_id[op.id].compound:
            recolor(doc.conditions, {by_id[op.id].compound})  # type: ignore[arg-type]
        if doc.reference_condition == op.id:
            doc.reference_condition = None
    elif isinstance(op, AssignWellsOp):
        _check_wells(op.wells, doc.plate_format, "wells")
        if op.condition is not None and op.condition not in by_id:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown condition {op.condition!r}.", field="condition")
        current = {w.well: w for w in doc.wells}
        for well in op.wells:
            if op.condition is None:
                current.pop(well, None)
                continue
            replicate = op.replicate or (current[well].replicate if well in current else 1)
            current[well] = WellAssignment(well=well, condition=op.condition, replicate=replicate)
        doc.wells = sorted(current.values(), key=lambda w: w.well)
    elif isinstance(op, ExcludeWellsOp):
        _check_wells(op.wells, doc.plate_format, "wells")
        reason = op.reason.strip()
        if len(reason) < 3:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                "An exclusion needs a reason of at least 3 characters.",
                field="reason",
                recovery="Say why the well is excluded, e.g. 'out of focus'.",
            )
        now = datetime.now(UTC)
        kept = {e.well: e for e in doc.exclusions}
        for well in op.wells:
            kept[well] = Exclusion(well=well, reason=reason, created_at=now, client=client)
        doc.exclusions = sorted(kept.values(), key=lambda e: e.well)
    elif isinstance(op, IncludeWellsOp):
        drop = set(op.wells)
        doc.exclusions = [e for e in doc.exclusions if e.well not in drop]
    elif isinstance(op, SetReferenceOp):
        if op.condition not in by_id:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown condition {op.condition!r}.", field="condition")
        doc.reference_condition = op.condition
    elif isinstance(op, SetImagesOp):
        _set_images(doc, op)
    elif isinstance(op, SetAnalysisOp):
        update: dict[str, object] = {}
        if op.nuclear_channel is not None:
            update["nuclear_channel"] = op.nuclear_channel
            if op.nuclear_channel != doc.analysis.nuclear_channel:
                # The stored labels belong to the channel used for segmentation.
                update["batch_id"] = None
        if op.clear_marker:
            update["marker_channel"] = None
        elif op.marker_channel is not None:
            update["marker_channel"] = op.marker_channel
        if op.ring_px is not None:
            update["ring_px"] = op.ring_px
        if op.clear_threshold:
            update["positive_threshold"] = None
        elif op.positive_threshold is not None:
            update["positive_threshold"] = op.positive_threshold
        analysis = doc.analysis.model_copy(update=update)
        if analysis.second_marker_channel is not None and (
            analysis.marker_channel is None
            or len({analysis.nuclear_channel, analysis.marker_channel, analysis.second_marker_channel}) != 3
        ):
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, "Colocalization requires three distinct channels.", field="marker_channel"
            )
        doc.analysis = analysis
    elif isinstance(op, ImportLayoutOp):
        conditions, wells = parse_layout_csv(op.csv, doc.plate_format)
        doc.conditions, doc.wells = conditions, wells
        doc.reference_condition = None
    elif isinstance(op, RestoreOp):
        if op.revision >= doc.revision:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Revision {op.revision} is not earlier than {doc.revision}.",
                field="revision",
            )
        old = history(op.revision)
        # The layout is restored; the analysis block (channels, parameters and the batch run with them) is
        # one unit produced by analyze and stays as it is, so channels never disagree with the batch.
        for name in ("name", "reference_condition", "conditions", "wells", "images", "exclusions"):
            setattr(doc, name, getattr(old, name))
    elif isinstance(op, RenameOp):
        doc.name = op.name.strip() or doc.name
    else:  # pragma: no cover - the discriminated union is exhaustive
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Unknown edit operation.", field="ops")


def _normalize(doc: Experiment) -> None:
    ids = {condition.id for condition in doc.conditions}
    doc.wells = sorted((w for w in doc.wells if w.condition in ids), key=lambda w: w.well)
    if doc.reference_condition not in ids:
        doc.reference_condition = default_reference(doc.conditions)


# --------------------------------------------------------------------------- store


def new_experiment_id(now: datetime | None = None) -> str:
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"exp_{moment:%Y%m%dT%H%M%SZ}_{secrets.token_hex(4)}"


def _not_found(experiment_id: str) -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"Experiment {experiment_id!r} does not exist.",
        field="experiment_id",
        recovery="List experiments (GET /api/experiments, bia experiment list) and use an existing ID.",
    )


class ExperimentStore:
    """Revisioned experiment documents under ``<runs_dir>/.projects``; safe across threads and processes."""

    def __init__(self, runs_dir: Path) -> None:
        self.root = runs_dir / PROJECTS_DIR
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = StoreLock(self.root / ".lock")

    # -- paths ------------------------------------------------------------------------

    def directory(self, experiment_id: str) -> Path:
        if not _EXPERIMENT_ID.fullmatch(experiment_id or ""):
            raise _not_found(experiment_id)
        path = self.root / experiment_id
        if not (path / "experiment.json").is_file():
            raise _not_found(experiment_id)
        return path

    def cache_dir(self, experiment_id: str) -> Path:
        path = self.directory(experiment_id) / "cache"
        path.mkdir(exist_ok=True)
        return path

    # -- reads ------------------------------------------------------------------------

    def get(self, experiment_id: str) -> Experiment:
        return self._read(self.directory(experiment_id) / "experiment.json")

    def revision(self, experiment_id: str, revision: int) -> Experiment:
        path = self.directory(experiment_id) / "revisions" / f"{revision:06d}.json"
        if not path.is_file():
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT, f"Revision {revision} of {experiment_id} does not exist.", field="revision"
            )
        return self._read(path)

    def list(self) -> list[ExperimentSummary]:
        summaries = []
        for path in self.root.glob("exp_*/experiment.json"):
            try:
                doc = self._read(path)
            except BiaError:
                logger.warning("skipping unreadable experiment %s", path)
                continue
            summaries.append(
                ExperimentSummary(
                    experiment_id=doc.experiment_id,
                    name=doc.name,
                    revision=doc.revision,
                    updated_at=doc.updated_at,
                    plate_format=doc.plate_format,
                    conditions=len(doc.conditions),
                    wells=len(doc.wells),
                    images=len(doc.images),
                    exclusions=len(doc.exclusions),
                    batch_id=doc.analysis.batch_id,
                )
            )
        return sorted(summaries, key=lambda s: (s.updated_at, s.experiment_id), reverse=True)

    # -- writes -----------------------------------------------------------------------

    def create(
        self,
        request: CreateExperimentRequest,
        client: str | None,
        *,
        images: SetImagesOp | None = None,
        analysis: ExperimentAnalysis | None = None,
    ) -> Experiment:
        now = datetime.now(UTC)
        doc = Experiment(
            experiment_id=new_experiment_id(now),
            name=request.name.strip() or "Experiment",
            revision=1,
            created_at=now,
            updated_at=now,
            client=client,
            plate_format=request.plate_format,
            analysis=analysis if analysis is not None else ExperimentAnalysis(),
        )
        if images is not None:
            _set_images(doc, images)
        with self._locked():
            directory = self.root / doc.experiment_id
            (directory / "revisions").mkdir(parents=True)
            self._write(directory, doc)
        return doc

    def edit(self, experiment_id: str, edit: ExperimentEdit, client: str | None) -> Experiment:
        """Apply ``edit.ops`` atomically on ``edit.expected_revision``; ``REVISION_CONFLICT`` when stale."""
        return self.update(
            experiment_id,
            edit.expected_revision,
            lambda doc, history: [_apply(doc, op, client=client, history=history) for op in edit.ops],
            client,
        )

    def update(
        self,
        experiment_id: str,
        expected_revision: int | None,
        mutate: Callable[[Experiment, Callable[[int], Experiment]], object],
        client: str | None,
    ) -> Experiment:
        """Apply ``mutate`` under the store lock; ``expected_revision=None`` applies it to the newest revision."""
        with self._locked():
            directory = self.directory(experiment_id)
            current = self._read(directory / "experiment.json")
            if expected_revision is not None and current.revision != expected_revision:
                raise BiaError(
                    ErrorCode.REVISION_CONFLICT,
                    f"Experiment {experiment_id} is at revision {current.revision}, not {expected_revision}; "
                    "another client changed it.",
                    field="expected_revision",
                    recovery=f"Reload the experiment (revision {current.revision}) and repeat the edit.",
                )
            doc = current.model_copy(deep=True)
            mutate(doc, lambda revision: self.revision(experiment_id, revision))
            _normalize(doc)
            doc = Experiment.model_validate(doc.model_dump(by_alias=True))  # re-validate the whole document
            if _content(doc) == _content(current):
                return current  # nothing changed: no new revision
            doc.revision = current.revision + 1
            doc.updated_at = datetime.now(UTC)
            doc.client = client
            self._write(directory, doc)
            return doc

    # -- internals --------------------------------------------------------------------

    def _locked(self) -> _Held:
        return _Held(self._lock)

    @staticmethod
    def _read(path: Path) -> Experiment:
        try:
            return Experiment.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BiaError(ErrorCode.INTERNAL, f"Experiment document {path} is unreadable: {exc}") from None

    @staticmethod
    def _write(directory: Path, doc: Experiment) -> None:
        text = json.dumps(doc.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2) + "\n"
        revision_path = directory / "revisions" / f"{doc.revision:06d}.json"
        for target in (revision_path, directory / "experiment.json"):
            temporary = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
            temporary.write_text(text, encoding="utf-8")
            replace_with_retry(temporary, target)


def _content(doc: Experiment) -> dict[str, object]:
    return doc.model_dump(mode="json", exclude={"revision", "updated_at", "client"})


class _Held:
    def __init__(self, lock: StoreLock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        if not self._lock.acquire(_LOCK_TIMEOUT_S):
            raise BiaError(
                ErrorCode.BUSY,
                "Another process is writing an experiment document.",
                retry_after_s=1.0,
                recovery="Retry the call.",
            )

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()
