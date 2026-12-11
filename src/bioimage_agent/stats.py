"""Group statistics with the well as the unit of analysis (task_0014, ``stats``; ``bia.stats/1``).

Pure computation on per-well values (one number per well, condition labels);
no I/O. Definitions, chosen to be conservative and to match the references
the independent parity check (scipy, scikit-posthocs, statsmodels) implements:

* **Groups.** A condition enters inference only with at least
  :data:`MIN_WELLS` analysed wells; smaller conditions are reported
  descriptively with the reason. Cell-level tests are never offered: cells of
  one well are not independent replicates (pseudoreplication).
* **Kruskal–Wallis + Dunn (default).** ``scipy.stats.kruskal`` over all tested
  conditions; Dunn's z test from the pooled mid-ranks with the tie correction
  ``N(N+1)/12 − Σ(t³−t)/(12(N−1))``, two-sided normal p; Holm step-down
  adjustment over the comparisons of every tested condition with the reference.
* **Welch ANOVA + Games–Howell (option).** Welch's heteroscedastic F test;
  Games–Howell pairs with Welch–Satterthwaite degrees of freedom and the
  studentized range distribution for *k* tested groups (family-wise by
  construction, no further adjustment).
* **Effect size.** Cliff's delta ``P(x > y) − P(x < y)`` of a condition's wells
  *x* against the reference wells *y*; magnitude after Romano et al. (2006):
  < 0.147 negligible, < 0.33 small, < 0.474 medium, otherwise large.
* **Dose–response.** Four-parameter logistic
  ``y = bottom + (top − bottom) / (1 + 10^(hill·(log10 x − log10 IC50)))`` fitted to
  per-well values by ``scipy.optimize.curve_fit`` (Levenberg–Marquardt). The
  95 % CI of IC50 is the Wald interval of ``log10 IC50`` (asymptotic standard
  error from the fit covariance, Student t with n − 4 degrees of freedom),
  transformed back — asymmetric in concentration, as in common dose–response
  software. Wells at concentration 0 (vehicle) are not part of the fit.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy import optimize
from scipy import stats as sps

__all__ = [
    "MIN_WELLS",
    "Dose",
    "DoseFit",
    "GroupComparison",
    "cliffs_delta",
    "dunn_vs_reference",
    "effect_magnitude",
    "fit_four_parameter",
    "games_howell_vs_reference",
    "holm",
    "kruskal_wallis",
    "significance",
    "welch_anova",
]

MIN_WELLS = 3
MIN_FIT_CONCENTRATIONS = 4
MAX_LOG_EXTRAPOLATION = 6.0  # decades; beyond it the fit is not reported


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values (monotone, capped at 1), in input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def kruskal_wallis(groups: Mapping[str, np.ndarray]) -> tuple[float, float, float] | None:
    """(H, degrees of freedom, p) over the groups; ``None`` when every value is the same (H undefined)."""
    pooled = np.concatenate([np.asarray(v, dtype=float) for v in groups.values()])
    if pooled.size == 0 or float(np.ptp(pooled)) == 0:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        result = sps.kruskal(*groups.values())
    h, p = float(result.statistic), float(result.pvalue)
    if not (math.isfinite(h) and math.isfinite(p)):
        return None
    return h, float(len(groups) - 1), p


def dunn_vs_reference(groups: Mapping[str, np.ndarray], reference: str) -> dict[str, tuple[float, float]]:
    """Dunn's z and unadjusted two-sided p of every group against ``reference`` (pooled mid-ranks)."""
    names = list(groups)
    values = np.concatenate([np.asarray(groups[name], dtype=float) for name in names])
    ranks = sps.rankdata(values)
    n_total = values.size
    _, tie_counts = np.unique(values, return_counts=True)
    tie_term = float(np.sum(tie_counts**3 - tie_counts)) / (12.0 * (n_total - 1))
    variance = n_total * (n_total + 1) / 12.0 - tie_term
    mean_rank: dict[str, float] = {}
    sizes: dict[str, int] = {}
    start = 0
    for name in names:
        size = len(groups[name])
        mean_rank[name] = float(ranks[start : start + size].mean())
        sizes[name] = size
        start += size
    out: dict[str, tuple[float, float]] = {}
    for name in names:
        if name == reference:
            continue
        se = math.sqrt(variance * (1.0 / sizes[name] + 1.0 / sizes[reference]))
        z = (mean_rank[name] - mean_rank[reference]) / se if se > 0 else 0.0
        out[name] = (z, float(2.0 * sps.norm.sf(abs(z))))
    return out


def welch_anova(groups: Mapping[str, np.ndarray]) -> tuple[float, float, float, float] | None:
    """Welch's F, df1, df2 and p; ``None`` when a group has zero variance."""
    k = len(groups)
    n = np.array([len(v) for v in groups.values()], dtype=float)
    means = np.array([np.mean(v) for v in groups.values()])
    variances = np.array([np.var(v, ddof=1) for v in groups.values()])
    if np.any(variances <= 0):
        return None
    weights = n / variances
    total = weights.sum()
    grand = float(np.sum(weights * means) / total)
    a = float(np.sum(weights * (means - grand) ** 2) / (k - 1))
    lam = float(np.sum((1 - weights / total) ** 2 / (n - 1)))
    b = 1 + 2 * (k - 2) / (k**2 - 1) * lam
    f = a / b
    df1 = float(k - 1)
    df2 = float((k**2 - 1) / (3 * lam))
    return f, df1, df2, float(sps.f.sf(f, df1, df2))


def games_howell_vs_reference(groups: Mapping[str, np.ndarray], reference: str) -> dict[str, tuple[float, float]]:
    """Games–Howell t and family-wise p of every group against ``reference`` (k = all groups)."""
    k = len(groups)
    ref = np.asarray(groups[reference], dtype=float)
    out: dict[str, tuple[float, float]] = {}
    for name, values in groups.items():
        if name == reference:
            continue
        x = np.asarray(values, dtype=float)
        vx, vr = np.var(x, ddof=1) / x.size, np.var(ref, ddof=1) / ref.size
        se = math.sqrt(vx + vr)
        if se == 0:
            out[name] = (0.0, 1.0)
            continue
        t = (x.mean() - ref.mean()) / se
        df = (vx + vr) ** 2 / (vx**2 / (x.size - 1) + vr**2 / (ref.size - 1))
        p = float(sps.studentized_range.sf(abs(t) * math.sqrt(2.0), k, df))
        out[name] = (float(t), min(1.0, max(0.0, p)))
    return out


def cliffs_delta(x: np.ndarray, y: np.ndarray) -> float:
    """P(x > y) − P(x < y) over all pairs."""
    x = np.asarray(x, dtype=float)[:, None]
    y = np.asarray(y, dtype=float)[None, :]
    return float((np.sum(x > y) - np.sum(x < y)) / (x.size * y.size))


def effect_magnitude(delta: float) -> str:
    size = abs(delta)
    if size < 0.147:
        return "negligible"
    if size < 0.33:
        return "small"
    if size < 0.474:
        return "medium"
    return "large"


def significance(p: float) -> str:
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


@dataclass(frozen=True)
class GroupComparison:
    name: str
    p_value: float
    p_adjusted: float
    statistic: float


def compare_to_reference(
    groups: Mapping[str, np.ndarray], reference: str, family: str
) -> tuple[tuple[str, float, float, float | None, float] | None, list[GroupComparison], list[str]]:
    """Omnibus test, comparisons with the reference and notes for the tested groups.

    Returns ``((test, statistic, df1, df2, p) | None, comparisons, notes)``.
    """
    notes: list[str] = []
    if reference not in groups or len(groups) < 2:
        return None, [], notes
    if family == "welch_games_howell":
        welch = welch_anova(groups)
        if welch is None:
            notes.append("Welch ANOVA needs variation within every condition; a condition has identical wells.")
            return None, [], notes
        f, df1, df2, p = welch
        if not all(math.isfinite(v) for v in welch):
            notes.append("Welch ANOVA is undefined for these wells (non-finite statistic).")
            return None, [], notes
        pairs = games_howell_vs_reference(groups, reference)
        comparisons = [GroupComparison(name, pv, pv, stat) for name, (stat, pv) in pairs.items()]
        return ("welch_anova", f, df1, df2, p), comparisons, notes
    kruskal = kruskal_wallis(groups)
    if kruskal is None:
        notes.append("Kruskal–Wallis is undefined: all wells have the same value, so there is nothing to compare.")
        return None, [], notes
    h, df, p = kruskal
    pairs = dunn_vs_reference(groups, reference)
    names = list(pairs)
    adjusted = holm([pairs[name][1] for name in names])
    comparisons = [GroupComparison(name, pairs[name][1], adjusted[i], pairs[name][0]) for i, name in enumerate(names)]
    return ("kruskal_wallis", h, df, None, p), comparisons, notes


# --------------------------------------------------------------------------- dose–response


@dataclass(frozen=True)
class Dose:
    concentration: float
    value: float


@dataclass(frozen=True)
class DoseFit:
    ic50: float | None
    ci_low: float | None
    ci_high: float | None
    log10_ic50_se: float | None
    hill: float | None
    top: float | None
    bottom: float | None
    r_squared: float | None
    n_wells: int
    n_concentrations: int
    message: str | None


def four_parameter(log_x: np.ndarray, bottom: float, top: float, log_ic50: float, hill: float) -> np.ndarray:
    return bottom + (top - bottom) / (1.0 + np.power(10.0, hill * (log_x - log_ic50)))


def fit_four_parameter(points: Sequence[Dose]) -> DoseFit:
    """Fit the 4PL to per-well points with concentration > 0 (see module docstring for the CI)."""
    usable = [p for p in points if p.concentration > 0 and math.isfinite(p.value)]
    log_x = np.log10(np.array([p.concentration for p in usable], dtype=float))
    y = np.array([p.value for p in usable], dtype=float)
    concentrations = sorted({p.concentration for p in usable})
    n = len(usable)

    def refused(message: str) -> DoseFit:
        return DoseFit(None, None, None, None, None, None, None, None, n, len(concentrations), message)

    if len(concentrations) < MIN_FIT_CONCENTRATIONS:
        return refused(f"A fit needs at least {MIN_FIT_CONCENTRATIONS} concentrations above 0.")
    if n <= 4:
        return refused("A four-parameter fit needs more than 4 wells.")
    if float(np.ptp(y)) == 0:
        return refused("All wells have the same value.")
    levels = np.array(sorted(set(log_x.tolist())))
    medians = np.array([np.median(y[log_x == level]) for level in levels])
    rho = sps.spearmanr(levels, medians).statistic if levels.size > 2 else 0.0
    increasing = bool(rho is not None and np.isfinite(rho) and rho > 0)
    # bottom is the response at high doses for hill > 0 (inhibition) and at low doses for hill < 0.
    bottom0, top0 = float(medians.min()), float(medians.max())
    half = (bottom0 + top0) / 2
    crossing = int(np.argmin(np.abs(medians - half)))
    start = [bottom0, top0, float(levels[crossing]), -1.0 if increasing else 1.0]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            params, covariance = optimize.curve_fit(four_parameter, log_x, y, p0=start, maxfev=20000)
    except (RuntimeError, ValueError, optimize.OptimizeWarning) as exc:
        return refused(f"The fit did not converge: {exc}.")
    bottom, top, log_ic50, hill = (float(v) for v in params)
    if not all(math.isfinite(v) for v in params) or abs(log_ic50 - float(levels.mean())) > MAX_LOG_EXTRAPOLATION:
        return refused("The fit did not locate an IC50 near the tested concentrations (flat or non-sigmoidal data).")
    residuals = y - four_parameter(log_x, *params)
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    se = float(math.sqrt(covariance[2, 2])) if np.all(np.isfinite(covariance)) and covariance[2, 2] >= 0 else None
    message = None
    if se is None:
        message = "The confidence interval is undefined (singular fit covariance)."
    low, high = None, None
    if se is not None:
        half_width = float(sps.t.ppf(0.975, n - 4)) * se
        if half_width <= MAX_LOG_EXTRAPOLATION:
            low, high = 10 ** (log_ic50 - half_width), 10 ** (log_ic50 + half_width)
        else:
            se = None
            message = "The 95 % confidence interval is unbounded: the data do not constrain the IC50."
    if message is None and (log_ic50 < levels.min() - 1 or log_ic50 > levels.max() + 1):
        message = "The IC50 lies more than one decade outside the tested concentrations (extrapolated)."
    return DoseFit(
        ic50=10**log_ic50,
        ci_low=low,
        ci_high=high,
        log10_ic50_se=se,
        hill=hill,
        top=top,
        bottom=bottom,
        r_squared=r2,
        n_wells=n,
        n_concentrations=len(concentrations),
        message=message,
    )


# --------------------------------------------------------------------------- QC rules


def robust_low_outliers(values: Mapping[str, float], k: float = 3.0) -> tuple[float, float, list[str]]:
    """(median, MAD-based lower bound, keys below it): ``median − k·1.4826·MAD``."""
    data = np.array(list(values.values()), dtype=float)
    median = float(np.median(data))
    mad = float(np.median(np.abs(data - median))) * 1.4826
    bound = median - k * mad
    return median, bound, sorted(key for key, value in values.items() if mad > 0 and value < bound)


def tukey_far_outliers(values: Mapping[str, float]) -> tuple[float, float, float, list[str]]:
    """(median, Q1 − 3·IQR, Q3 + 3·IQR, keys outside the far-out fences)."""
    data = np.array(list(values.values()), dtype=float)
    q1, median, q3 = (float(v) for v in np.percentile(data, [25, 50, 75]))
    iqr = q3 - q1
    low, high = q1 - 3 * iqr, q3 + 3 * iqr
    return median, low, high, sorted(key for key, value in values.items() if value < low or value > high)
