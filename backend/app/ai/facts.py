"""Fact packs: every number the LLM may mention, computed in Python, each with an ID.

The model never writes a business number itself. It writes {{F12}} and the renderer
substitutes the formatted value of fact F12. The validator then rejects any bare number
in the model's text that does not match a fact.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Literal

import pandas as pd
from sqlalchemy.orm import Session

from app.core.anomaly import RATIO_METRICS
from app.core.metrics import METRICS, change_pct, load_frame, safe_div
from app.db.models import Anomaly

Unit = Literal["currency", "ratio", "multiple", "count", "pct_change", "share", "days", "p_value"]
FUNNEL = ["cpm", "ctr", "cvr", "cpc", "cpa", "roas"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass
class Fact:
    id: str
    key: str          # stable machine key, e.g. "cvr.change"
    label: str        # human label shown to the model and in the UI
    value: float | None
    unit: Unit
    group: str        # metric | volume | impact | detection | attribution

    @property
    def display(self) -> str:
        return format_value(self.value, self.unit)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["display"] = self.display
        return d


def format_value(v: float | None, unit: str) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "n/a"
    if unit == "currency":
        return f"${v:,.2f}" if abs(v) < 100 else f"${v:,.0f}"
    if unit == "ratio":
        return f"{v * 100:.2f}%"
    if unit == "multiple":
        return f"{v:.2f}x"
    if unit == "count":
        return f"{v:,.0f}"
    if unit == "pct_change":
        return f"{'+' if v > 0 else ''}{v * 100:.1f}%"
    if unit == "share":
        return f"{v * 100:.0f}%"
    if unit == "days":
        n = int(round(v))
        return f"{n} day{'s' if n != 1 else ''}"
    if unit == "p_value":
        return "p < 0.000001" if v < 1e-6 else f"p = {v:.2g}"
    return str(v)


def fmt_range(a: date, b: date) -> str:
    return f"{_MONTHS[a.month - 1]} {a.day}–{_MONTHS[b.month - 1]} {b.day}, {b.year}"


def _unit_for(metric: str) -> Unit:
    u = METRICS[metric].unit
    return "multiple" if metric == "roas" else ("ratio" if u == "ratio" else "currency")


def _period_kpis(df: pd.DataFrame, lo: date, hi: date) -> dict[str, float | None]:
    sl = df[(df["date"] >= lo) & (df["date"] <= hi)]
    sums = {c: (None if sl[c].isna().all() else float(sl[c].sum())) if len(sl) else None
            for c in ("impressions", "clicks", "conversions", "spend", "revenue")}
    out = dict(sums)
    for m in FUNNEL:
        num, den, mult, _ = RATIO_METRICS[m]
        out[m] = safe_div(sums[num], sums[den], mult)
    return out


class FactPack:
    def __init__(self) -> None:
        self.facts: list[Fact] = []
        self.by_key: dict[str, Fact] = {}

    def add(self, key: str, label: str, value: float | None, unit: Unit, group: str) -> Fact | None:
        if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
            return None
        f = Fact(id=f"F{len(self.facts) + 1}", key=key, label=label, value=float(value), unit=unit, group=group)
        self.facts.append(f)
        self.by_key[key] = f
        return f

    def get(self, fid: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fid), None)

    def as_list(self) -> list[dict[str, Any]]:
        return [f.as_dict() for f in self.facts]

    @classmethod
    def from_list(cls, items: list[dict[str, Any]]) -> "FactPack":
        p = cls()
        for d in items:
            f = Fact(d["id"], d["key"], d["label"], d["value"], d["unit"], d["group"])
            p.facts.append(f)
            p.by_key[f.key] = f
        return p


def build_incident_facts(db: Session, primary: Anomaly, related: list[Anomaly]) -> tuple[FactPack, dict[str, Any]]:
    """Facts for one incident (primary anomaly + related metrics on the same campaign)."""
    d = primary.details or {}
    b_lo, b_hi = date.fromisoformat(d["baseline_start"]), date.fromisoformat(d["baseline_end"])
    w_lo, w_hi = primary.window_start, primary.window_end
    df = load_frame(db, primary.dataset_id, b_lo, w_hi, {"campaign_id": [primary.scope_id]})
    base, cur = _period_kpis(df, b_lo, b_hi), _period_kpis(df, w_lo, w_hi)
    b_days, w_days = (b_hi - b_lo).days + 1, (w_hi - w_lo).days + 1
    pack = FactPack()

    pack.add("window.days", "Anomaly window length", w_days, "days", "detection")
    pack.add("baseline.days", "Baseline window length", b_days, "days", "detection")
    if primary.p_value is not None:
        pack.add("detection.p_value", "Statistical significance of the primary change", primary.p_value, "p_value", "detection")

    # funnel metrics: baseline, window, change (all ratio-of-sums over the two windows)
    for m in FUNNEL:
        label = METRICS[m].label
        pack.add(f"{m}.baseline", f"{label} in baseline ({fmt_range(b_lo, b_hi)})", base[m], _unit_for(m), "metric")
        pack.add(f"{m}.window", f"{label} in anomaly window ({fmt_range(w_lo, w_hi)})", cur[m], _unit_for(m), "metric")
        pack.add(f"{m}.change", f"{label} change, window vs baseline", change_pct(cur[m], base[m]), "pct_change", "metric")

    # volumes
    for v, label in (("spend", "Spend"), ("clicks", "Clicks"), ("conversions", "Conversions"), ("impressions", "Impressions")):
        unit: Unit = "currency" if v == "spend" else "count"
        pack.add(f"{v}.window_total", f"{label} in anomaly window (total)", cur[v], unit, "volume")
        bd = safe_div(base[v], b_days)
        wd = safe_div(cur[v], w_days)
        pack.add(f"{v}.baseline_daily", f"{label} per day in baseline", bd, unit, "volume")
        pack.add(f"{v}.window_daily", f"{label} per day in anomaly window", wd, unit, "volume")
        pack.add(f"{v}.daily_change", f"{label} per day, change vs baseline", change_pct(wd, bd), "pct_change", "volume")
    if primary.anomaly_type == "zero_conversion":
        pack.add("conversions.expected", "Conversions expected in the window at the baseline conversion rate", primary.baseline_value, "count", "detection")

    # impact (deterministic, from detection)
    impact_labels = {"excess_spend": "Estimated excess spend", "lost_conversions": "Estimated lost conversions",
                     "lost_revenue": "Estimated lost revenue", "spend_without_conversions": "Spend on days with zero conversions"}
    for a in [primary, *related]:
        for k, v in (a.est_impact or {}).items():
            if k in impact_labels and f"impact.{k}" not in pack.by_key:
                pack.add(f"impact.{k}", impact_labels[k], v, "count" if k == "lost_conversions" else "currency", "impact")

    # attribution for the primary metric
    for dim, attr in (d.get("contributions") or {}).items():
        if dim not in ("device", "ad_group", "region"):
            continue
        top = attr["segments"][0]
        seg = top["segment"]
        pack.add(f"attr.{dim}.top_contribution", f"Share of the change explained by {dim} '{seg}'", top["contribution_share"], "share", "attribution")
        pack.add(f"attr.{dim}.top_traffic", f"Traffic share of {dim} '{seg}'", top["share_of_denominator"], "share", "attribution")
        attr_metric = "CVR" if primary.metric == "conversions" else d.get("metric_label", primary.metric)
        pack.add(f"attr.{dim}.top_change", f"{attr_metric} change in {dim} '{seg}'",
                 top["change_pct"], "pct_change", "attribution")

    context = {
        "campaign_id": primary.scope_id,
        "campaign_name": d.get("campaign_name", primary.scope_id),
        "primary": {"anomaly_id": primary.id, "fact_id": primary.fact_id, "metric": primary.metric,
                    "metric_label": d.get("metric_label", primary.metric), "direction": primary.direction,
                    "anomaly_type": primary.anomaly_type, "severity": primary.severity},
        "related": [{"anomaly_id": a.id, "metric": a.metric, "metric_label": (a.details or {}).get("metric_label", a.metric),
                     "direction": a.direction, "severity": a.severity} for a in related],
        "window": fmt_range(w_lo, w_hi), "baseline": fmt_range(b_lo, b_hi),
        "concentration": {dim: {"segment": attr["top_segment"], "concentrated": attr["concentrated"]}
                          for dim, attr in (d.get("contributions") or {}).items()},
    }
    return pack, context


PLACEHOLDER = re.compile(r"\{\{\s*(F\d+)\s*(?:\|\s*(abs)\s*)?\}\}")


def render(text: str, pack: FactPack) -> tuple[str, list[str]]:
    """Replace {{F#}} with formatted fact values. Returns (rendered, unknown_ids)."""
    unknown: list[str] = []

    def sub(m: re.Match) -> str:
        f = pack.get(m.group(1))
        if not f:
            unknown.append(m.group(1))
            return m.group(0)
        if m.group(2) == "abs" and f.value is not None:
            if f.unit == "pct_change":
                return f"{abs(f.value) * 100:.1f}%"
            return format_value(abs(f.value), f.unit)
        return f.display
    return PLACEHOLDER.sub(sub, text), unknown
