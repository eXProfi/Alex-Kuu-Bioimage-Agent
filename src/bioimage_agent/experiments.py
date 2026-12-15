"""Plate analysis of an experiment: per-object readouts → per-well table → ``StatsResult`` (task_0014).

Owned by the App. The segmentation of a plate is an ordinary batch
(task_0007): every mapped image is one batch item and one run. This service
reads those runs and never writes into them:

1. **Readouts per run** (cached in the experiment's ``cache/readouts``): object
   area from the run's measurements; with a marker channel, the mean marker
   intensity inside each nucleus, in a ring of ``ring_px`` pixels around it
   (``skimage.segmentation.expand_labels``) and their ratio (nuclear /
   cytoplasmic, the translocation readout); the run's focus score
   (:func:`focus_score`, also used to choose the focal plane of a Z stack).
   The marker plane is read at the run's own t, z and pyramid level.
2. **Per-well table**: objects of all analysed fields of a well pooled; count
   = objects per well, area/marker/ratio = median over objects, positive % =
   share of objects whose nuclear marker intensity exceeds the threshold
   (default: 95th percentile of the objects in the reference wells).
3. **Statistics** (:mod:`stats`) on the per-well values of one metric — the
   well is the unit of analysis; QC rules; dose–response fits; figures and
   exports (:mod:`report`). Results are cached per experiment revision,
   batch state, metric and test family, so the Studio, the CLI and MCP read
   the same files.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import re
import secrets
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from . import report, stats
from .domain.errors import BiaError, ErrorCode
from .domain.types import (
    BatchInfo,
    Comparison,
    Condition,
    DoseResponseFit,
    ExclusionNote,
    Experiment,
    GroupStats,
    OmnibusTest,
    QcCheck,
    RunManifest,
    StatsFiles,
    StatsMetric,
    StatsResult,
    TestFamily,
    WellRow,
    WellTable,
)
from .projects import ExperimentStore, plate_wells, well_position
from .store import replace_with_retry

_RESULT_KEY = re.compile(r"r\d{1,9}-[a-z_]{1,24}-[a-z_]{1,24}-[0-9a-f]{10}")

__all__ = ["EXPORT_NAMES", "METRICS", "RESULT_NAME", "ExperimentAnalyzer", "ExperimentHooks"]

logger = logging.getLogger(__name__)

# Part of the cache key: results computed by an older rule set are recomputed, never served.
RESULT_VERSION = 5  # 5: exposure-invariant focus score (task_0013)
FOCUS_VERSION = 2
EDGE_RATIO_LIMIT = 1.10
POSITIVE_PERCENTILE = 95.0
EXPORT_NAMES: dict[str, str] = {
    "per_well.csv": "text/csv",
    "tidy.csv": "text/csv",
    "objects.csv": "text/csv",
    "methods.txt": "text/plain",
}
FIGURE_TYPES = {"svg": "image/svg+xml", "png": "image/png"}
RESULT_NAME = "result.json"  # the complete StatsResult of a key (readable like the exports)


@dataclass(frozen=True)
class Metric:
    label: str
    object_column: str | None  # per-object column shown in the descriptive (cell-level) figure
    needs_marker: bool


METRICS: dict[str, Metric] = {
    "marker_ratio": Metric("Nuclear/cytoplasmic marker ratio", "marker_ratio", True),
    "marker_mean": Metric("Nuclear marker intensity", "marker_mean", True),
    "colocalization": Metric("Intranuclear Pearson correlation", "colocalization", True),
    "positive_pct": Metric("% marker-positive nuclei", "marker_mean", True),
    "count": Metric("Nuclei per well", None, False),
    "area": Metric("Nuclear area", "area", False),
}


@dataclass
class ExperimentHooks:
    """App operations the analyzer needs (it never reaches the run store or sources directly)."""

    batch: Callable[[str], BatchInfo]
    run: Callable[[str], RunManifest | None]
    labels: Callable[[str], np.ndarray]
    table: Callable[[str], pd.DataFrame]
    read_plane: Callable[[str, int, int, int | Literal["max"], int], np.ndarray]
    version: str


@dataclass
class _Objects:
    frame: pd.DataFrame  # well, field, run_id, label, area, marker_mean, ring_mean, marker_ratio
    focus: dict[str, float]  # run_id → focus score
    runs: dict[str, list[str]]  # well → run IDs
    images: dict[str, int]  # well → mapped images
    batch: BatchInfo | None
    area_unit: Literal["µm²", "px"] | None
    notes: list[str]
    readers: list[str]


def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    if value == 0:
        return 0.0
    return float(f"{value:.{digits}g}")


class ExperimentAnalyzer:
    def __init__(self, store: ExperimentStore, hooks: ExperimentHooks) -> None:
        self._store = store
        self._hooks = hooks
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _lock(self, experiment_id: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(experiment_id, threading.Lock())

    # -- readouts ---------------------------------------------------------------------

    def _readout(self, doc: Experiment, run: RunManifest) -> tuple[pd.DataFrame, float | None]:
        cache = self._store.cache_dir(doc.experiment_id) / "readouts"
        cache.mkdir(exist_ok=True)
        marker = doc.analysis.marker_channel
        second = doc.analysis.second_marker_channel
        ring = doc.analysis.ring_px
        key = f"{run.run_id}-m{'none' if marker is None else marker}-r{ring}"
        if second is not None:
            key += f"-m2{second}"
        table_path, focus_path = cache / f"{key}.csv", cache / f"{run.run_id}-focus{FOCUS_VERSION}.json"
        focus = None
        if focus_path.is_file():
            focus = json.loads(focus_path.read_text(encoding="utf-8")).get("focus")
        if table_path.is_file() and focus_path.is_file():
            cached = pd.read_csv(table_path)
            if "colocalization" not in cached:
                cached["colocalization"] = np.nan
            return cached, focus

        record = run.input
        labels = self._hooks.labels(run.run_id)
        measured = self._hooks.table(run.run_id)
        area_column = "area_um2" if measured["area_um2"].notna().any() else "area_px"
        frame = pd.DataFrame({"label": measured["label"].astype(np.int64), "area": measured[area_column].astype(float)})
        if not focus_path.is_file():
            nuclear = self._hooks.read_plane(
                record.ref, record.plane.t, record.plane.c, record.z_resolved, record.plane.level
            )
            focus = focus_score(nuclear)
            _write_atomic(focus_path, json.dumps({"focus": focus}))
        frame["colocalization"] = np.nan
        if marker is not None and len(frame):
            plane = self._hooks.read_plane(record.ref, record.plane.t, marker, record.z_resolved, record.plane.level)
            if plane.shape != labels.shape:
                raise BiaError(
                    ErrorCode.SOURCE_INVALID,
                    f"The marker plane of {record.ref} has another shape than the labels of {run.run_id}.",
                    field="marker_channel",
                )
            nuclear_mean, ring_mean = _marker_means(labels, plane.astype(np.float64), frame["label"].to_numpy(), ring)
            if second is not None:
                other = self._hooks.read_plane(
                    record.ref, record.plane.t, second, record.z_resolved, record.plane.level
                )
                if other.shape != labels.shape:
                    raise BiaError(ErrorCode.SOURCE_INVALID, "Second marker shape differs from nuclear labels.")
                frame["colocalization"] = _pearson_by_label(labels, plane, other, frame["label"].to_numpy())
            frame["marker_mean"] = nuclear_mean
            frame["ring_mean"] = ring_mean
            with np.errstate(divide="ignore", invalid="ignore"):
                frame["marker_ratio"] = np.where(ring_mean > 0, nuclear_mean / ring_mean, np.nan)
        else:
            frame["marker_mean"] = np.nan
            frame["ring_mean"] = np.nan
            frame["marker_ratio"] = np.nan
        out = io.StringIO()
        frame.to_csv(out, index=False, float_format="%.9g")
        _write_atomic(table_path, out.getvalue())
        return frame, focus

    def _objects(self, doc: Experiment) -> _Objects:
        notes: list[str] = []
        images: dict[str, int] = {}
        for image in doc.images:
            images[image.well] = images.get(image.well, 0) + 1
        batch_id = doc.analysis.batch_id
        if batch_id is None:
            return _Objects(_empty_objects(), {}, {}, images, None, None, notes, [])
        batch = self._hooks.batch(batch_id)
        mapped = {image.ref: image for image in doc.images}
        frames: list[pd.DataFrame] = []
        focus: dict[str, float] = {}
        runs: dict[str, list[str]] = {}
        units: set[str] = set()
        readers: set[str] = set()
        failed = 0
        for item in batch.items:
            image = mapped.get(item.ref)
            if image is None:
                continue
            if item.state != "succeeded" or item.run_id is None:
                failed += item.state in {"failed", "cancelled"}
                continue
            run = self._hooks.run(item.run_id)
            if run is None or run.status != "succeeded":
                failed += 1
                continue
            readers.add(run.input.reader or f"{run.input.format} (reader not recorded)")
            frame, score = self._readout(doc, run)
            units.add("µm²" if run.input.pixel_size is not None else "px")
            frame = frame.assign(well=image.well, field=image.field, run_id=run.run_id)
            frames.append(frame)
            if score is not None:
                focus[run.run_id] = score
            runs.setdefault(image.well, []).append(run.run_id)
        if batch.state in {"queued", "running"}:
            notes.append(
                f"The segmentation batch is {batch.state}: "
                f"{batch.counts.succeeded} of {batch.counts.total} images analysed."
            )
        if failed:
            notes.append(
                f"{failed} image(s) failed segmentation or were cancelled; their wells use the remaining fields."
            )
        if len(units) > 1:
            notes.append("Some images have no pixel size: nuclear areas mix µm² and px; compare areas with care.")
        area_unit: Literal["µm²", "px"] | None = "µm²" if units == {"µm²"} else ("px" if units else None)
        frame = pd.concat(frames, ignore_index=True) if frames else _empty_objects()
        return _Objects(frame, focus, runs, images, batch, area_unit, notes, sorted(readers))

    # -- per-well table ---------------------------------------------------------------

    def _threshold(self, doc: Experiment, objects: _Objects) -> float | None:
        if doc.analysis.positive_threshold is not None:
            return doc.analysis.positive_threshold
        if doc.analysis.marker_channel is None or doc.reference_condition is None:
            return None
        excluded = {e.well for e in doc.exclusions}
        reference_wells = {
            w.well for w in doc.wells if w.condition == doc.reference_condition and w.well not in excluded
        }
        values = objects.frame.loc[objects.frame["well"].isin(reference_wells), "marker_mean"].dropna()
        return float(np.percentile(values, POSITIVE_PERCENTILE)) if len(values) else None

    def _rows(self, doc: Experiment, objects: _Objects, threshold: float | None) -> list[WellRow]:
        assigned = {w.well: w for w in doc.wells}
        excluded = {e.well: e.reason for e in doc.exclusions}
        groups = dict(tuple(objects.frame.groupby("well"))) if len(objects.frame) else {}
        wells = [w for w in plate_wells(doc.plate_format) if w in assigned or w in objects.images or w in excluded]
        rows: list[WellRow] = []
        for well in wells:
            frame = groups.get(well)
            run_ids = objects.runs.get(well, [])
            analysed = len(run_ids)
            row = WellRow(
                well=well,
                condition=assigned[well].condition if well in assigned else None,
                replicate=assigned[well].replicate if well in assigned else None,
                excluded=well in excluded,
                exclusion_reason=excluded.get(well),
                images=objects.images.get(well, 0),
                analysed_images=analysed,
                run_ids=run_ids,
            )
            if analysed:
                count = 0 if frame is None else len(frame)
                row.count = float(count)
                scores = [objects.focus[r] for r in run_ids if r in objects.focus]
                row.focus = _round(float(np.median(scores))) if scores else None
                if count:
                    row.area = _round(_median(frame["area"]))
                    row.marker_mean = _round(_median(frame["marker_mean"]))
                    row.marker_ratio = _round(_median(frame["marker_ratio"]))
                    row.colocalization = _round(_median(frame["colocalization"]))
                    marker = frame["marker_mean"].dropna()
                    if threshold is not None and len(marker):
                        row.positive_pct = _round(100.0 * float(np.mean(marker.to_numpy() > threshold)))
            rows.append(row)
        return rows

    def well_table(self, doc: Experiment) -> WellTable:
        with self._lock(doc.experiment_id):
            objects = self._objects(doc)
            threshold = self._threshold(doc, objects)
            return WellTable(
                experiment_id=doc.experiment_id,
                revision=doc.revision,
                batch_id=doc.analysis.batch_id,
                area_unit=objects.area_unit,
                positive_threshold=_round(threshold),
                rows=self._rows(doc, objects, threshold),
            )

    # -- statistics -------------------------------------------------------------------

    def stats(self, doc: Experiment, metric: StatsMetric | None, family: TestFamily) -> StatsResult:
        if doc.analysis.batch_id is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Experiment {doc.experiment_id} has not been analysed yet.",
                field="experiment_id",
                recovery="Map the plate images and start the analysis (Analyze plate, bia experiment analyze).",
            )
        default: StatsMetric = "marker_ratio" if doc.analysis.marker_channel is not None else "count"
        chosen = metric or (doc.analysis.preset.metric if doc.analysis.preset else default)
        if chosen == "colocalization" and doc.analysis.second_marker_channel is None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Colocalization requires two marker channels.", field="metric")
        if METRICS[chosen].needs_marker and doc.analysis.marker_channel is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The metric {chosen} needs a marker channel; the experiment has none.",
                field="metric",
                recovery="Set the marker channel of the analysis, or use count or area.",
            )
        with self._lock(doc.experiment_id):
            batch = self._hooks.batch(doc.analysis.batch_id)
            state = "|".join(f"{i.ref}={i.run_id}:{i.state}" for i in batch.items)
            digest = hashlib.sha256(
                f"{RESULT_VERSION}|{doc.revision}|{chosen}|{family}|{batch.batch_id}|{state}".encode()
            ).hexdigest()
            key = f"r{doc.revision}-{chosen}-{family}-{digest[:10]}"
            directory = self._store.cache_dir(doc.experiment_id) / "stats" / key
            result_path = directory / RESULT_NAME
            if result_path.is_file():
                return StatsResult.model_validate_json(result_path.read_text(encoding="utf-8"))
            objects = self._objects(doc)
            threshold = self._threshold(doc, objects)
            rows = self._rows(doc, objects, threshold)
            result = self._compute(doc, objects, rows, threshold, chosen, family, key, directory)
            _write_atomic(result_path, result.model_dump_json(by_alias=True))
            return result

    def file_path(self, experiment_id: str, key: str, name: str) -> Path:
        """A figure or export of a cached result (``key`` from its resource links)."""
        allowed = set(EXPORT_NAMES) | {RESULT_NAME} | {f"{f}.{t}" for f in report.FIGURE_NAMES for t in FIGURE_TYPES}
        allowed |= {f"{name}.svg" for name in report.SCREEN_NAMES}
        allowed.update(report.DOCUMENT_NAMES)
        if name not in allowed:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown experiment file {name!r}.", field="name")
        if not _RESULT_KEY.fullmatch(key):
            raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown result key {key!r}.", field="key")
        path = self._store.cache_dir(experiment_id) / "stats" / key / name
        if name in report.DOCUMENT_NAMES and not path.is_file():
            with self._lock(experiment_id):
                result_path = path.with_name(RESULT_NAME)
                if not path.is_file() and result_path.is_file():
                    result = StatsResult.model_validate_json(result_path.read_text(encoding="utf-8"))
                    doc = self._store.revision(experiment_id, result.revision)
                    _write_atomic(path, report.render_document(path, doc.name, result))
        if not path.is_file():
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The file {name} of result {key} is not available.",
                field="key",
                recovery="Compute the statistics again (experiment_stats) and use its links.",
            )
        return path

    def _compute(
        self,
        doc: Experiment,
        objects: _Objects,
        rows: list[WellRow],
        threshold: float | None,
        metric: StatsMetric,
        family: TestFamily,
        key: str,
        directory: Path,
    ) -> StatsResult:
        spec = METRICS[metric]
        unit = objects.area_unit if metric == "area" else ("%" if metric == "positive_pct" else None)
        label = f"{spec.label} ({unit})" if unit else spec.label
        by_condition: dict[str, list[WellRow]] = {}
        for row in rows:
            if row.condition is not None and not row.excluded and getattr(row, metric) is not None:
                by_condition.setdefault(row.condition, []).append(row)
        excluded_count: dict[str, int] = {}
        for row in rows:
            if row.condition is not None and row.excluded:
                excluded_count[row.condition] = excluded_count.get(row.condition, 0) + 1
        values = {
            cid: np.array([getattr(r, metric) for r in group], dtype=float) for cid, group in by_condition.items()
        }
        object_counts = {cid: int(sum(r.count or 0 for r in group)) for cid, group in by_condition.items()}
        notes = [
            "Unit of analysis: the well (not the cell), to avoid pseudoreplication; cell-level values are "
            "shown descriptively and are not tested.",
            *objects.notes,
        ]
        groups: list[GroupStats] = []
        for condition in doc.conditions:
            data = values.get(condition.id, np.array([]))
            n = int(data.size)
            tested = n >= stats.MIN_WELLS
            groups.append(
                GroupStats(
                    condition=condition.id,
                    name=condition.name,
                    n_wells=n,
                    n_excluded=excluded_count.get(condition.id, 0),
                    n_objects=object_counts.get(condition.id, 0),
                    median=_round(float(np.median(data))) if n else None,
                    q1=_round(float(np.percentile(data, 25))) if n else None,
                    q3=_round(float(np.percentile(data, 75))) if n else None,
                    mean=_round(float(np.mean(data))) if n else None,
                    sd=_round(float(np.std(data, ddof=1))) if n > 1 else None,
                    tested=tested,
                    reason=None if tested else f"{n} analysed well(s); tests need at least {stats.MIN_WELLS}.",
                )
            )
        tested_values = {g.condition: values[g.condition] for g in groups if g.tested}
        reference = doc.reference_condition
        omnibus = None
        comparisons: list[Comparison] = []
        if reference is None or reference not in tested_values:
            notes.append("No inference: the reference condition needs at least 3 analysed wells.")
        elif len(tested_values) < 2:
            notes.append("No inference: at least two conditions need 3 or more analysed wells.")
        else:
            test, pairs, extra = stats.compare_to_reference(tested_values, reference, family)
            notes.extend(extra)
            if test is not None:
                name, statistic, df1, df2, p = test
                rounded = (_round(statistic), _round(df1), _round(p))
                if None in rounded or (df2 is not None and _round(df2) is None):
                    # stats refuses undefined tests; a non-finite value here is never reported as a number
                    notes.append("No inference: the omnibus test is undefined for these wells.")
                    pairs = []
                else:
                    omnibus = OmnibusTest(
                        test=name,  # type: ignore[arg-type]
                        statistic=rounded[0],  # type: ignore[arg-type]
                        df1=rounded[1],  # type: ignore[arg-type]
                        df2=_round(df2),
                        p_value=rounded[2],  # type: ignore[arg-type]
                        groups=len(tested_values),
                    )
            names = {c.id: c.name for c in doc.conditions}
            ref_values = tested_values[reference]
            skipped: list[str] = []
            for pair in pairs:
                data = tested_values[pair.name]
                delta = stats.cliffs_delta(data, ref_values)
                numbers = (
                    _round(float(np.median(data) - np.median(ref_values))),
                    _round(delta),
                    _round(pair.p_value),
                    _round(pair.p_adjusted),
                )
                if None in numbers:
                    skipped.append(names[pair.name])
                    continue
                median_difference, cliffs, p_value, p_adjusted = numbers
                comparisons.append(
                    Comparison(
                        condition=pair.name,
                        name=names[pair.name],
                        reference=reference,
                        n=int(data.size),
                        n_reference=int(ref_values.size),
                        median_difference=median_difference,  # type: ignore[arg-type]
                        cliffs_delta=cliffs,  # type: ignore[arg-type]
                        magnitude=stats.effect_magnitude(delta),  # type: ignore[arg-type]
                        p_value=p_value,  # type: ignore[arg-type]
                        p_adjusted=p_adjusted,  # type: ignore[arg-type]
                        significance=stats.significance(pair.p_adjusted),  # type: ignore[arg-type]
                    )
                )
            if skipped:
                notes.append(f"No comparison reported for {', '.join(skipped)}: the test value is undefined.")
        fits, dose_points = self._dose_response(doc, by_condition, metric, notes)
        qc = _qc_checks(doc, rows, metric)
        exclusions = [ExclusionNote(well=e.well, reason=e.reason) for e in doc.exclusions]
        wells_total = len(doc.wells)
        wells_analysed = sum(len(g) for g in by_condition.values())
        result = StatsResult(
            experiment_id=doc.experiment_id,
            revision=doc.revision,
            batch_id=doc.analysis.batch_id,
            metric=metric,
            metric_label=label,
            metric_unit=unit,
            test_family=family,
            correction="holm" if family == "kruskal_dunn" else "games_howell",
            reference=reference,
            wells_total=wells_total,
            wells_analysed=wells_analysed,
            positive_threshold=_round(threshold) if metric == "positive_pct" else None,
            groups=groups,
            omnibus=omnibus,
            comparisons=comparisons,
            dose_response=fits,
            qc=qc,
            exclusions=exclusions,
            notes=notes,
            methods_text="",
            files=StatsFiles(key=key, uri="", url="", figures=[], exports=[]),
        )
        result.methods_text = methods_text(doc, result, objects, self._hooks)
        object_values: dict[str, np.ndarray] = {}
        if spec.object_column is not None and len(objects.frame):
            kept = {r.well: r.condition for r in rows if r.condition is not None and not r.excluded}
            frame = objects.frame[objects.frame["well"].isin(kept)]
            for well_condition, part in frame.groupby(frame["well"].map(kept)):
                column = part[spec.object_column].dropna().to_numpy(dtype=float)
                object_values[str(well_condition)] = column
        object_label = METRICS["marker_mean" if metric == "positive_pct" else metric].label
        if metric == "area" and objects.area_unit:
            object_label = f"{object_label} ({objects.area_unit})"
        directory.mkdir(parents=True, exist_ok=True)
        written = report.render_figures(
            directory,
            conditions=doc.conditions,
            well_values=values,
            comparisons=comparisons,
            reference=reference,
            rows=rows,
            metric=metric,
            metric_label=label,
            plate_format=doc.plate_format,
            dose_points=dose_points,
            fits=fits,
            object_values=object_values,
            object_label=object_label,
        )
        _write_exports(directory, doc, rows, objects, result, threshold)
        base = f"experiments/{doc.experiment_id}/files/{key}/"
        result.files = StatsFiles(
            key=key,
            uri=f"bia://{base}",
            url=f"/api/{base}",
            figures=[name for name in written if not name.startswith("screen_")],
            exports=[*EXPORT_NAMES, *report.DOCUMENT_NAMES],
            screen=[name for name in written if name.startswith("screen_")],
        )
        return result

    def _dose_response(
        self, doc: Experiment, by_condition: dict[str, list[WellRow]], metric: StatsMetric, notes: list[str]
    ) -> tuple[list[DoseResponseFit], list[report.DosePoint]]:
        compounds: dict[str, list[Condition]] = {}
        for condition in doc.conditions:
            if condition.compound and condition.concentration and condition.concentration > 0:
                compounds.setdefault(condition.compound, []).append(condition)
        fits: list[DoseResponseFit] = []
        points: list[report.DosePoint] = []
        for compound, conditions in compounds.items():
            units = {c.unit for c in conditions}
            if len({c.concentration for c in conditions}) < 2:
                continue
            if len(units) > 1:
                notes.append(
                    f"{compound}: concentrations use several units ({', '.join(sorted(map(str, units)))}); no fit."
                )
                continue
            doses = [
                stats.Dose(float(c.concentration or 0), float(getattr(row, metric)))
                for c in conditions
                for row in by_condition.get(c.id, [])
            ]
            points += [report.DosePoint(compound, d.concentration, d.value) for d in doses]
            fit = stats.fit_four_parameter(doses)
            fits.append(
                DoseResponseFit(
                    compound=compound,
                    unit=next(iter(units)),
                    ic50=_round(fit.ic50),
                    ci_low=_round(fit.ci_low),
                    ci_high=_round(fit.ci_high),
                    log10_ic50_se=_round(fit.log10_ic50_se),
                    hill=_round(fit.hill),
                    top=_round(fit.top),
                    bottom=_round(fit.bottom),
                    r_squared=_round(fit.r_squared),
                    n_wells=fit.n_wells,
                    n_concentrations=fit.n_concentrations,
                    ci_method="Wald CI of log10 IC50 (asymptotic SE, t with n−4 df), back-transformed",
                    message=fit.message,
                )
            )
        return fits, points


# --------------------------------------------------------------------------- helpers


def _empty_objects() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "well": pd.Series([], dtype=str),
            "field": pd.Series([], dtype=np.int64),
            "run_id": pd.Series([], dtype=str),
            "label": pd.Series([], dtype=np.int64),
            "area": pd.Series([], dtype=float),
            "marker_mean": pd.Series([], dtype=float),
            "ring_mean": pd.Series([], dtype=float),
            "marker_ratio": pd.Series([], dtype=float),
            "colocalization": pd.Series([], dtype=float),
        }
    )


def _median(series: pd.Series) -> float | None:
    data = series.dropna()
    return float(np.median(data.to_numpy(dtype=float))) if len(data) else None


def focus_score(plane: np.ndarray) -> float:
    """Exposure-invariant spatial sharpness: chooses the focal plane of a stack and drives Experiment QC.

    Defocus removes fine detail and lowers contrast, so a plane is never rescaled
    by its own intensity range (such a stretch amplifies the noise of a blurred
    plane until it outscores the focused one). The 1st percentile is removed as
    background and a square root stabilises the shot-noise variance, so the
    brightest objects do not dominate. The variance of a Laplacian of Gaussian
    (σ = 1 px, which suppresses single-pixel noise) is divided by the squared
    mean of that signal: multiplying the image by a gain or adding an offset
    leaves the score unchanged, while blur lowers it. 0 for an empty plane.
    """
    from scipy import ndimage

    data = plane.astype(np.float64)
    background = float(np.percentile(data, 1.0))
    signal = np.sqrt(np.clip(data - background, 0.0, None))
    level = float(signal.mean())
    if not math.isfinite(level) or level <= 0:
        return 0.0
    return float(ndimage.gaussian_laplace(signal, 1.0).var() / level**2)


def _pearson_by_label(labels: np.ndarray, first: np.ndarray, second: np.ndarray, ids: np.ndarray) -> np.ndarray:
    from scipy import ndimage

    valid = (labels > 0) & np.isfinite(first) & np.isfinite(second)
    if not valid.any():
        return np.full(len(ids), np.nan)
    regions = labels[valid]
    x, y = first[valid].astype(float), second[valid].astype(float)
    x -= x.mean()
    y -= y.mean()

    def sums(values: np.ndarray) -> np.ndarray:
        return np.asarray(ndimage.sum_labels(values, regions, ids), dtype=float)

    count = sums(np.ones_like(x))
    with np.errstate(divide="ignore", invalid="ignore"):
        sx, sy = sums(x), sums(y)
        vx, vy = sums(x * x) - sx * sx / count, sums(y * y) - sy * sy / count
        value = (sums(x * y) - sx * sy / count) / np.sqrt(vx * vy)
    return np.where((count >= 2) & (vx > 0) & (vy > 0), np.clip(value, -1, 1), np.nan)


def _marker_means(
    labels: np.ndarray, marker: np.ndarray, ids: np.ndarray, ring_px: int
) -> tuple[np.ndarray, np.ndarray]:
    from scipy import ndimage
    from skimage.segmentation import expand_labels

    nuclear = np.asarray(ndimage.mean(marker, labels=labels, index=ids), dtype=float)
    expanded = expand_labels(labels, distance=ring_px)
    ring_labels = np.where(labels == 0, expanded, 0)
    counts = np.asarray(ndimage.sum(np.ones_like(marker), labels=ring_labels, index=ids), dtype=float)
    sums = np.asarray(ndimage.sum(marker, labels=ring_labels, index=ids), dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ring = np.where(counts > 0, sums / counts, np.nan)
    return nuclear, ring


def _write_atomic(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        if isinstance(content, bytes):
            temporary.write_bytes(content)
        else:
            temporary.write_text(content, encoding="utf-8", newline="\n")
        replace_with_retry(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _flagged(flagged: Sequence[str], excluded: set[str]) -> tuple[list[str], str]:
    """(flagged wells still included, sentence naming the flagged wells already excluded)."""
    done = [w for w in flagged if w in excluded]
    open_ = [w for w in flagged if w not in excluded]
    note = f" Already excluded: {', '.join(done)}." if done else ""
    return open_, note


def _qc_checks(doc: Experiment, rows: Sequence[WellRow], metric: str) -> list[QcCheck]:
    """QC over all analysed wells (the fences do not move when a well is excluded); a check warns only
    while a flagged well is still included."""
    analysed = [r for r in rows if r.analysed_images > 0]
    excluded = {r.well for r in rows if r.excluded}
    checks: list[QcCheck] = []
    focus = {r.well: r.focus for r in analysed if r.focus is not None}
    if len(focus) >= 4:
        median, bound, low = stats.robust_low_outliers(focus)  # type: ignore[arg-type]
        pending, note = _flagged(low, excluded)
        checks.append(
            QcCheck(
                id="focus",
                status="warn" if pending else "pass",
                value=_round(median),
                threshold=f"focus ≥ median − 3·MAD = {bound:.4g}",
                detail=f"Median focus {median:.4g}, range {min(focus.values()):.4g}–{max(focus.values()):.4g}; "
                f"{len(low)} of {len(focus)} wells below the bound (suggested for exclusion).{note}",
                wells=pending,
            )
        )
    else:
        checks.append(
            QcCheck(
                id="focus", status="unavailable", threshold="needs 4 analysed wells", detail="Too few analysed wells."
            )
        )
    counts = {r.well: r.count for r in analysed if r.count is not None}
    if len(counts) >= 4:
        median, low_fence, high_fence, outliers = stats.tukey_far_outliers(counts)  # type: ignore[arg-type]
        pending, note = _flagged(outliers, excluded)
        checks.append(
            QcCheck(
                id="count_outliers",
                status="warn" if pending else "pass",
                value=_round(median),
                threshold=f"Q1 − 3·IQR ≤ nuclei ≤ Q3 + 3·IQR ({low_fence:.4g}–{high_fence:.4g})",
                detail=f"Median {median:.4g} nuclei per well; {len(outliers)} of {len(counts)} wells outside.{note}",
                wells=pending,
            )
        )
    else:
        checks.append(
            QcCheck(
                id="count_outliers",
                status="unavailable",
                threshold="needs 4 analysed wells",
                detail="Too few analysed wells.",
            )
        )
    checks.append(_edge_effect(doc, rows, metric))
    return checks


def _edge_effect(doc: Experiment, rows: Sequence[WellRow], metric: str) -> QcCheck:
    from .domain.types import PLATE_FORMATS

    n_rows, n_cols = PLATE_FORMATS[doc.plate_format]
    by_condition: dict[str, list[WellRow]] = {}
    for row in rows:
        if row.condition is not None and not row.excluded and getattr(row, metric) is not None:
            by_condition.setdefault(row.condition, []).append(row)
    edge, interior = [], []
    for group in by_condition.values():
        median = float(np.median([getattr(r, metric) for r in group]))
        if median == 0:
            continue
        for row in group:
            r, c = well_position(row.well)
            normalised = getattr(row, metric) / median
            (edge if r in (0, n_rows - 1) or c in (0, n_cols - 1) else interior).append(normalised)
    threshold = f"{1 / EDGE_RATIO_LIMIT:.2f} ≤ periphery/centre ≤ {EDGE_RATIO_LIMIT:.2f}"
    if len(edge) < 3 or len(interior) < 3:
        return QcCheck(
            id="edge_effect",
            status="unavailable",
            threshold=threshold,
            detail="Needs at least 3 edge and 3 interior wells of conditions with several wells.",
        )
    ratio = float(np.median(edge) / np.median(interior))
    ok = 1 / EDGE_RATIO_LIMIT <= ratio <= EDGE_RATIO_LIMIT
    return QcCheck(
        id="edge_effect",
        status="pass" if ok else "warn",
        value=_round(ratio, 4),
        threshold=threshold,
        detail=f"Median of edge wells / interior wells after dividing each well by its condition median: {ratio:.3f} "
        f"({len(edge)} edge, {len(interior)} interior wells).",
    )


def _fmt_p(p: float) -> str:
    return "p < 0.0001" if p < 1e-4 else f"p = {p:.3g}"


def methods_text(doc: Experiment, result: StatsResult, objects: _Objects, hooks: ExperimentHooks) -> str:
    """The Methods and statistics paragraph, generated from the document, runs and the result."""
    import scipy

    parts: list[str] = []
    analysis = doc.analysis
    engine = None
    for run_ids in objects.runs.values():
        if run_ids:
            engine = hooks.run(run_ids[0])
            break
    images = sum(len(r) for r in objects.runs.values())
    if engine is not None and engine.engine is not None:
        e = engine.engine
        diameter = e.effective_params.get("diameter_px") or engine.params.diameter_px
        dia = f", diameter {diameter:g} px" if isinstance(diameter, int | float) else ""
        channel = engine.input.channel_name or f"channel {engine.input.plane.c}"
        parts.append(
            f"Nuclei were segmented in {channel} with the {e.name} engine ({e.version}; model {e.model_id}{dia}) "
            f"in {images} images of plate “{doc.name}” ({doc.plate_format}-well, layout revision {doc.revision}, "
            f"batch {result.batch_id})."
        )
        model_version = e.model_version or (e.model.version if e.model else "not recorded")
        parts.append(f"Image reader: {'; '.join(objects.readers)}. Model version: {model_version}.")
        requested = engine.params.model_dump(mode="json")
        settings = {key: e.effective_params.get(key, value) for key, value in requested.items()}
        parameters = ", ".join(f"{key}={value}" for key, value in settings.items() if value is not None)
        parts.append(f"Segmentation parameters: {parameters}.")
    if analysis.preset is not None:
        parts.append(f"Analysis preset: {analysis.preset.id} v{analysis.preset.version}.")
    if analysis.second_marker_channel is not None:
        parts.append(
            f"Pearson correlation of channels {analysis.marker_channel} and {analysis.second_marker_channel} "
            "was measured within each nucleus using paired finite pixels, omitting constant signals."
        )
    if analysis.marker_channel is not None:
        parts.append(
            f"The marker (channel {analysis.marker_channel}) was measured as the mean intensity inside each nucleus "
            f"and in a {analysis.ring_px}-pixel cytoplasmic ring around it; their ratio is the "
            "nuclear/cytoplasmic ratio."
        )
    positive = "the percentage of marker-positive nuclei"
    if result.positive_threshold is not None:
        positive = f"the percentage of nuclei whose nuclear marker intensity exceeded {result.positive_threshold:.4g}"
        if doc.analysis.positive_threshold is None:
            positive += " (95th percentile of the reference wells)"
    aggregation = {
        "count": "the number of nuclei per well",
        "positive_pct": positive,
    }.get(result.metric, "the median over the nuclei of each well")
    parts.append(
        f"{result.metric_label} was computed per well as {aggregation}; the well is the unit of analysis "
        f"({result.wells_analysed} wells in {sum(1 for g in result.groups if g.n_wells)} conditions)."
    )
    if result.exclusions:
        listed = "; ".join(f"{e.well} ({e.reason})" for e in result.exclusions)
        count = len(result.exclusions)
        verb = "well was" if count == 1 else "wells were"
        parts.append(f"{count} {verb} excluded before analysis: {listed}.")
    else:
        parts.append("No wells were excluded.")
    names = {c.id: c.name for c in doc.conditions}
    if result.omnibus is not None and result.reference:
        o = result.omnibus
        if o.test == "kruskal_wallis":
            parts.append(
                f"Conditions were compared by a Kruskal–Wallis test (H = {o.statistic:.3g}, df = {o.df1:g}, "
                f"{_fmt_p(o.p_value)}) followed by Dunn's test against {names.get(result.reference, result.reference)} "
                f"with Holm correction for {len(result.comparisons)} comparisons."
            )
        else:
            parts.append(
                f"Conditions were compared by Welch's ANOVA (F = {o.statistic:.3g}, df = {o.df1:g}, {o.df2:.3g}, "
                f"{_fmt_p(o.p_value)}) followed by Games–Howell comparisons against "
                f"{names.get(result.reference, result.reference)}."
            )
        parts.append("Effect sizes are Cliff's delta; significance at α = 0.05 on adjusted p-values.")
    if result.omnibus is None:
        parts.append(f"No omnibus test was calculated (selected family: {result.test_family}).")
    small = [g.name for g in result.groups if not g.tested and g.n_wells]
    if small:
        parts.append(f"Conditions with fewer than 3 wells were described only ({', '.join(small[:6])}).")
    for fit in result.dose_response:
        if fit.ic50 is not None and fit.ci_low is not None and fit.ci_high is not None:
            parts.append(
                f"{fit.compound}: a four-parameter logistic fit (nonlinear least squares, {fit.n_wells} wells, "
                f"{fit.n_concentrations} concentrations) gave IC50 = {fit.ic50:#.3g} {fit.unit or ''} "
                f"(95 % CI {fit.ci_low:#.3g}–{fit.ci_high:#.3g}, Wald interval of log10 IC50)."
            )
    parts.append(f"Analysis: Bioimage Agent Studio {hooks.version}, SciPy {scipy.__version__}, NumPy {np.__version__}.")
    return " ".join(part.replace("  ", " ") for part in parts)


def _write_exports(
    directory: Path,
    doc: Experiment,
    rows: Sequence[WellRow],
    objects: _Objects,
    result: StatsResult,
    threshold: float | None,
) -> None:
    by_id = {c.id: c for c in doc.conditions}
    fields = ["well", "row", "column", "condition", "compound", "concentration", "unit", "replicate", "excluded",
              "exclusion_reason", "images", "analysed_images", "count", "area", "marker_mean", "marker_ratio",
        "positive_pct", "focus", "colocalization"]  # fmt: skip
    per_well = io.StringIO()
    writer = csv.writer(per_well, lineterminator="\n")
    writer.writerow(fields)
    tidy = io.StringIO()
    tidy_writer = csv.writer(tidy, lineterminator="\n")
    tidy_writer.writerow(
        [
            "experiment_id",
            "revision",
            "well",
            "row",
            "column",
            "condition",
            "compound",
            "concentration",
            "unit",
            "replicate",
            "excluded",
            "exclusion_reason",
            "metric",
            "value",
            "n_objects",
        ]
    )
    for row in rows:
        condition = by_id.get(row.condition) if row.condition else None
        r, c = well_position(row.well)
        base = [
            row.well,
            chr(ord("A") + r),
            c + 1,
            condition.name if condition else "",
            (condition.compound or "") if condition else "",
            _cell(condition.concentration if condition else None),
            (condition.unit or "") if condition else "",
            _cell(row.replicate),
            "true" if row.excluded else "false",
            row.exclusion_reason or "",
        ]
        readouts = ("count", "area", "marker_mean", "marker_ratio", "positive_pct", "focus", "colocalization")
        writer.writerow([*base, row.images, row.analysed_images, *(_cell(getattr(row, m)) for m in readouts)])
        if row.condition is None:
            continue
        for metric in METRICS:
            value = getattr(row, metric)
            if value is None:
                continue
            tidy_writer.writerow(
                [
                    doc.experiment_id,
                    doc.revision,
                    row.well,
                    chr(ord("A") + r),
                    c + 1,
                    *base[3:10],
                    metric,
                    _cell(value),
                    _cell(row.count),
                ]
            )
    _write_atomic(directory / "per_well.csv", per_well.getvalue())
    _write_atomic(directory / "tidy.csv", tidy.getvalue())
    conditions = {w.well: w.condition for w in doc.wells}
    excluded = {e.well for e in doc.exclusions}
    frame = objects.frame.assign(
        condition=objects.frame["well"].map(lambda w: by_id[conditions[w]].name if w in conditions else ""),
        excluded=objects.frame["well"].map(lambda w: "true" if w in excluded else "false"),
    )
    if threshold is not None:
        frame = frame.assign(positive=(frame["marker_mean"] > threshold).map({True: "true", False: "false"}))
    out = io.StringIO()
    frame.to_csv(out, index=False, float_format="%.6g", lineterminator="\n")
    _write_atomic(directory / "objects.csv", out.getvalue())
    _write_atomic(directory / "methods.txt", result.methods_text + "\n")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)
