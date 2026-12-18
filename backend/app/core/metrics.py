"""Deterministic metrics engine — the ONLY source of business numbers.

Rules:
* Derived metrics are always ratio-of-sums over raw volumes
  (CTR = sum(clicks) / sum(impressions)), never an average of daily ratios.
* A zero (or unknown) denominator yields None, shown as "—" in the UI.
* Revenue may be unknown (NULL). If all revenue in a slice is unknown, Revenue and ROAS are None.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AdRecord

VOLUMES = ["impressions", "clicks", "conversions", "spend", "revenue"]
BREAKDOWN_DIMENSIONS = ["campaign_id", "ad_group", "channel", "objective", "region", "device"]
Granularity = Literal["day", "week"]


@dataclass(frozen=True)
class MetricDef:
    key: str
    label: str
    numerator: str
    denominator: str | None
    multiplier: float
    unit: Literal["currency", "count", "ratio"]
    higher_is_better: bool
    formula: str
    description: str


METRICS: dict[str, MetricDef] = {m.key: m for m in [
    MetricDef("spend", "Spend", "spend", None, 1, "currency", False, "Σ spend", "Total media cost."),
    MetricDef("impressions", "Impressions", "impressions", None, 1, "count", True, "Σ impressions", "Times ads were shown."),
    MetricDef("clicks", "Clicks", "clicks", None, 1, "count", True, "Σ clicks", "Clicks on ads."),
    MetricDef("conversions", "Conversions", "conversions", None, 1, "count", True, "Σ conversions", "Tracked conversion events."),
    MetricDef("revenue", "Revenue", "revenue", None, 1, "currency", True, "Σ revenue", "Attributed conversion value."),
    MetricDef("ctr", "CTR", "clicks", "impressions", 1, "ratio", True, "Σ clicks ÷ Σ impressions", "Click-through rate."),
    MetricDef("cpc", "CPC", "spend", "clicks", 1, "currency", False, "Σ spend ÷ Σ clicks", "Cost per click."),
    MetricDef("cpm", "CPM", "spend", "impressions", 1000, "currency", False, "Σ spend ÷ Σ impressions × 1000", "Cost per thousand impressions."),
    MetricDef("cvr", "CVR", "conversions", "clicks", 1, "ratio", True, "Σ conversions ÷ Σ clicks", "Click-to-conversion rate."),
    MetricDef("cpa", "CPA", "spend", "conversions", 1, "currency", False, "Σ spend ÷ Σ conversions", "Cost per acquisition (conversion)."),
    MetricDef("roas", "ROAS", "revenue", "spend", 1, "ratio", True, "Σ revenue ÷ Σ spend", "Return on ad spend (revenue per 1 unit of spend)."),
]}
METRIC_KEYS = list(METRICS)
DERIVED_KEYS = [k for k, m in METRICS.items() if m.denominator]


# ------------------------------------------------------------------ primitives
def _clean(x: Any) -> float | None:
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def safe_div(numerator: Any, denominator: Any, multiplier: float = 1.0) -> float | None:
    n, d = _clean(numerator), _clean(denominator)
    if n is None or d is None or d == 0:
        return None
    return n / d * multiplier


def change_pct(current: float | None, previous: float | None) -> float | None:
    """Relative change (0.25 == +25%). None when previous is missing or zero."""
    if current is None or previous is None or previous == 0:
        return None
    return (current - previous) / abs(previous)


def sum_volumes(df: pd.DataFrame) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for col in VOLUMES:
        if col not in df.columns:
            out[col] = None
            continue
        # min_count=1: an all-unknown column sums to NaN (unknown), not 0
        out[col] = _clean(df[col].sum(min_count=1)) if len(df) else (None if col == "revenue" else 0.0)
    for col in ("impressions", "clicks", "conversions", "spend"):
        out[col] = out[col] if out[col] is not None else 0.0
    return out


def derive(volumes: dict[str, float | None]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    for key, m in METRICS.items():
        if m.denominator is None:
            result[key] = volumes.get(m.numerator)
        else:
            result[key] = safe_div(volumes.get(m.numerator), volumes.get(m.denominator), m.multiplier)
    return result


def compute_kpis(df: pd.DataFrame) -> dict[str, float | None]:
    return derive(sum_volumes(df))


# ------------------------------------------------------------------ periods
@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def previous(self) -> "Period":
        end = self.start - timedelta(days=1)
        return Period(end - timedelta(days=self.days - 1), end)

    def as_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


def filter_period(df: pd.DataFrame, p: Period) -> pd.DataFrame:
    return df[(df["date"] >= p.start) & (df["date"] <= p.end)]


# ------------------------------------------------------------------ aggregates
def overview(df: pd.DataFrame, current: Period, compare: Period | None) -> dict[str, Any]:
    cur = compute_kpis(filter_period(df, current))
    prev = compute_kpis(filter_period(df, compare)) if compare else None
    data_min, data_max = (min(df["date"]), max(df["date"])) if len(df) else (None, None)
    compare_covered = bool(compare and data_min and compare.start >= data_min)
    metrics = {}
    for k in METRIC_KEYS:
        p = prev[k] if prev else None
        metrics[k] = {"value": cur[k], "previous": p, "change_pct": change_pct(cur[k], p)}
    return {
        "period": current.as_dict(),
        "compare_period": compare.as_dict() if compare else None,
        "compare_fully_covered": compare_covered,
        "metrics": metrics,
    }


def _bucket(dates: pd.Series, granularity: Granularity) -> pd.Series:
    ts = pd.to_datetime(dates)
    if granularity == "week":
        ts = ts - pd.to_timedelta(ts.dt.weekday, unit="D")  # ISO week, Monday start
    return ts.dt.date


def timeseries(df: pd.DataFrame, granularity: Granularity = "day") -> list[dict[str, Any]]:
    if df.empty:
        return []
    g = df.assign(bucket=_bucket(df["date"], granularity)).groupby("bucket", sort=True)
    sums = g[VOLUMES].sum(min_count=1)
    rows = []
    for bucket, r in sums.iterrows():
        vols = {c: _clean(r[c]) for c in VOLUMES}
        for c in ("impressions", "clicks", "conversions", "spend"):
            vols[c] = vols[c] or 0.0
        rows.append({"date": bucket.isoformat(), **derive(vols)})
    return rows


def breakdown(df: pd.DataFrame, by: str) -> list[dict[str, Any]]:
    if by not in BREAKDOWN_DIMENSIONS:
        raise ValueError(f"Unsupported dimension: {by}")
    if df.empty:
        return []
    key = df[by].fillna("(not set)")
    total_spend = _clean(df["spend"].sum()) or 0.0
    sums = df.assign(_k=key).groupby("_k", sort=False)[VOLUMES].sum(min_count=1)
    names = (
        df.assign(_k=key).groupby("_k")["campaign_name"].first().to_dict() if by == "campaign_id" else {}
    )
    rows = []
    for k, r in sums.iterrows():
        vols = {c: _clean(r[c]) for c in VOLUMES}
        for c in ("impressions", "clicks", "conversions", "spend"):
            vols[c] = vols[c] or 0.0
        rows.append({
            "key": k,
            "label": names.get(k, k),
            **derive(vols),
            "spend_share": safe_div(vols["spend"], total_spend),
        })
    rows.sort(key=lambda r: r["spend"] or 0, reverse=True)
    return rows


# ------------------------------------------------------------------ loading
def load_frame(
    db: Session,
    dataset_id: int,
    start: date | None = None,
    end: date | None = None,
    filters: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    cols = [AdRecord.date, AdRecord.campaign_id, AdRecord.campaign_name, AdRecord.ad_group, AdRecord.channel,
            AdRecord.objective, AdRecord.region, AdRecord.device, AdRecord.impressions, AdRecord.clicks,
            AdRecord.conversions, AdRecord.spend, AdRecord.revenue]
    stmt = select(*cols).where(AdRecord.dataset_id == dataset_id)
    if start:
        stmt = stmt.where(AdRecord.date >= start)
    if end:
        stmt = stmt.where(AdRecord.date <= end)
    for dim, values in (filters or {}).items():
        if values and dim in BREAKDOWN_DIMENSIONS:
            stmt = stmt.where(getattr(AdRecord, dim).in_(values))
    rows = db.execute(stmt).all()
    df = pd.DataFrame(rows, columns=[c.key for c in cols])
    if not df.empty:
        df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce")
    return df


def definitions() -> list[dict[str, Any]]:
    return [
        {"key": m.key, "label": m.label, "unit": m.unit, "higher_is_better": m.higher_is_better,
         "formula": m.formula, "description": m.description}
        for m in METRICS.values()
    ]
