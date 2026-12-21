"""From experiment rows to an outcome. Pure; the app and the benchmark both call it."""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.business.profiles import BusinessProfile
from app.experiments import ab, did
from app.experiments.decision import DecisionInput, decide
from app.rounds.analysis import daily_values, plain, window

BUDGET_ACTIONS = {"budget_change", "budget_reallocate"}


def choose_design(action_type: str) -> tuple[str, str]:
    if action_type in BUDGET_ACTIONS:
        return "geo", "Budget is shared, so a user split would let the arms affect each other. Regions are randomized instead and compared with difference-in-differences."
    return "ab", "Users can be split at random, which gives the strongest evidence."


def plan(df: pd.DataFrame, profile: BusinessProfile, action_type: str, design: str | None = None) -> dict[str, Any]:
    """Frozen before launch: metric, duration, detectable effect."""
    d, why = choose_design(action_type) if design is None else (design, "Chosen by the reviewer.")
    w, m = profile.windows, profile.metric(profile.primary_kpi)
    days = w.observation_days
    recent = df[df["date"] > df["date"].max() - timedelta(days)]
    mde = None
    funnel = [f.field for f in reversed(profile.funnel) if f.field in recent.columns]
    # the event behind the KPI; for revenue KPIs that is the last funnel stage
    count = next((f for f in funnel if f in m.required_fields), funnel[0] if funnel else None)
    z = stats.norm.ppf(0.975) + stats.norm.ppf(0.8)
    if d == "ab" and count and recent[count].sum() > 0:
        mde = math.exp(z * math.sqrt(4 * 1.3 / float(recent[count].sum()))) - 1
        basis = "Poisson approximation on recent volume with 30% overdispersion"
    elif d == "geo" and "geo" in recent.columns:
        mid = recent["date"].max() - timedelta(days // 2)
        a, b = (did._unit_metric(x, m, ["geo"]) for x in (recent[recent["date"] <= mid], recent[recent["date"] > mid]))
        ch = (b - a).dropna()
        mde = math.exp(z * float(ch.std(ddof=1)) * math.sqrt(4 / len(ch))) - 1 if len(ch) >= 6 else None
        basis = "Spread of region-level changes in recent data"
    else:
        basis = "Not enough data to estimate"
    return plain({"design": d, "why": why, "method": {"ab": "ab_test", "geo": "did"}.get(d, "observational"), "primary_metric": m.metric_id,
            "guardrails": [g.model_dump() for g in profile.guardrails], "randomization_unit": {"ab": "user", "geo": "region"}.get(d, "none"),
            "learning_days": w.learning_days, "analysis_days": days, "total_days": w.learning_days + days, "split": 0.5, "alpha": 0.05, "power_target": 0.8,
            "mde": mde, "mde_basis": basis, "min_business_lift": profile.min_business_lift})


def evaluate(df: pd.DataFrame, profile: BusinessProfile, exp_plan: dict[str, Any], start: date, last: date, as_of: date,
             treated_geos: list[str] | None = None, lag_curve: list[float] | None = None) -> dict[str, Any]:
    """start: first treated day; last: last delivered day; as_of: day the data was pulled."""
    m, design = profile.metric(profile.primary_kpi), exp_plan["design"]
    first = start + timedelta(exp_plan["learning_days"])
    end = min(last, first + timedelta(exp_plan["analysis_days"] - 1))
    observed = max(0, (end - first).days + 1)
    post = window(df, first, end)
    mat = 1.0
    if lag_curve and observed:
        mat = float(np.mean([min(1.0, sum(lag_curve[: max(0, (as_of - (first + timedelta(i))).days) + 1])) for i in range(observed)]))
    guards = [g for g in profile.guardrails if g.metric_id in {x.metric_id for x in profile.metrics if set(x.required_fields) <= set(df.columns)}]
    margins, dirs = {g.metric_id: g.max_relative_harm for g in guards}, {g.metric_id: profile.metric(g.metric_id).direction_of_improvement for g in guards}
    res: dict[str, Any] = {"srm": None, "pretrend": None}
    look = ab.obrien_fleming_alpha(observed / exp_plan["analysis_days"], exp_plan["alpha"]) if observed else 0.0
    if not observed:
        prim, gr = {"lift": None, "p_value": None, "problem": "No days after the learning period yet."}, []
    elif design == "ab":
        prim = ab.compare(post, m, exp_plan["alpha"])
        gr = [ab.compare(post, profile.metric(g.metric_id)) for g in guards]
        if "users" in post.columns:
            u = post.groupby("arm")["users"].sum()
            res["srm"] = ab.srm(float(u.get("control", 0)), float(u.get("treatment", 0)), exp_plan["split"])
    elif design == "geo":
        pre = window(df, start - timedelta(profile.windows.baseline_days), start - timedelta(1))
        both = pd.concat([pre, post])
        prim = did.estimate(both, m, treated_geos or [], first, exp_plan["alpha"])
        gr = [did.estimate(both, profile.metric(g.metric_id), treated_geos or [], first) for g in guards]
        res["pretrend"] = prim.get("pretrend")
    else:
        pre = window(df, start - timedelta(profile.windows.baseline_days), start - timedelta(1))
        a, b = daily_values(pre, m).mean(), daily_values(post, m).mean()
        prim, gr = {"lift": None if not a or pd.isna(a) or pd.isna(b) else float(b / a - 1), "p_value": None, "control": float(a), "treatment": float(b), "metric_name": m.metric_name}, []
    guard = ab.guardrail_status(gr, margins, dirs) if gr else []
    dec = decide(DecisionInput(method=exp_plan["method"], lift=prim.get("lift"), p_value=prim.get("p_value"), direction=m.direction_of_improvement, alpha=exp_plan["alpha"],
                               min_business_lift=exp_plan["min_business_lift"], planned_days=exp_plan["analysis_days"], observed_days=observed, maturity=mat,
                               srm_mismatch=bool(res["srm"] and res["srm"]["mismatch"]), pretrend_passed=bool(res["pretrend"]["passed"]) if res["pretrend"] else design != "geo",
                               permutation_p=prim.get("p_permutation"), guardrails=guard, problem=prim.get("problem")))
    series = []
    if design in ("ab", "geo") and observed:
        for arm, part in window(df, start, end).groupby("arm"):
            if arm in ("control", "treatment"):
                series += [{"date": str(d), "arm": arm, "value": None if pd.isna(v) else float(v)} for d, v in daily_values(part, m).items()]
    return plain({**dec, **res, "method": exp_plan["method"], "design": design, "primary": {k: v for k, v in prim.items() if k not in ("pretrend",)}, "guardrails": [{k: v for k, v in g.items() if k not in ("pretrend", "event_study")} for g in guard],
            "maturity": mat, "observed_days": observed, "planned_days": exp_plan["analysis_days"], "interim": observed < exp_plan["analysis_days"], "alpha_at_this_look": look,
            "window": [str(first), str(end)], "learning_days_excluded": exp_plan["learning_days"], "daily": series, "direction": m.direction_of_improvement})
