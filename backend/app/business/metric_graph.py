"""Dynamic metric graph and deterministic attribution.

The graph contains only the metrics the data can support. Contributions use exact Shapley values
over a metric's leaf drivers, so interaction terms are shared out and do not depend on an
arbitrary order; the order-sensitivity range is reported alongside.
"""
from __future__ import annotations

import math
from itertools import combinations, permutations
from typing import Any, Iterable

import pandas as pd

from app.business import formula as fx
from app.business.profiles import BusinessProfile, MetricDefinition

IDENTITY_TOLERANCE = 0.01


def totals(df: pd.DataFrame, fields: Iterable[str]) -> dict[str, float | None]:
    return {f: (float(df[f].sum()) if f in df.columns and df[f].notna().any() else None) for f in fields}


def compute(profile: BusinessProfile, sums: dict[str, float | None]) -> dict[str, float | None]:
    return {m.metric_id: fx.evaluate(m.formula, sums) for m in profile.metrics}


def rel_change(cur: float | None, base: float | None) -> float | None:
    return None if cur is None or base in (None, 0) else (cur - base) / abs(base)


def is_worse(m: MetricDefinition, change: float | None) -> bool:
    if change is None or m.direction_of_improvement == "neutral":
        return False
    return change < 0 if m.direction_of_improvement == "higher" else change > 0


class MetricGraph:
    def __init__(self, profile: BusinessProfile, available_fields: Iterable[str]):
        self.profile = profile
        have = set(available_fields)
        self.metrics = {m.metric_id: m for m in profile.metrics if set(m.required_fields) <= have}
        self.missing = {m.metric_id: sorted(set(m.required_fields) - have) for m in profile.metrics if m.metric_id not in self.metrics}
        # an edge set is usable only when every driver in the decomposition is itself computable
        self.deps = {k: (m.dependencies if m.dependencies and all(d in self.metrics for d in m.dependencies) else [])
                     for k, m in self.metrics.items()}

    def upstream(self, mid: str) -> list[str]:
        out: list[str] = []
        for d in self.deps.get(mid, []):
            out += [x for x in [d, *self.upstream(d)] if x not in out]
        return out

    def downstream(self, mid: str) -> list[str]:
        return [k for k in self.metrics if mid in self.upstream(k)]

    def leaves(self, mid: str) -> list[str]:
        ds = self.deps.get(mid, [])
        return list(dict.fromkeys(x for d in ds for x in self.leaves(d))) if ds else [mid]

    def path(self, src: str, dst: str) -> list[str]:
        """Driver -> ... -> affected metric."""
        if src == dst:
            return [src]
        for d in self.deps.get(dst, []):
            p = self.path(src, d)
            if p:
                return [*p, dst]
        return []

    def eval_from_leaves(self, mid: str, leaf_values: dict[str, float | None]) -> float | None:
        ds = self.deps.get(mid, [])
        if not ds:
            return leaf_values.get(mid)
        return fx.evaluate(self.metrics[mid].decomposition or "", {d: self.eval_from_leaves(d, leaf_values) for d in ds})

    def identity_errors(self, values: dict[str, float | None]) -> list[dict[str, Any]]:
        """A decomposition is only valid when definitions, denominators and grain agree. Check it on the data."""
        out = []
        for k, ds in self.deps.items():
            if not ds or values.get(k) is None:
                continue
            alt = fx.evaluate(self.metrics[k].decomposition or "", values)
            if alt is None or abs(alt - values[k]) > IDENTITY_TOLERANCE * max(abs(values[k]), 1e-12):
                out.append({"metric_id": k, "direct": values[k], "from_drivers": alt})
        return out

    def describe(self, cur: dict[str, float | None] | None = None, base: dict[str, float | None] | None = None,
                 flagged: Iterable[str] = ()) -> dict[str, Any]:
        fl = set(flagged)
        nodes = []
        for k, m in self.metrics.items():
            c, b = (cur or {}).get(k), (base or {}).get(k)
            nodes.append({"metric_id": k, "metric_name": m.metric_name, "formula": m.formula, "decomposition": m.decomposition if self.deps[k] else None,
                          "dependencies": self.deps[k], "unit": m.unit, "direction_of_improvement": m.direction_of_improvement,
                          "aggregation_method": m.aggregation_method, "required_fields": m.required_fields,
                          "metric_definition_version": m.metric_definition_version, "note": m.note, "baseline": b, "current": c,
                          "change": rel_change(c, b), "anomalous": k in fl, "is_primary_kpi": k == self.profile.primary_kpi})
        return {"nodes": nodes, "edges": [{"from": d, "to": k} for k, ds in self.deps.items() for d in ds],
                "unavailable": [{"metric_id": k, "metric_name": self.profile.metric(k).metric_name, "missing_fields": v} for k, v in self.missing.items()]}


# ------------------------------------------------------------------ attribution
def shapley(graph: MetricGraph, target: str, base: dict[str, float | None], cur: dict[str, float | None], max_factors: int = 7) -> dict[str, Any] | None:
    """Exact Shapley contribution of each leaf driver to target(current) - target(baseline)."""
    leaves = graph.leaves(target)
    if leaves == [target] or len(leaves) > max_factors or any(base.get(x) is None or cur.get(x) is None for x in leaves):
        return None
    n = len(leaves)
    cache: dict[frozenset, float | None] = {}

    def f(s: frozenset) -> float | None:
        if s not in cache:
            cache[s] = graph.eval_from_leaves(target, {x: (cur if x in s else base)[x] for x in leaves})
        return cache[s]

    f0, f1 = f(frozenset()), f(frozenset(leaves))
    if f0 is None or f1 is None or any(f(frozenset(c)) is None for r in range(n + 1) for c in combinations(leaves, r)):
        return None
    total = f1 - f0
    rows = []
    for x in leaves:
        others = [y for y in leaves if y != x]
        phi, marg = 0.0, []
        for r in range(n):
            w = math.factorial(r) * math.factorial(n - r - 1) / math.factorial(n)
            for c in combinations(others, r):
                d = f(frozenset({*c, x})) - f(frozenset(c))  # type: ignore[operator]
                phi += w * d
                marg.append(d)
        rows.append({"metric_id": x, "metric_name": graph.metrics[x].metric_name, "contribution": phi,
                     "share": phi / total if abs(total) > 1e-12 else None, "min_marginal": min(marg), "max_marginal": max(marg),
                     "change": rel_change(cur[x], base[x])})
    rows.sort(key=lambda r: -abs(r["contribution"]))
    return {"target": target, "baseline": f0, "current": f1, "total_change": total, "drivers": rows,
            "method": "Exact Shapley over leaf drivers", "evidence_type": "mathematical_attribution"}


def sequential_contributions(graph: MetricGraph, target: str, base: dict, cur: dict) -> dict[tuple[str, ...], dict[str, float]]:
    """Order-by-order waterfall, used in tests to show why a single order is arbitrary."""
    out = {}
    leaves = graph.leaves(target)
    for order in permutations(leaves):
        vals, prev, row = dict(base), graph.eval_from_leaves(target, base), {}
        for x in order:
            vals[x] = cur[x]
            now = graph.eval_from_leaves(target, vals)
            row[x], prev = now - prev, now  # type: ignore[operator]
        out[order] = row
    return out


def mix_rate(df_base: pd.DataFrame, df_cur: pd.DataFrame, dim: str, num: str, den: str, scale: float = 1.0) -> dict[str, Any] | None:
    """Split a ratio's change into within-segment rate effects and traffic-mix effects (midpoint method, exact)."""
    if dim not in df_base.columns or dim not in df_cur.columns:
        return None
    a, b = df_base.groupby(dim)[[num, den]].sum(), df_cur.groupby(dim)[[num, den]].sum()
    segs = [s for s in a.index.union(b.index)]
    if len(segs) < 2 or a[den].sum() <= 0 or b[den].sum() <= 0:
        return None
    R0, R1 = a[num].sum() / a[den].sum(), b[num].sum() / b[den].sum()
    rows = []
    for s in segs:
        d0, d1 = float(a[den].get(s, 0)), float(b[den].get(s, 0))
        w0, w1 = d0 / a[den].sum(), d1 / b[den].sum()
        r0 = float(a[num].get(s, 0)) / d0 if d0 else None
        r1 = float(b[num].get(s, 0)) / d1 if d1 else None
        q0, q1 = (r0 if r0 is not None else r1), (r1 if r1 is not None else r0)
        if q0 is None or q1 is None:
            continue
        rows.append({"segment": str(s), "baseline_rate": r0 and r0 * scale, "current_rate": r1 and r1 * scale, "baseline_share": w0, "current_share": w1,
                     "rate_effect": (q1 - q0) * (w0 + w1) / 2 * scale,
                     "mix_effect": (w1 - w0) * ((q0 + q1) / 2 - (R0 + R1) / 2) * scale})
    total = (R1 - R0) * scale
    for r in rows:
        r["share_of_change"] = (r["rate_effect"] + r["mix_effect"]) / total if abs(total) > 1e-12 else None
    rows.sort(key=lambda r: -abs(r["rate_effect"] + r["mix_effect"]))
    return {"dimension": dim, "total_change": total, "rate_effect": sum(r["rate_effect"] for r in rows), "mix_effect": sum(r["mix_effect"] for r in rows),
            "segments": rows, "evidence_type": "mathematical_attribution"}
