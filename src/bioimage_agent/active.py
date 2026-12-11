"""Active learning (task_0015): rank uncorrected segmentation runs by uncertainty, with reasons.

Pure computation; the App gathers the signals of each candidate run:

* ``low_cell_probability`` — ``2 × (1 − mean cell probability inside the masks)``
  (Cellpose's own confidence, recorded in ``effective_params["uncertainty"]``);
* ``flow_error`` — mean Cellpose flow error of the masks divided by the flow
  threshold (0.4): masks whose flows disagree with their shape;
* ``models_disagree`` — ``1 − F1 at IoU 0.5`` between the run's labels and the
  baseline engine on the same plane (two independent methods disagree);
* ``unusual_size`` — ``4 ×`` the share of objects smaller than a quarter or
  larger than four times the median area;
* ``qc_flags`` — ``4 ×`` the share of objects flagged as over-split or
  under-merged candidates by the QC rules.

Each signal is clipped to 0..1; a missing signal counts as 0 and is not a
reason. The uncertainty is the weighted mean (:data:`WEIGHTS`). Reasons are the
signals of at least :data:`REASON_MIN`, strongest first (the strongest is
always given when it is above 0).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from .domain.types import ActiveReason, ActiveSuggestion

WEIGHTS: dict[ActiveReason, float] = {
    "low_cell_probability": 0.3,
    "flow_error": 0.15,
    "models_disagree": 0.35,
    "unusual_size": 0.1,
    "qc_flags": 0.1,
}
REASON_MIN = 0.3
FLOW_THRESHOLD = 0.4
RULE = (
    "uncertainty = 0.30 low cell probability + 0.15 flow error + 0.35 disagreement with the baseline engine "
    "+ 0.10 unusual object size + 0.10 QC split/merge flags; each signal clipped to 0..1"
)


@dataclass(frozen=True)
class Candidate:
    run_id: str
    ref: str
    image_name: str
    model_version: str | None
    mean_cellprob: float | None = None
    mean_flow_error: float | None = None
    baseline_f1: float | None = None
    areas: Sequence[float] = field(default_factory=tuple)
    qc_split_merge: int = 0


def size_outlier_fraction(areas: Sequence[float]) -> float | None:
    values = np.asarray(areas, dtype=np.float64)
    values = values[np.isfinite(values) & (values > 0)]
    if values.size < 3:
        return None
    median = float(np.median(values))
    return float(np.mean((values < 0.25 * median) | (values > 4.0 * median)))


def signals(candidate: Candidate) -> dict[ActiveReason, float]:
    found: dict[ActiveReason, float] = {}
    if candidate.mean_cellprob is not None:
        found["low_cell_probability"] = _clip(2.0 * (1.0 - candidate.mean_cellprob))
    if candidate.mean_flow_error is not None:
        found["flow_error"] = _clip(candidate.mean_flow_error / FLOW_THRESHOLD)
    if candidate.baseline_f1 is not None:
        found["models_disagree"] = _clip(1.0 - candidate.baseline_f1)
    outliers = size_outlier_fraction(candidate.areas)
    if outliers is not None:
        found["unusual_size"] = _clip(4.0 * outliers)
    if len(candidate.areas):
        found["qc_flags"] = _clip(4.0 * candidate.qc_split_merge / len(candidate.areas))
    return found


def rank(candidates: Sequence[Candidate], limit: int) -> list[ActiveSuggestion]:
    """The ``limit`` most uncertain candidates, most uncertain first (ties by run ID)."""
    scored: list[tuple[float, Candidate, dict[ActiveReason, float]]] = []
    for candidate in candidates:
        values = signals(candidate)
        uncertainty = sum(WEIGHTS[name] * value for name, value in values.items())
        scored.append((round(_clip(uncertainty), 6), candidate, values))
    scored.sort(key=lambda item: (-item[0], item[1].run_id))
    items: list[ActiveSuggestion] = []
    for index, (uncertainty, candidate, values) in enumerate(scored[:limit], start=1):
        ordered = sorted(values.items(), key=lambda kv: (-kv[1], kv[0]))
        reasons: list[ActiveReason] = [name for name, value in ordered if value >= REASON_MIN]
        if not reasons and ordered and ordered[0][1] > 0:
            reasons = [ordered[0][0]]
        items.append(
            ActiveSuggestion(
                rank=index,
                run_id=candidate.run_id,
                ref=candidate.ref,
                image_name=candidate.image_name,
                model_version=candidate.model_version,
                uncertainty=uncertainty,
                reasons=reasons,
                signals={name: round(value, 4) for name, value in values.items()},
            )
        )
    return items


def _clip(value: float) -> float:
    return float(min(1.0, max(0.0, value)))
