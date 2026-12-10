"""Instance-segmentation metrics, error overlays and run-to-run comparison statistics.

Pure computation on label images (0 = background); no I/O.

Matching rules (frozen in ``docs/evidence/evaluation_task_0005.md``):

* IoU of every overlapping ground-truth/prediction pair comes from one sparse pixel
  contingency table (pixels where both images are non-zero).
* At threshold ``t`` the pairs with IoU ≥ ``t`` are assigned one-to-one so that the
  summed IoU is maximal (Hungarian, ``scipy.optimize.linear_sum_assignment``, per
  connected component of the candidate graph). For ``t`` > 0.5 every candidate pair is
  already unique; the assignment only decides exact ties at 0.5.
* Every object counts, also objects that touch the image border and objects that
  touch each other (they are distinct labels in both images). Unmatched predictions
  are false positives, unmatched ground-truth objects false negatives.
* precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = 2TP/(2TP+FP+FN),
  AP = TP/(TP+FP+FN) (the Cellpose and DSB 2018 "average precision"). A ratio whose
  denominator is 0 is ``None``. Set-level values sum TP, FP and FN over images first.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .domain.errors import BiaError, ErrorCode
from .domain.types import IOU_THRESHOLDS, AreaComparison, AreaStats, MatchStats, ThresholdMetrics

# Share of an object's area that must lie inside another object for it to count as its part
# (split parts inside their A object, merged A objects inside their B object).
PART_FRACTION = 0.5

__all__ = [
    "MATCHING_RULES",
    "PART_FRACTION",
    "Categories",
    "Counts",
    "ImageScore",
    "Overlaps",
    "area_comparison",
    "categorize",
    "error_overlay",
    "match",
    "match_stats",
    "mean_iou",
    "metrics",
    "overlaps",
    "score_image",
    "stats_of",
]

MATCHING_RULES = (
    "One-to-one Hungarian assignment maximising summed IoU over pairs with IoU >= t; every object counts "
    "(border and touching objects included); TP/FP/FN summed over images; F1 = 2TP/(2TP+FP+FN); "
    "AP = TP/(TP+FP+FN)."
)
MAX_OBJECTS = 20_000
AREA_BINS = 20
TP_COLOR = (34, 197, 94)  # success green
FP_COLOR = (255, 62, 165)  # magenta
FN_COLOR = (255, 176, 32)  # amber


@dataclass(frozen=True)
class Counts:
    tp: int
    fp: int
    fn: int
    iou_sum: float = 0.0

    def __add__(self, other: Counts) -> Counts:
        return Counts(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn, self.iou_sum + other.iou_sum)


@dataclass(frozen=True)
class ImageScore:
    gt_objects: int
    pred_objects: int
    counts: tuple[Counts, ...]  # one per threshold
    matched_gt: frozenset[int]  # ground-truth labels matched at the first threshold
    matched_pred: frozenset[int]


@dataclass(frozen=True)
class Overlaps:
    """IoU of every overlapping ground-truth/prediction pair (sparse: non-overlapping pairs have IoU 0)."""

    gt_ids: np.ndarray  # non-zero ground-truth labels
    pred_ids: np.ndarray  # non-zero predicted labels
    rows: np.ndarray  # index into gt_ids, one entry per overlapping pair
    cols: np.ndarray  # index into pred_ids
    iou: np.ndarray
    inter: np.ndarray  # overlapping pixels of each pair
    gt_area: np.ndarray  # pixels of each gt_ids object
    pred_area: np.ndarray  # pixels of each pred_ids object


def overlaps(gt: np.ndarray, pred: np.ndarray) -> Overlaps:
    """Pixel contingency of two label images, built only from pixels where both are non-zero.

    Memory grows with the pixel count, not with ``n_gt × n_pred``.
    """
    if gt.shape != pred.shape or gt.ndim != 2:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Label images differ in shape: {gt.shape} vs {pred.shape}.",
            field="ground_truth",
        )
    gt_ids, gt_index = np.unique(gt, return_inverse=True)
    pred_ids, pred_index = np.unique(pred, return_inverse=True)
    if max(len(gt_ids), len(pred_ids)) > MAX_OBJECTS:
        raise BiaError(
            ErrorCode.INPUT_TOO_LARGE,
            f"Matching supports at most {MAX_OBJECTS} objects per image.",
            field="run_id",
        )
    gt_index, pred_index = gt_index.ravel().astype(np.int64), pred_index.ravel().astype(np.int64)
    gt_area = np.bincount(gt_index, minlength=len(gt_ids))
    pred_area = np.bincount(pred_index, minlength=len(pred_ids))
    both = (gt.ravel() != 0) & (pred.ravel() != 0)
    keys, inter = np.unique(gt_index[both] * len(pred_ids) + pred_index[both], return_counts=True)
    rows, cols = np.divmod(keys, max(len(pred_ids), 1))
    iou = inter / (gt_area[rows] + pred_area[cols] - inter)
    # Re-index onto the non-zero labels; overlapping pairs never involve the background.
    gt_keep, pred_keep = gt_ids != 0, pred_ids != 0
    return Overlaps(
        gt_ids=gt_ids[gt_keep],
        pred_ids=pred_ids[pred_keep],
        rows=(np.cumsum(gt_keep) - 1)[rows],
        cols=(np.cumsum(pred_keep) - 1)[cols],
        iou=iou.astype(np.float64),
        inter=inter.astype(np.int64),
        gt_area=gt_area[gt_keep].astype(np.int64),
        pred_area=pred_area[pred_keep].astype(np.int64),
    )


def match(ov: Overlaps, threshold: float) -> list[tuple[int, int, float]]:
    """``(row, col, iou)`` of the one-to-one assignment over pairs with IoU ≥ ``threshold``.

    Pairs whose ground-truth and predicted object have no other candidate are matched
    directly. The remaining candidate graph is split into connected components and each
    is solved with the Hungarian assignment (maximal summed IoU). For ``t`` ≥ 0.5 such
    components only arise from exact 0.5 ties and hold at most three objects.
    """
    keep = ov.iou >= threshold
    r, c, v = ov.rows[keep], ov.cols[keep], ov.iou[keep]
    if r.size == 0:
        return []
    single = (np.bincount(r)[r] == 1) & (np.bincount(c)[c] == 1)
    pairs = [(int(i), int(j), float(x)) for i, j, x in zip(r[single], c[single], v[single], strict=True)]
    if single.all():
        return pairs
    from scipy.optimize import linear_sum_assignment  # loaded on first tie
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    r, c, v = r[~single], c[~single], v[~single]
    row_nodes, ri = np.unique(r, return_inverse=True)
    col_nodes, ci = np.unique(c, return_inverse=True)
    size = len(row_nodes) + len(col_nodes)
    graph = coo_matrix((np.ones(len(r)), (ri, len(row_nodes) + ci)), shape=(size, size))
    _, component = connected_components(graph, directed=False)
    edge_component = component[ri]
    for label in np.unique(edge_component):
        edges = edge_component == label
        local_rows, li = np.unique(ri[edges], return_inverse=True)
        local_cols, lj = np.unique(ci[edges], return_inverse=True)
        sub = np.zeros((len(local_rows), len(local_cols)))
        sub[li, lj] = v[edges]
        a, b = linear_sum_assignment(sub, maximize=True)
        pairs += [
            (int(row_nodes[local_rows[i]]), int(col_nodes[local_cols[j]]), float(sub[i, j]))
            for i, j in zip(a, b, strict=True)
            if sub[i, j] >= threshold
        ]
    return pairs


def score_image(gt: np.ndarray, pred: np.ndarray, thresholds: Sequence[float] = IOU_THRESHOLDS) -> ImageScore:
    ov = overlaps(gt, pred)
    gt_ids, pred_ids = ov.gt_ids, ov.pred_ids
    counts: list[Counts] = []
    matched_gt: frozenset[int] = frozenset()
    matched_pred: frozenset[int] = frozenset()
    for index, threshold in enumerate(thresholds):
        pairs = match(ov, threshold)
        tp = len(pairs)
        counts.append(Counts(tp, len(pred_ids) - tp, len(gt_ids) - tp, sum(p[2] for p in pairs)))
        if index == 0:
            matched_gt = frozenset(int(gt_ids[i]) for i, _, _ in pairs)
            matched_pred = frozenset(int(pred_ids[j]) for _, j, _ in pairs)
    return ImageScore(len(gt_ids), len(pred_ids), tuple(counts), matched_gt, matched_pred)


def _ratio(num: float, den: float) -> float | None:
    return round(num / den, 6) if den > 0 else None


def metrics(threshold: float, counts: Counts) -> ThresholdMetrics:
    tp, fp, fn = counts.tp, counts.fp, counts.fn
    return ThresholdMetrics(
        iou=threshold,
        tp=tp,
        fp=fp,
        fn=fn,
        precision=_ratio(tp, tp + fp),
        recall=_ratio(tp, tp + fn),
        f1=_ratio(2 * tp, 2 * tp + fp + fn),
        ap=_ratio(tp, tp + fp + fn),
    )


@dataclass(frozen=True)
class Categories:
    """Difference categories of two label images of one plane, by label value (see :func:`categorize`)."""

    threshold: float
    matched: list[tuple[int, int, float]]  # (label in a, label in b, IoU)
    split: list[tuple[int, list[int]]]  # (label in a, labels in b)
    merged: list[tuple[int, list[int]]]  # (label in b, labels in a)
    added: list[int]  # labels in b
    removed: list[int]  # labels in a
    objects_a: int
    objects_b: int


def categorize(a: np.ndarray, b: np.ndarray, threshold: float = 0.5) -> Categories:
    """Match ``b`` against the reference ``a`` and classify every unmatched object.

    Pairs with IoU ≥ ``threshold`` are matched one-to-one (:func:`match`). Among the
    unmatched objects, an object is a *part* of another when at least
    :data:`PART_FRACTION` of its area lies inside it (labels are disjoint, so an object is
    a part of at most one other). An A object with two or more B parts is *split*; a B
    object with two or more A parts (that are not split themselves) is *merged*. The other
    unmatched A objects are *removed* and the other unmatched B objects *added*. Hence
    ``only_a = removed + split + Σ|merged A|`` and ``only_b = added + merged + Σ|split B|``.
    """
    ov = overlaps(a, b)
    pairs = match(ov, threshold)
    matched_rows = {r for r, _, _ in pairs}
    matched_cols = {c for _, c, _ in pairs}
    free = ~np.isin(ov.rows, list(matched_rows)) & ~np.isin(ov.cols, list(matched_cols))
    rows, cols, inter = ov.rows[free], ov.cols[free], ov.inter[free]

    parts_of_a: dict[int, list[int]] = {}  # row -> cols lying mostly inside it
    for r, c, n in zip(rows, cols, inter, strict=True):
        if n >= PART_FRACTION * ov.pred_area[c]:
            parts_of_a.setdefault(int(r), []).append(int(c))
    split = {r: sorted(cs) for r, cs in parts_of_a.items() if len(cs) >= 2}
    split_parts = {c for cs in split.values() for c in cs}

    parts_of_b: dict[int, list[int]] = {}  # col -> rows lying mostly inside it
    for r, c, n in zip(rows, cols, inter, strict=True):
        if int(r) in split or int(c) in split_parts:
            continue
        if n >= PART_FRACTION * ov.gt_area[r]:
            parts_of_b.setdefault(int(c), []).append(int(r))
    merged = {c: sorted(rs) for c, rs in parts_of_b.items() if len(rs) >= 2}
    merged_parts = {r for rs in merged.values() for r in rs}

    a_ids, b_ids = ov.gt_ids, ov.pred_ids
    removed = [
        int(a_ids[r]) for r in range(len(a_ids)) if r not in matched_rows and r not in split and r not in merged_parts
    ]
    added = [
        int(b_ids[c]) for c in range(len(b_ids)) if c not in matched_cols and c not in merged and c not in split_parts
    ]
    return Categories(
        threshold=threshold,
        matched=sorted((int(a_ids[r]), int(b_ids[c]), v) for r, c, v in pairs),
        split=sorted((int(a_ids[r]), [int(b_ids[c]) for c in cs]) for r, cs in split.items()),
        merged=sorted((int(b_ids[c]), [int(a_ids[r]) for r in rs]) for c, rs in merged.items()),
        added=added,
        removed=removed,
        objects_a=len(a_ids),
        objects_b=len(b_ids),
    )


def match_stats(a: np.ndarray, b: np.ndarray, threshold: float = 0.5) -> MatchStats:
    """Matched-object statistics of two label images of one plane (``a`` is the reference)."""
    return stats_of(categorize(a, b, threshold))


def stats_of(cat: Categories) -> MatchStats:
    """:class:`MatchStats` of :func:`categorize` output (the counts of its lists)."""
    matched = len(cat.matched)
    counts = Counts(matched, cat.objects_b - matched, cat.objects_a - matched)
    return MatchStats(
        iou_threshold=cat.threshold,
        matched=counts.tp,
        only_a=counts.fn,
        only_b=counts.fp,
        mean_iou=round(sum(p[2] for p in cat.matched) / matched, 6) if matched else None,
        f1=metrics(cat.threshold, counts).f1,
        split=len(cat.split),
        merged=len(cat.merged),
        added=len(cat.added),
        removed=len(cat.removed),
    )


def area_comparison(a: np.ndarray, b: np.ndarray, unit: str, bins: int = AREA_BINS) -> AreaComparison:
    """Summary, shared histogram and 1-D Wasserstein distance of two object-area samples."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    both = np.concatenate([a, b])
    if both.size:
        low, high = float(both.min()), float(both.max())
        edges = np.linspace(low, high if high > low else low + 1.0, bins + 1)
    else:
        edges = np.linspace(0.0, 1.0, bins + 1)
    distance = None
    if a.size and b.size:
        from scipy.stats import wasserstein_distance  # loaded on first comparison

        distance = round(float(wasserstein_distance(a, b)), 6)
    return AreaComparison(
        unit=unit,  # type: ignore[arg-type]  # "µm²" or "px", chosen by the caller
        a=_area_stats(a),
        b=_area_stats(b),
        wasserstein=distance,
        bin_edges=[round(float(e), 4) for e in edges],
        counts_a=[int(c) for c in np.histogram(a, bins=edges)[0]],
        counts_b=[int(c) for c in np.histogram(b, bins=edges)[0]],
    )


def _area_stats(values: np.ndarray) -> AreaStats:
    if values.size == 0:
        return AreaStats(count=0)
    return AreaStats(
        count=int(values.size), mean=round(float(values.mean()), 4), median=round(float(np.median(values)), 4)
    )


def error_overlay(
    plane: np.ndarray | None,
    gt: np.ndarray,
    pred: np.ndarray,
    matched_gt: frozenset[int],
    matched_pred: frozenset[int],
    *,
    low_pct: float = 1.0,
    high_pct: float = 99.8,
) -> bytes:
    """PNG of the plane with matched predictions (TP, green), unmatched predictions (FP, magenta)
    and unmatched ground-truth objects (FN, amber): translucent fills with opaque outlines."""
    if plane is not None and plane.shape == gt.shape:
        values = np.asarray(plane, dtype=np.float32)
        low, high = (float(v) for v in np.percentile(values, [low_pct, high_pct]))
        gray = np.clip((values - low) / (high - low if high > low else 1.0), 0.0, 1.0) * 200.0
    else:
        gray = np.zeros(gt.shape, dtype=np.float32)
    rgb = np.repeat(gray[..., None], 3, axis=2)
    tp_mask = _member_mask(pred, matched_pred)
    fp_mask = (pred > 0) & ~tp_mask
    fn_mask = (gt > 0) & ~_member_mask(gt, matched_gt)
    for mask, labels, color in ((fn_mask, gt, FN_COLOR), (fp_mask, pred, FP_COLOR), (tp_mask, pred, TP_COLOR)):
        tint = np.asarray(color, dtype=np.float32)
        rgb[mask] = rgb[mask] * 0.55 + tint * 0.45
        rgb[mask & _boundaries(labels)] = tint
    from PIL import Image  # loaded on use

    buffer = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _member_mask(labels: np.ndarray, members: frozenset[int]) -> np.ndarray:
    if not members:
        return np.zeros(labels.shape, dtype=bool)
    return np.isin(labels, np.fromiter(members, dtype=np.int64))


def _boundaries(labels: np.ndarray) -> np.ndarray:
    padded = np.pad(labels, 1, mode="edge")
    center = padded[1:-1, 1:-1]
    edge = (
        (padded[:-2, 1:-1] != center)
        | (padded[2:, 1:-1] != center)
        | (padded[1:-1, :-2] != center)
        | (padded[1:-1, 2:] != center)
    )
    return edge & (labels > 0)


def mean_iou(counts: Counts) -> float | None:
    """Mean IoU of the matched pairs behind ``counts``."""
    return round(counts.iou_sum / counts.tp, 6) if counts.tp else None
