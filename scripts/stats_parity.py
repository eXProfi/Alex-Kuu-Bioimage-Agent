"""Independent parity check of a ``bia.stats/1`` result (task_0014).

Recomputes every inferential number of a statistics result from its exported
``per_well.csv`` with independent reference implementations and compares:

* omnibus: ``scipy.stats.kruskal`` or ``statsmodels`` ``anova_oneway``
  (``use_var="unequal"``, Welch);
* comparisons with the reference (n wells and the median difference recomputed
  with NumPy): ``scikit_posthocs.posthoc_dunn`` (unadjusted)
  followed by ``statsmodels`` Holm, or ``scikit_posthocs.posthoc_games_howell``;
* Cliff's delta from the Mann–Whitney U statistic (``scipy.stats.mannwhitneyu``):
  ``delta = 2·U / (n_x·n_y) − 1``;
* IC50 and its 95 % CI from a separate four-parameter logistic fit with
  ``scipy.optimize.least_squares`` (trust-region reflective, its own start
  values), the covariance ``s²·(JᵀJ)⁻¹`` of that solver's Jacobian and Student t
  with n − 4 degrees of freedom. IC50 and both CI bounds must agree within 1 %.

The product code is not imported: only the CSV and the JSON of the result are
read. Usage::

    bia experiment stats EXP --out DIR          # writes per_well.csv, result.json, ...
    python scripts/stats_parity.py DIR [--report parity.json]

Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import scikit_posthocs as sp
from scipy import optimize
from scipy import stats as sps
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.oneway import anova_oneway

MIN_WELLS = 3  # bia.stats/1: a condition is tested with at least 3 analysed wells
P_ABS_TOL = 1e-6  # inputs are exported with 6 significant digits
P_REL_TOL = 1e-3
VALUE_REL_TOL = 1e-4
IC50_REL_TOL = 0.01  # acceptance: IC50 and CI within 1 %


class Checks:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def close(
        self, what: str, product: float | None, reference: float | None, *, rel: float, abs_: float = 0.0
    ) -> None:
        if product is None or reference is None:
            ok = product is None and reference is None
        else:
            ok = math.isclose(product, reference, rel_tol=rel, abs_tol=abs_)
        self.rows.append({"check": what, "product": product, "reference": reference, "ok": ok})

    def equal(self, what: str, product: Any, reference: Any) -> None:
        self.rows.append({"check": what, "product": product, "reference": reference, "ok": product == reference})

    @property
    def failed(self) -> list[dict[str, Any]]:
        return [row for row in self.rows if not row["ok"]]


def cliffs_delta(x: np.ndarray, y: np.ndarray) -> float:
    u = sps.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic").statistic
    return float(2.0 * u / (x.size * y.size) - 1.0)


def logistic4(params: np.ndarray, log_x: np.ndarray) -> np.ndarray:
    bottom, top, log_ic50, hill = params
    return bottom + (top - bottom) / (1.0 + 10.0 ** (hill * (log_x - log_ic50)))


def fit_4pl(concentration: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """IC50 and its 95 % Wald CI (on log10 IC50) from ``least_squares``."""
    log_x = np.log10(concentration)
    slope = np.polyfit(log_x, y, 1)[0]
    start = np.array([y.min(), y.max(), float(np.mean(log_x)), 1.0 if slope < 0 else -1.0])
    fit = optimize.least_squares(
        lambda p: logistic4(p, log_x) - y, start, method="trf", x_scale="jac", xtol=1e-14, ftol=1e-14, gtol=1e-14,
        max_nfev=100_000,
    )  # fmt: skip
    n = y.size
    s2 = float(np.sum(fit.fun**2)) / (n - 4)
    covariance = np.linalg.pinv(fit.jac.T @ fit.jac) * s2
    se = math.sqrt(covariance[2, 2])
    t = float(sps.t.ppf(0.975, n - 4))
    log_ic50 = float(fit.x[2])
    return 10**log_ic50, 10 ** (log_ic50 - t * se), 10 ** (log_ic50 + t * se)


def check(directory: Path) -> Checks:
    result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    table = pd.read_csv(directory / "per_well.csv", dtype={"exclusion_reason": str}, keep_default_na=False)
    metric = result["metric"]
    table = table[(table["condition"] != "") & (table["excluded"].astype(str).str.lower() == "false")]
    table = table[table[metric] != ""]
    table = table.assign(value=pd.to_numeric(table[metric]))
    checks = Checks()

    names = {g["condition"]: g["name"] for g in result["groups"]}
    reference = names.get(result["reference"])
    groups = {name: part["value"].to_numpy(dtype=float) for name, part in table.groupby("condition", sort=False)}
    for group in result["groups"]:
        data = groups.get(group["name"], np.array([]))
        checks.equal(f"{group['name']}: wells", group["n_wells"], int(data.size))
        checks.equal(f"{group['name']}: tested", group["tested"], bool(data.size >= MIN_WELLS))
        if data.size:
            checks.close(f"{group['name']}: median", group["median"], float(np.median(data)), rel=VALUE_REL_TOL)
    tested = {name: data for name, data in groups.items() if data.size >= MIN_WELLS}
    family = result["test_family"]
    if result.get("omnibus") and reference in tested:
        labels = list(tested)
        sizes = [tested[n].size for n in labels]
        long = pd.DataFrame({"value": np.concatenate([tested[n] for n in labels]), "group": np.repeat(labels, sizes)})
        omnibus = result["omnibus"]
        if family == "kruskal_dunn":
            h, p = sps.kruskal(*(tested[n] for n in labels))
            checks.close("Kruskal-Wallis H", omnibus["statistic"], float(h), rel=VALUE_REL_TOL)
            checks.close("Kruskal-Wallis p", omnibus["p_value"], float(p), rel=P_REL_TOL, abs_=P_ABS_TOL)
            dunn = sp.posthoc_dunn(long, val_col="value", group_col="group", p_adjust=None)
            others = [n for n in labels if n != reference]
            raw = [float(dunn.loc[n, reference]) for n in others]
            adjusted = dict(zip(others, multipletests(raw, method="holm")[1], strict=True))
            raw_by = dict(zip(others, raw, strict=True))
        else:
            welch = anova_oneway(long["value"], long["group"], use_var="unequal", welch_correction=True)
            checks.close("Welch F", omnibus["statistic"], float(welch.statistic), rel=VALUE_REL_TOL)
            checks.close("Welch df2", omnibus["df2"], float(welch.df[1]), rel=VALUE_REL_TOL)
            checks.close("Welch p", omnibus["p_value"], float(welch.pvalue), rel=P_REL_TOL, abs_=P_ABS_TOL)
            gh = sp.posthoc_games_howell(long, val_col="value", group_col="group")
            others = [n for n in labels if n != reference]
            raw_by = {n: float(gh.loc[n, reference]) for n in others}
            adjusted = raw_by
        checks.equal("comparisons", sorted(c["name"] for c in result["comparisons"]), sorted(others))
        for comparison in result["comparisons"]:
            name = comparison["name"]
            checks.equal(f"{name}: n wells", [comparison["n"], comparison["n_reference"]],
                         [int(tested[name].size), int(tested[reference].size)])  # fmt: skip
            checks.close(
                f"{name}: median difference",
                comparison["median_difference"],
                float(np.median(tested[name]) - np.median(tested[reference])),
                rel=VALUE_REL_TOL,
                abs_=1e-6,
            )
            checks.close(f"{name}: p", comparison["p_value"], raw_by[name], rel=P_REL_TOL, abs_=P_ABS_TOL)
            checks.close(
                f"{name}: p adjusted", comparison["p_adjusted"], float(adjusted[name]), rel=P_REL_TOL, abs_=P_ABS_TOL
            )
            checks.close(
                f"{name}: Cliff's delta",
                comparison["cliffs_delta"],
                cliffs_delta(tested[name], tested[reference]),
                rel=VALUE_REL_TOL,
                abs_=1e-9,
            )
    for fit in result["dose_response"]:
        if fit.get("ic50") is None:
            continue
        part = table[(table["compound"] == fit["compound"]) & (pd.to_numeric(table["concentration"]) > 0)]
        ic50, low, high = fit_4pl(
            pd.to_numeric(part["concentration"]).to_numpy(dtype=float), part["value"].to_numpy(dtype=float)
        )
        checks.equal(f"{fit['compound']}: fit wells", fit["n_wells"], len(part))
        checks.close(f"{fit['compound']}: IC50", fit["ic50"], ic50, rel=IC50_REL_TOL)
        checks.close(f"{fit['compound']}: CI low", fit["ci_low"], low, rel=IC50_REL_TOL)
        checks.close(f"{fit['compound']}: CI high", fit["ci_high"], high, rel=IC50_REL_TOL)
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("directory", type=Path, help="Folder with per_well.csv and result.json")
    parser.add_argument("--report", type=Path, help="Write the checks as JSON here")
    args = parser.parse_args(argv)
    checks = check(args.directory)
    for row in checks.rows:
        mark = "ok  " if row["ok"] else "FAIL"
        print(f"{mark} {row['check']}: product {row['product']!r} reference {row['reference']!r}")
    print(f"{len(checks.rows) - len(checks.failed)}/{len(checks.rows)} checks passed")
    if args.report is not None:
        args.report.write_text(json.dumps(checks.rows, indent=2, default=str) + "\n", encoding="utf-8")
    return 1 if checks.failed else 0


if __name__ == "__main__":
    sys.exit(main())
