"""What can this data support? Decided before any analysis runs."""
from __future__ import annotations

from typing import Any

import pandas as pd

from app.business.metric_graph import MetricGraph
from app.business.profiles import BusinessProfile


def available_fields(df: pd.DataFrame, profile: BusinessProfile) -> list[str]:
    return [f for f in profile.fields if f in df.columns and df[f].notna().any()]


def assess(df: pd.DataFrame, profile: BusinessProfile) -> dict[str, Any]:
    have = available_fields(df, profile)
    g = MetricGraph(profile, have)
    dims = [d for d in profile.dimensions if d in df.columns and df[d].nunique(dropna=True) > 1]
    days = int(df["date"].nunique()) if "date" in df.columns and len(df) else 0
    stages = [s for s in profile.funnel if s.field in have]
    arms = set(df["arm"].dropna().unique()) if "arm" in df.columns else set()
    geos = int(df["geo"].nunique()) if "geo" in df.columns else 0
    need = profile.windows.baseline_days + 3
    kpi_ok = profile.primary_kpi in g.metrics

    def cap(key: str, name: str, ok: bool, why: str) -> dict[str, Any]:
        return {"key": key, "name": name, "supported": ok, "reason": why}

    caps = [
        cap("kpis", "KPI calculation", bool(g.metrics), f"{len(g.metrics)} of {len(profile.metrics)} metrics can be computed"),
        cap("primary_kpi", f"Primary KPI ({profile.metric(profile.primary_kpi).metric_name})", kpi_ok,
            "All inputs present" if kpi_ok else "Missing " + ", ".join(g.missing.get(profile.primary_kpi, []))),
        cap("funnel", "Funnel analysis", len(stages) >= 3, f"{len(stages)} of {len(profile.funnel)} funnel stages present"),
        cap("anomaly", "Baseline comparison", days >= need, f"{days} days of data, {need} needed"),
        cap("drilldown", "Dimension drill-down", bool(dims), ", ".join(dims) if dims else "No dimension with two or more values"),
        cap("ab_test", "A/B evaluation", {"control", "treatment"} <= arms,
            "Randomized arms present" if {"control", "treatment"} <= arms else "No control and treatment arms in the data"),
        cap("did", "Difference-in-differences", geos >= 6 and days >= 14,
            f"{geos} geographic units and {days} days" + ("" if geos >= 6 and days >= 14 else "; needs at least 6 units and 14 days")),
    ]
    missing = sorted({f for v in g.missing.values() for f in v})
    return {"available_fields": have, "missing_fields": missing, "available_metrics": list(g.metrics), "unavailable_metrics": g.missing,
            "dimensions": dims, "days": days, "capabilities": caps,
            "suggestions": [f"Add '{f}' to enable {', '.join(k for k, v in g.missing.items() if f in v)}" for f in missing],
            "scope": "full" if kpi_ok and days >= need else "reduced"}
