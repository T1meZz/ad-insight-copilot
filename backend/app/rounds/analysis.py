"""Baseline vs observation: anomalies, incidents, attribution. Pure and deterministic, no LLM."""
from __future__ import annotations

import ast
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.business import formula as fx
from app.business.capability import assess, available_fields
from app.business.metric_graph import MetricGraph, compute, is_worse, mix_rate, rel_change, shapley, totals
from app.business.profiles import BusinessProfile, MetricDefinition

CONCENTRATED = 0.70
DOMINANT = 0.50


def plain(x: Any) -> Any:
    """NumPy scalars to Python, NaN and infinity to None: results are stored and sent as JSON."""
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    return None if isinstance(x, float) and not np.isfinite(x) else x


def window(df: pd.DataFrame, lo: date, hi: date) -> pd.DataFrame:
    return df[(df["date"] >= lo) & (df["date"] <= hi)]


def ratio_parts(formula: str) -> tuple[str, str, float] | None:
    """'a / b' or '1000 * a / b' -> (a, b, scale); anything else is not a simple ratio."""
    t = fx.parse(formula)
    if not (isinstance(t, ast.BinOp) and isinstance(t.op, ast.Div) and isinstance(t.right, ast.Name)):
        return None
    n = t.left
    if isinstance(n, ast.Name):
        return n.id, t.right.id, 1.0
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mult) and isinstance(n.left, ast.Constant) and isinstance(n.right, ast.Name):
        return n.right.id, t.right.id, float(n.left.value)
    return None


def daily_values(df: pd.DataFrame, m: MetricDefinition) -> pd.Series:
    g = df.groupby("date")[m.required_fields].sum()
    v = [fx.evaluate(m.formula, r) for r in g.to_dict("records")]
    return pd.Series([np.nan if x is None else x for x in v], index=g.index, dtype=float)


def _p_value(base: pd.DataFrame, cur: pd.DataFrame, m: MetricDefinition) -> float | None:
    a, b = daily_values(base, m).dropna(), daily_values(cur, m).dropna()
    if len(a) < 3 or len(b) < 3 or (a.std() == 0 and b.std() == 0):
        return None
    return float(stats.ttest_ind(b, a, equal_var=False).pvalue)


def _onset(df: pd.DataFrame, m: MetricDefinition) -> str | None:
    """Day that best splits the series into before and after (least squares)."""
    s = daily_values(df, m).dropna()
    if len(s) < 8:
        return None
    x = s.to_numpy()
    cost = [((x[:i] - x[:i].mean()) ** 2).sum() + ((x[i:] - x[i:].mean()) ** 2).sum() for i in range(3, len(x) - 2)]
    return str(s.index[3 + int(np.argmin(cost))])


def _drill(base: pd.DataFrame, cur: pd.DataFrame, m: MetricDefinition, dims: list[str]) -> dict[str, Any]:
    p = ratio_parts(m.formula)
    if not p:
        return {}
    out = {}
    for d in dims:
        r = mix_rate(base, cur, d, *p)
        if r:
            r["segments"] = r["segments"][:12]
            top = r["segments"][0]
            r["top_segment"] = top["segment"]
            r["concentrated"] = bool((top["share_of_change"] or 0) >= CONCENTRATED)
            r["mostly_mix"] = abs(r["mix_effect"]) > abs(r["rate_effect"])
            out[d] = r
    return out


def analyze(df: pd.DataFrame, profile: BusinessProfile, ref: tuple[date, date], obs: tuple[date, date]) -> dict[str, Any]:
    base, cur = window(df, *ref), window(df, *obs)
    cap = assess(pd.concat([base, cur]) if ref != obs else base, profile)
    graph = MetricGraph(profile, set(available_fields(base, profile)) & set(available_fields(cur, profile)))
    vb, vc = (compute(profile, totals(x, profile.fields)) for x in (base, cur))
    nb, nc = max(1, base["date"].nunique()), max(1, cur["date"].nunique())
    for m in profile.metrics:          # the windows differ in length, so volumes are compared per day
        if m.aggregation_method != "ratio_of_sums":
            for v, n in ((vb, nb), (vc, nc)):
                if v[m.metric_id] is not None:
                    v[m.metric_id] /= n  # type: ignore[operator]
    problems = [e["metric_id"] for v in (vb, vc) for e in graph.identity_errors(v)]
    for k in set(problems):
        graph.deps[k] = []          # definitions disagree: do not decompose

    rows, flagged = [], []
    for k, m in graph.metrics.items():
        ch, p = rel_change(vc[k], vb[k]), _p_value(base, cur, m)
        worse = is_worse(m, ch)
        hit = bool(worse and ch is not None and abs(ch) >= m.anomaly_min_change and p is not None and p < profile.anomaly_alpha)
        rows.append({"metric_id": k, "metric_name": m.metric_name, "unit": m.unit, "baseline": vb[k], "current": vc[k], "change": ch,
                     "p_value": p, "worse": worse, "anomalous": hit, "direction_of_improvement": m.direction_of_improvement})
        if hit:
            flagged.append(k)

    kpi = profile.primary_kpi
    attribution = shapley(graph, kpi, vb, vc) if kpi in graph.metrics else None
    share = {d["metric_id"]: d for d in (attribution or {}).get("drivers", [])}
    dims = [d for d in cap["dimensions"] if d != "arm"]
    roots = [k for k in flagged if not any(u in flagged for u in graph.upstream(k))]
    # a cost or return metric can cross its threshold while its driver stays just below: follow the dominant driver down
    info = {x["metric_id"]: x for x in rows}
    refined: dict[str, list[str]] = {}
    for r in roots:
        node = r
        s = shapley(graph, r, vb, vc)
        if s and s["drivers"][0]["share"] and s["drivers"][0]["share"] >= DOMINANT:
            d = info[s["drivers"][0]["metric_id"]]
            if d["worse"] and d["p_value"] is not None and d["p_value"] < profile.anomaly_alpha:
                node = d["metric_id"]
        refined.setdefault(node, []).append(r)
    incidents = []
    for r in refined:
        m = graph.metrics[r]
        drill = _drill(base, cur, m, [d for d in dims if d != "geo"])
        conc = next((d for d in ("device", "audience", "ad_group") if drill.get(d, {}).get("concentrated")), None)
        row = next(x for x in rows if x["metric_id"] == r)
        # a leaf's own share; for a higher node, the sum over its leaves
        parts = [share[x]["share"] for x in graph.leaves(r) if x in share and share[x]["share"] is not None]
        kshare = sum(parts) if parts else None
        incidents.append({
            "root_metric": r, "root_name": m.metric_name, "metrics": [r, *[x for x in graph.downstream(r) if x in flagged]], "path": graph.path(r, kpi),
            "baseline": row["baseline"], "current": row["current"], "change": row["change"], "p_value": row["p_value"], "unit": m.unit,
            "kpi_share": kshare, "onset": _onset(window(df, ref[0], obs[1]) if ref != obs else cur, m), "drilldown": drill,
            "segment": {"dimension": conc, "value": drill[conc]["top_segment"]} if conc else None,
            "mostly_mix": any(v["mostly_mix"] for v in drill.values()),
            "severity": "high" if abs(row["change"]) >= 0.3 or (kshare or 0) >= 0.6 else "medium" if abs(row["change"]) >= 0.2 else "low"})
    incidents.sort(key=lambda i: -(abs(i["kpi_share"]) if i["kpi_share"] is not None else abs(i["change"])))
    for i, x in enumerate(incidents, 1):
        x["key"] = f"I{i}"

    segs = []
    if kpi in graph.metrics and "ad_group" in cur.columns:
        for g, part in cur.groupby("ad_group"):
            t = totals(part, profile.fields)
            segs.append({"ad_group": str(g), "spend": t.get("spend"), "kpi": fx.evaluate(profile.metric(kpi).formula, t)})
    return plain({"reference_window": [str(x) for x in ref], "observation_window": [str(x) for x in obs], "metrics": rows, "graph": graph.describe(vc, vb, flagged),
            "attribution": attribution, "incidents": incidents, "capability": cap, "identity_problems": sorted(set(problems)), "ad_groups": segs,
            "funnel": [{"field": s.field, "label": s.label, "baseline": float(base[s.field].sum()) / nb, "current": float(cur[s.field].sum()) / nc}
                       for s in profile.funnel if s.field in base.columns and s.field in cur.columns],
            "daily": [{"date": str(d), "value": None if pd.isna(v) else float(v)} for d, v in daily_values(window(df, ref[0], obs[1]), profile.metric(kpi)).items()]
            if kpi in graph.metrics else [], "primary_kpi": kpi})
