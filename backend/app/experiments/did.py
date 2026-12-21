"""Difference-in-differences with geographic units.

Each unit is collapsed to one pre and one post value (log scale), which avoids the overstated precision
of treating correlated daily rows as independent. Inference is at the unit level: Welch t plus a
permutation test. Staggered adoption uses cohort-specific effects against not-yet-treated units, not TWFE.
"""
from __future__ import annotations

import math
from datetime import date
from itertools import combinations
from typing import Any, Iterable

import numpy as np
import pandas as pd
from scipy import stats

from app.business import formula as fx
from app.business.profiles import MetricDefinition

MIN_UNITS = 3
PRETREND_ALPHA = 0.05


def _unit_metric(df: pd.DataFrame, metric: MetricDefinition, by: list[str]) -> pd.Series:
    g = df.groupby(by)[metric.required_fields].sum()
    v = [fx.evaluate(metric.formula, r) for r in g.to_dict("records")]
    return pd.Series([math.log(x) if x and x > 0 else np.nan for x in v], index=g.index)


def _welch(a: np.ndarray, b: np.ndarray, alpha: float) -> tuple[float, float, float, float, float]:
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se = math.sqrt(va + vb)
    d = float(a.mean() - b.mean())
    if se == 0:
        return d, 0.0, float("nan"), d, d
    df = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
    q = stats.t.ppf(1 - alpha / 2, df)
    return d, se, float(2 * stats.t.sf(abs(d / se), df)), d - q * se, d + q * se


def _permutation_p(values: np.ndarray, k: int, observed: float, rng: np.random.Generator, cap: int = 3000) -> float:
    n = len(values)
    if math.comb(n, k) <= cap:
        sets: Iterable = combinations(range(n), k)
    else:
        sets = (rng.choice(n, k, replace=False) for _ in range(cap))
    tot, hits, m = values.sum(), 0, 0
    for s in sets:
        a = values[list(s)].sum()
        hits += abs(a / k - (tot - a) / (n - k)) >= abs(observed) - 1e-12
        m += 1
    return hits / m


def pretrend(pre: pd.DataFrame, metric: MetricDefinition, treated: set[str]) -> dict[str, Any]:
    daily = _unit_metric(pre, metric, ["geo", "date"]).dropna()
    slopes: dict[str, float] = {}
    for geo, s in daily.groupby(level="geo"):
        x = np.array([d.toordinal() for d in s.index.get_level_values("date")], float)
        if len(x) >= 5:
            slopes[str(geo)] = float(np.polyfit(x - x.mean(), s.to_numpy(), 1)[0])
    a, b = (np.array([v for g, v in slopes.items() if (g in treated) == w]) for w in (True, False))
    if len(a) < MIN_UNITS or len(b) < MIN_UNITS:
        return {"testable": False, "passed": False, "p_value": None, "note": "Not enough pre-period data to check parallel trends."}
    d, _, p, lo, hi = _welch(a, b, 0.05)
    return {"testable": True, "passed": not p < PRETREND_ALPHA, "p_value": p, "slope_difference_per_day": d, "ci_low": lo, "ci_high": hi,
            "note": "Failing to reject is not proof of parallel trends; it only means no divergence was detected."}


def estimate(df: pd.DataFrame, metric: MetricDefinition, treated: Iterable[str], start: date, alpha: float = 0.05, seed: int = 0) -> dict[str, Any]:
    """df: geo, date and fields. Rows before `start` are the pre-period."""
    tr = {str(g) for g in treated}
    df = df.assign(geo=df["geo"].astype(str))
    pre, post = df[df["date"] < start], df[df["date"] >= start]
    out: dict[str, Any] = {"metric_id": metric.metric_id, "metric_name": metric.metric_name, "unit": metric.unit, "lift": None, "ci_low": None, "ci_high": None,
                           "p_value": None, "se_log": None, "treated_units": sorted(tr), "control_units": sorted(set(df["geo"]) - tr)}
    a, b = _unit_metric(pre, metric, ["geo"]), _unit_metric(post, metric, ["geo"])
    delta = (b - a).dropna()
    t, c = delta[delta.index.isin(tr)].to_numpy(), delta[~delta.index.isin(tr)].to_numpy()
    if len(t) < MIN_UNITS or len(c) < MIN_UNITS:
        out["problem"] = f"Needs at least {MIN_UNITS} treated and {MIN_UNITS} control units with data."
        return out
    d, se, p, lo, hi = _welch(t, c, alpha)
    vals = np.concatenate([t, c])
    agg = lambda part, w: fx.evaluate(metric.formula, part[part["geo"].isin(tr) == w][metric.required_fields].sum().to_dict())  # noqa: E731
    lvl = a[a.index.isin(tr)].mean() - a[~a.index.isin(tr)].mean()
    out.update(lift=math.exp(d) - 1, ci_low=math.exp(lo) - 1, ci_high=math.exp(hi) - 1, p_value=p, se_log=se,
               p_permutation=_permutation_p(vals, len(t), d, np.random.default_rng(seed)),
               mde=math.exp((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(0.8)) * se) - 1,
               treatment_pre=agg(pre, True), treatment_post=agg(post, True), control_pre=agg(pre, False), control_post=agg(post, False),
               control=agg(post, False), treatment=agg(post, True),
               pretrend=pretrend(pre, metric, tr), baseline_gap=math.exp(float(lvl)) - 1, event_study=event_study(df, metric, tr, start))
    return out


def event_study(df: pd.DataFrame, metric: MetricDefinition, treated: set[str], start: date, bin_days: int = 2) -> list[dict[str, Any]]:
    """Treated-minus-control gap per time bin, relative to the average pre-period gap."""
    rel = df["date"].map(lambda d: (d - start).days // bin_days)
    v = _unit_metric(df.assign(_b=rel), metric, ["geo", "_b"]).unstack("_b")
    pre = [k for k in v.columns if k < 0]
    if not pre:
        return []
    v = v.sub(v[pre].mean(axis=1), axis=0)
    rows = []
    for k in v.columns:
        a, b = v.loc[v.index.isin(treated), k].dropna().to_numpy(), v.loc[~v.index.isin(treated), k].dropna().to_numpy()
        if len(a) >= 2 and len(b) >= 2:
            d, _, _, lo, hi = _welch(a, b, 0.05)
            rows.append({"day": int(k) * bin_days, "effect": math.exp(d) - 1, "ci_low": math.exp(lo) - 1, "ci_high": math.exp(hi) - 1, "period": "pre" if k < 0 else "post"})
    return rows


def staggered(df: pd.DataFrame, metric: MetricDefinition, adoption: dict[str, date | None], horizon_days: int = 7, seed: int = 0, draws: int = 200) -> dict[str, Any]:
    """Average of cohort effects, each against units not yet treated by the end of its window."""
    df = df.assign(geo=df["geo"].astype(str))
    cohorts = sorted({d for d in adoption.values() if d})
    parts: dict[date, tuple[pd.Series, list[str], list[str]]] = {}
    for g in cohorts:
        lo, hi = g.toordinal() - horizon_days, g.toordinal() + horizon_days
        o = df["date"].map(lambda d: d.toordinal())
        delta = (_unit_metric(df[(o >= g.toordinal()) & (o < hi)], metric, ["geo"]) - _unit_metric(df[(o >= lo) & (o < g.toordinal())], metric, ["geo"])).dropna()
        t = [u for u, d in adoption.items() if d == g and u in delta.index]
        c = [u for u, d in adoption.items() if (d is None or d.toordinal() >= hi) and u in delta.index]
        if len(t) >= 2 and len(c) >= 2:
            parts[g] = (delta, t, c)
    if not parts:
        return {"lift": None, "problem": "No cohort has enough not-yet-treated units to compare with."}

    def att(pick) -> float:
        num = den = 0.0
        for delta, t, c in parts.values():
            tt, cc = pick(t), pick(c)
            num += len(t) * (delta[tt].mean() - delta[cc].mean())
            den += len(t)
        return num / den

    est = att(lambda u: u)
    rng = np.random.default_rng(seed)
    b = np.array([att(lambda u: list(rng.choice(u, len(u)))) for _ in range(draws)])
    lo, hi = np.quantile(b, [0.025, 0.975])
    return {"lift": math.exp(est) - 1, "ci_low": math.exp(lo) - 1, "ci_high": math.exp(hi) - 1, "se_log": float(b.std(ddof=1)), "cohorts": len(parts),
            "method": "Cohort DID against not-yet-treated units, unit bootstrap"}
