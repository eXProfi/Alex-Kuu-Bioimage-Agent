"""Rule-based QC findings over one run's labels and measurement table.

Pure computation, recomputed on read (specification, "Outcome cards"). Rules,
with ``median`` the median ``area_px`` of all objects in the run:

* ``over_split_candidate`` (warning): adjacent labels (8-connectivity) each
  smaller than 0.7 × median whose union has solidity ≥ 0.9. Qualifying pairs
  are grouped into clusters, most convex pair first; a pair joins two groups
  only while the whole cluster keeps solidity ≥ 0.9, so a chain of convex pairs
  that bends into a non-convex shape stays several findings. One finding per cluster.
* ``under_merge_candidate`` (warning): area > 2.5 × median and solidity < 0.85.
* ``tiny`` (warning): area < 0.25 × median, except labels of an over-split
  cluster: that finding already suggests merging them, and deleting a fragment
  first would cut a gap through the object.
* ``low_contrast`` (warning): mean intensity below the 5th percentile of object
  means and below 1.2 × the local background, the median intensity of
  unlabelled pixels within a ring around the object. Evaluated only when the raw
  ``intensity`` plane is passed, because the table carries no background value.
* ``border`` (info): the object touches the plane border.

Each finding names one suggested ``action`` for the Studio's correction tools: ``merge``
(over-split), ``split`` (under-merge), ``delete`` (tiny), ``ignore`` (low contrast and border:
a judgement call that changes no pixel unless the user deletes the object), and a short
``metric`` with the measurement that triggered the rule (e.g. ``3 labels``, ``9 px``).

Findings are ordered by flag (the order above), then by their first label.
Boxes are ``(min_x, min_y, max_x, max_y)`` in level-0 pixels: analysis-pixel
bounds (max exclusive) multiplied by ``downsample``. Messages and suggestions
are short factual English sentences; interfaces localise by ``flag``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable

import numpy as np
import pandas as pd

from .domain.errors import BiaError, ErrorCode
from .domain.types import QcFinding, QcFlag

Box = tuple[int, int, int, int]
Level0 = Callable[[Box], tuple[float, float, float, float]]

FLAG_ORDER: tuple[QcFlag, ...] = ("over_split_candidate", "under_merge_candidate", "tiny", "low_contrast", "border")

OVER_SPLIT_PART_FRACTION = 0.7
OVER_SPLIT_MIN_SOLIDITY = 0.9
UNDER_MERGE_AREA_FACTOR = 2.5
UNDER_MERGE_MAX_SOLIDITY = 0.85
TINY_AREA_FRACTION = 0.25
LOW_CONTRAST_PERCENTILE = 5.0
LOW_CONTRAST_BACKGROUND_FACTOR = 1.2

_REQUIRED_COLUMNS = (
    "label",
    "area_px",
    "solidity",
    "equivalent_diameter_px",
    "mean_intensity",
    "touches_border",
    "bbox_min_x_px",
    "bbox_min_y_px",
    "bbox_max_x_px",
    "bbox_max_y_px",
)


def qc_findings(
    labels: np.ndarray,
    table: pd.DataFrame,
    *,
    downsample: float,
    intensity: np.ndarray | None = None,
) -> list[QcFinding]:
    """Evaluate every QC rule; ``intensity`` (the raw analysis plane) enables ``low_contrast``."""
    downsample = _validate(labels, table, downsample, intensity)
    if table.empty:
        return []
    rows = table.set_index("label", drop=False)
    areas = rows["area_px"].to_numpy(dtype=np.float64)
    median = float(np.median(areas))
    boxes: dict[int, Box] = {
        int(r.label): (int(r.bbox_min_x_px), int(r.bbox_min_y_px), int(r.bbox_max_x_px), int(r.bbox_max_y_px))
        for r in rows[["label", "bbox_min_x_px", "bbox_min_y_px", "bbox_max_x_px", "bbox_max_y_px"]].itertuples()
    }

    def level0(box: Box) -> tuple[float, float, float, float]:
        return (box[0] * downsample, box[1] * downsample, box[2] * downsample, box[3] * downsample)

    findings: list[QcFinding] = []
    over_split = _over_split(labels, rows, median, boxes, level0)
    findings.extend(over_split)
    in_cluster = {label for finding in over_split for label in finding.labels}

    for row in rows.itertuples(index=False):
        if row.area_px > UNDER_MERGE_AREA_FACTOR * median and row.solidity < UNDER_MERGE_MAX_SOLIDITY:
            findings.append(
                QcFinding(
                    flag="under_merge_candidate",
                    labels=[int(row.label)],
                    message=(
                        f"Object #{row.label} has area {row.area_px} px ({row.area_px / median:.1f} times the median "
                        f"{median:g} px) and solidity {row.solidity:.2f}; it may contain several nuclei."
                    ),
                    suggestion="Split it, or lower diameter_px and re-run.",
                    action="split",
                    metric=f"{row.area_px / median:.1f}× median area, solidity {row.solidity:.2f}",
                    severity="warning",
                    bbox=level0(boxes[int(row.label)]),
                )
            )

    for row in rows.itertuples(index=False):
        if row.area_px < TINY_AREA_FRACTION * median and int(row.label) not in in_cluster:
            findings.append(
                QcFinding(
                    flag="tiny",
                    labels=[int(row.label)],
                    message=(
                        f"Object #{row.label} has area {row.area_px} px, below 25% of the median object area "
                        f"({median:g} px)."
                    ),
                    suggestion="Check whether it is debris or a fragment; delete it or raise min_size_px.",
                    action="delete",
                    metric=f"{row.area_px} px",
                    severity="warning",
                    bbox=level0(boxes[int(row.label)]),
                )
            )

    if intensity is not None:
        findings.extend(_low_contrast(labels, intensity, rows, boxes, level0))

    for row in rows.itertuples(index=False):
        if int(row.touches_border) == 1:
            findings.append(
                QcFinding(
                    flag="border",
                    labels=[int(row.label)],
                    message=f"Object #{row.label} touches the image border; its size and shape are truncated.",
                    suggestion="Exclude border objects from size and shape statistics.",
                    action="ignore",
                    metric="edge touch",
                    severity="info",
                    bbox=level0(boxes[int(row.label)]),
                )
            )

    rank = {flag: i for i, flag in enumerate(FLAG_ORDER)}
    findings.sort(key=lambda f: (rank[f.flag], f.labels[0]))
    return findings


def object_flags(findings: list[QcFinding]) -> dict[int, list[QcFlag]]:
    """Map each flagged label to its distinct flags, in :data:`FLAG_ORDER`."""
    by_label: dict[int, set[QcFlag]] = {}
    for finding in findings:
        for label in finding.labels:
            by_label.setdefault(label, set()).add(finding.flag)
    return {label: [f for f in FLAG_ORDER if f in flags] for label, flags in sorted(by_label.items())}


# --------------------------------------------------------------------------- rules


def _over_split(
    labels: np.ndarray, rows: pd.DataFrame, median: float, boxes: dict[int, Box], level0: Level0
) -> list[QcFinding]:
    small_limit = OVER_SPLIT_PART_FRACTION * median
    small_ids = rows.loc[rows["area_px"] < small_limit, "label"].to_numpy(dtype=np.int64)
    if small_ids.size < 2:
        return []
    scored = [(_union_solidity(labels, pair, boxes), pair) for pair in _adjacent_pairs(labels, small_ids)]
    scored = [item for item in scored if item[0] >= OVER_SPLIT_MIN_SOLIDITY]
    scored.sort(key=lambda item: (-item[0], item[1]))
    group: dict[int, list[int]] = {}  # label -> the members of its cluster (one list shared by them)

    for pair_solidity, (a, b) in scored:
        ga, gb = group.get(a, [a]), group.get(b, [b])
        if ga is gb:
            continue
        members = ga + gb
        solidity = pair_solidity if len(members) == 2 else _union_solidity(labels, members, boxes)
        if solidity < OVER_SPLIT_MIN_SOLIDITY:
            continue  # joining would bend the cluster into a non-convex shape
        for label in members:
            group[label] = members

    clusters = sorted({id(members): sorted(members) for members in group.values()}.values())
    findings: list[QcFinding] = []
    for members in clusters:
        box = _union_box(boxes[m] for m in members)
        solidity = _union_solidity(labels, members, boxes)
        areas = ", ".join(str(int(rows.at[m, "area_px"])) for m in members)
        names = ", ".join(f"#{m}" for m in members)
        findings.append(
            QcFinding(
                flag="over_split_candidate",
                labels=members,
                message=(
                    f"Over-split cluster ({len(members)} labels) {names}: areas {areas} px, each below 70% of the "
                    f"median {median:g} px; together they form a convex shape (solidity {solidity:.2f})."
                ),
                suggestion="Merge the labels, or raise diameter_px and re-run.",
                action="merge",
                metric=f"{len(members)} labels",
                severity="warning",
                bbox=level0(box),
            )
        )
    return findings


def _low_contrast(
    labels: np.ndarray, intensity: np.ndarray, rows: pd.DataFrame, boxes: dict[int, Box], level0: Level0
) -> list[QcFinding]:
    means = rows["mean_intensity"].to_numpy(dtype=np.float64)
    finite = means[np.isfinite(means)]
    if finite.size == 0:
        return []
    from scipy import ndimage  # loaded on first QC evaluation, not at CLI start

    cutoff = float(np.percentile(finite, LOW_CONTRAST_PERCENTILE))
    findings: list[QcFinding] = []
    height, width = labels.shape
    for row in rows.loc[rows["mean_intensity"] < cutoff].itertuples(index=False):
        label = int(row.label)
        ring = max(3, math.ceil(float(row.equivalent_diameter_px) / 2.0))
        x0, y0, x1, y1 = boxes[label]
        ys = slice(max(y0 - ring, 0), min(y1 + ring, height))
        xs = slice(max(x0 - ring, 0), min(x1 + ring, width))
        crop = labels[ys, xs]
        grown = ndimage.binary_dilation(crop == label, structure=np.ones((3, 3), bool), iterations=ring)
        background = intensity[ys, xs][grown & (crop == 0)]
        if background.size == 0:
            continue
        level = float(np.median(background))
        mean = float(row.mean_intensity)
        if not mean < LOW_CONTRAST_BACKGROUND_FACTOR * level:
            continue
        ratio = mean / level if level > 0 else float("inf")
        findings.append(
            QcFinding(
                flag="low_contrast",
                labels=[label],
                message=(
                    f"Object #{label} has mean intensity {mean:.4g}, {ratio:.2f} times its local background "
                    f"{level:.4g}, and is among the faintest 5% of objects."
                ),
                suggestion="Check whether it is a real nucleus; delete it if it is background.",
                action="ignore",
                metric=f"{ratio:.2f}× background",
                severity="warning",
                bbox=level0(boxes[label]),
            )
        )
    return findings


# --------------------------------------------------------------------------- geometry helpers


def _adjacent_pairs(labels: np.ndarray, candidates: np.ndarray) -> list[tuple[int, int]]:
    """Distinct (a, b), a < b, of 8-adjacent labels that are both in ``candidates``."""
    top = int(labels.max())
    if top <= 4 * labels.size:
        lookup = np.zeros(top + 1, dtype=bool)
        lookup[candidates] = True

        def wanted(x: np.ndarray) -> np.ndarray:
            return lookup[x]
    else:  # sparse, very large label values: avoid a lookup table of that length

        def wanted(x: np.ndarray) -> np.ndarray:
            return np.isin(x, candidates)

    keys: list[np.ndarray] = []
    for a, b in (
        (labels[:, :-1], labels[:, 1:]),
        (labels[:-1, :], labels[1:, :]),
        (labels[:-1, :-1], labels[1:, 1:]),
        (labels[:-1, 1:], labels[1:, :-1]),
    ):
        hit = (a != b) & wanted(a) & wanted(b)
        if hit.any():
            lo = np.minimum(a[hit], b[hit]).astype(np.uint64)
            hi = np.maximum(a[hit], b[hit]).astype(np.uint64)
            keys.append((lo << np.uint64(32)) | hi)
    if not keys:
        return []
    unique = np.unique(np.concatenate(keys))
    return [(int(k >> np.uint64(32)), int(k & np.uint64(0xFFFFFFFF))) for k in unique]


def _union_box(boxes: Iterable[Box]) -> Box:
    items = list(boxes)
    return (
        min(b[0] for b in items),
        min(b[1] for b in items),
        max(b[2] for b in items),
        max(b[3] for b in items),
    )


def _union_solidity(labels: np.ndarray, members: Iterable[int], boxes: dict[int, Box]) -> float:
    ids = list(members)
    x0, y0, x1, y1 = _union_box(boxes[m] for m in ids)
    union = np.isin(labels[y0:y1, x0:x1], ids)
    from skimage.measure import regionprops  # loaded on first QC evaluation, not at CLI start

    try:
        props = regionprops(union.astype(np.uint8))
    except ValueError:
        return 0.0
    if not props:
        return 0.0
    try:
        return float(props[0].solidity)
    except (ValueError, ZeroDivisionError):  # degenerate hull (collinear pixels)
        return 0.0


def _validate(labels: np.ndarray, table: pd.DataFrame, downsample: float, intensity: np.ndarray | None) -> float:
    if not isinstance(labels, np.ndarray) or labels.ndim != 2 or not np.issubdtype(labels.dtype, np.integer):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Labels must be a 2-D integer array.", field="labels")
    missing = [c for c in _REQUIRED_COLUMNS if c not in table.columns]
    if missing:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT, f"The measurement table lacks columns: {', '.join(missing)}.", field="table"
        )
    try:
        factor = float(downsample)
    except (TypeError, ValueError):
        factor = math.nan
    if isinstance(downsample, bool) or not (math.isfinite(factor) and factor >= 1):
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "downsample must be a finite number ≥ 1.", field="downsample")
    if intensity is not None and (not isinstance(intensity, np.ndarray) or intensity.shape != labels.shape):
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            "The intensity plane must have the same shape as the labels.",
            field="intensity",
        )
    return factor
