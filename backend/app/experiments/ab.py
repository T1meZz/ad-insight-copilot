"""A/B evaluation for ratio metrics.

Users are randomized, but CTR, CVR, CPA and ROAS are ratios of totals, so a t-test on per-row values
is wrong. Uncertainty comes from a jackknife over geo x day blocks that contain both arms. It works for
any metric formula, keeps numerator/denominator covariance, and cancels shocks shared by the two arms.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.business import formula as fx
from app.business.profiles import MetricDefinition

MIN_BLOCKS = 10
SRM_ALPHA = 0.001


def sample_size_proportion(baseline: float, mde_rel: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Units per arm to detect a relative change in a proportion (two-sided)."""
    if not 0 < baseline < 1 or mde_rel == 0 or not 0 < baseline * (1 + mde_rel) < 1:
        raise ValueError("Baseline and baseline x (1 + MDE) must be between 0 and 1.")
    p1, p2 = baseline, baseline * (1 + mde_rel)
    pb = (p1 + p2) / 2
    za, zb = stats.norm.ppf(1 - alpha / 2), stats.norm.ppf(power)
    return math.ceil((za * math.sqrt(2 * pb * (1 - pb)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p2 - p1) ** 2)


def power_from_se(effect: float, se: float, alpha: float = 0.05) -> float | None:
    if not se or se <= 0:
        return None
    za = stats.norm.ppf(1 - alpha / 2)
    return float(stats.norm.sf(za - abs(effect) / se) + stats.norm.cdf(-za - abs(effect) / se))


def obrien_fleming_alpha(information_fraction: float, alpha: float = 0.05) -> float:
    """Alpha that may be spent by an interim look (Lan-DeMets, O'Brien-Fleming type)."""
    t = min(max(information_fraction, 1e-6), 1.0)
    return float(2 * stats.norm.sf(stats.norm.ppf(1 - alpha / 2) / math.sqrt(t)))


def srm(users_control: float, users_treatment: float, expected_treatment: float = 0.5) -> dict[str, Any]:
    n = users_control + users_treatment
    if n <= 0:
        return {"p_value": None, "mismatch": True, "treatment_share": None}
    p = float(stats.chisquare([users_control, users_treatment], [n * (1 - expected_treatment), n * expected_treatment]).pvalue)
    return {"p_value": p, "mismatch": p < SRM_ALPHA, "treatment_share": users_treatment / n}


def holm(pvals: list[float]) -> list[float]:
    order = np.argsort(pvals)
    out, running = [0.0] * len(pvals), 0.0
    for i, k in enumerate(order):
        running = max(running, min(1.0, (len(pvals) - i) * pvals[k]))
        out[k] = running
    return out


def compare(df: pd.DataFrame, metric: MetricDefinition, alpha: float = 0.05) -> dict[str, Any]:
    """Relative lift of treatment over control with a block-jackknife confidence interval."""
    fields = metric.required_fields
    piv = df[df["arm"].isin(["control", "treatment"])].groupby(["geo", "date", "arm"])[fields].sum().unstack("arm")
    piv = piv.dropna()
    B = len(piv)
    c, t = piv.xs("control", axis=1, level="arm")[fields].to_numpy(float), piv.xs("treatment", axis=1, level="arm")[fields].to_numpy(float)
    sc, st = c.sum(0), t.sum(0)
    ev = lambda s: fx.evaluate(metric.formula, dict(zip(fields, s)))  # noqa: E731
    mc, mt = ev(sc), ev(st)
    out: dict[str, Any] = {"metric_id": metric.metric_id, "metric_name": metric.metric_name, "unit": metric.unit, "control": mc, "treatment": mt,
                           "blocks": B, "lift": None, "ci_low": None, "ci_high": None, "p_value": None, "se_log": None}
    if B < MIN_BLOCKS or mc is None or mt is None or mc <= 0 or mt <= 0:
        out["problem"] = "Too few blocks or an undefined metric in one arm."
        return out
    th = math.log(mt / mc)
    reps = []
    for i in range(B):
        a, b = ev(sc - c[i]), ev(st - t[i])
        if a and b and a > 0 and b > 0:
            reps.append(math.log(b / a))
    r = np.asarray(reps)
    se = math.sqrt((len(r) - 1) / len(r) * ((r - r.mean()) ** 2).sum())
    if se == 0:
        out["problem"] = "No variation between blocks."
        return out
    q = stats.t.ppf(1 - alpha / 2, B - 1)
    out.update(lift=math.exp(th) - 1, ci_low=math.exp(th - q * se) - 1, ci_high=math.exp(th + q * se) - 1,
               p_value=float(2 * stats.t.sf(abs(th / se), B - 1)), se_log=se, absolute_effect=mt - mc,
               mde=math.exp((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(0.8)) * se) - 1)
    return out


def guardrail_status(results: list[dict[str, Any]], margins: dict[str, float], directions: dict[str, str]) -> list[dict[str, Any]]:
    """Harm beyond the margin that is also statistically clear is a violation. One-sided, Holm-adjusted."""
    rows, ps = [], []
    for r in results:
        hi = directions[r["metric_id"]] == "higher"
        if r["lift"] is None:
            rows.append({**r, "margin": margins[r["metric_id"]], "harm": None, "status": "unknown"})
            ps.append(1.0)
            continue
        z = math.log1p(r["lift"]) / r["se_log"] * (-1 if hi else 1)
        rows.append({**r, "margin": margins[r["metric_id"]], "harm": -r["lift"] if hi else r["lift"]})
        ps.append(float(stats.norm.sf(z)))
    for r, p in zip(rows, holm(ps) if ps else []):
        if r.get("status") == "unknown":
            continue
        worst = -r["ci_low"] if directions[r["metric_id"]] == "higher" else r["ci_high"]
        r["p_harm_adjusted"] = p
        r["status"] = "violated" if r["harm"] > r["margin"] and p < 0.05 else "ok" if worst <= r["margin"] else "at_risk"
    return rows
