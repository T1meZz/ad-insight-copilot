"""SIMULATION. A small advertising market with hidden true parameters.

Pure functions over a JSON-serializable `world`. Randomness is keyed by (seed, day, ad group, geo, arm), so a
run is reproducible, independent of call order, and survives a restart. Modelled: day-of-week, market drift,
diminishing returns to budget, creative fatigue, audience saturation, learning period, conversion delay, noise.
Nothing in `world` may be shown to the strategy side; agents see only `reported_rows()`.
"""
from __future__ import annotations

import copy
import math
from datetime import date, timedelta
from typing import Any

import numpy as np

N_GEOS = 12
LAG = [0.62, 0.24, 0.10, 0.04]            # share of conversions reported 0..3 days after the click
LEARNING_DAYS, LEARNING_PENALTY = 3, 0.93
DOW = [1.02, 1.0, 0.99, 1.0, 1.03, 0.98, 0.98]

# field -> (parent field, base rate). Fields in `lagged` are reported with delay.
BUSINESS: dict[str, dict[str, Any]] = {
    "ecommerce": {"rates": {"clicks": ("impressions", 0.016), "add_to_cart": ("clicks", 0.12), "orders": ("add_to_cart", 0.42), "conversions": ("orders", 0.80)},
                  "value": ("conversions", 62.0), "lagged": ["conversions"], "budget": 12000.0, "cpm": 8.0, "landing": "add_to_cart"},
    "app_acquisition": {"rates": {"clicks": ("impressions", 0.020), "installs": ("clicks", 0.18), "activations": ("installs", 0.55), "retained_d1": ("installs", 0.38),
                                  "retained_d7": ("installs", 0.15), "payers": ("installs", 0.035)},
                        "value": ("payers", 18.0), "lagged": ["payers"], "budget": 9000.0, "cpm": 6.0, "landing": "installs"},
    "lead_generation": {"rates": {"clicks": ("impressions", 0.013), "leads": ("clicks", 0.09), "qualified_leads": ("leads", 0.45), "contracts": ("qualified_leads", 0.12)},
                        "value": None, "lagged": ["qualified_leads"], "budget": 11000.0, "cpm": 12.0, "landing": "leads"},
    "brand_awareness": {"rates": {"video_views": ("impressions", 0.31), "engagements": ("impressions", 0.021)},
                        "value": None, "lagged": [], "budget": 7000.0, "cpm": 5.0, "landing": "engagements"},
}
ACTIONS = ["landing_page_fix", "creative_refresh", "audience_expand", "budget_change", "budget_reallocate", "bid_adjust", "pause_ad_group", "resume_ad_group"]


def new_world(business_type: str, seed: int, start: date, issues: list[dict[str, Any]] | None = None, drift: float = 0.0, budget_scale: float = 1.0, fatigue_scale: float = 1.0) -> dict[str, Any]:
    """issues: [{day, field, device, mult}] multiply a true rate from that day on (a hidden incident).
    `unfixable`: the cause is not the page, so repairing the page does not help."""
    b = BUSINESS[business_type]
    rng = np.random.default_rng([seed, 991])
    groups = []
    for name, dev, aud, share, ctr, cvr, size in [
        ("Prospecting Mobile", "mobile", "prospecting", 0.34, 1.00, 0.90, 9e6), ("Prospecting Desktop", "desktop", "prospecting", 0.26, 0.80, 0.95, 6e6),
        ("Retargeting Mobile", "mobile", "retargeting", 0.22, 1.30, 1.45, 2.2e6), ("Retargeting Desktop", "desktop", "retargeting", 0.18, 1.10, 1.60, 1.8e6)]:
        bud = b["budget"] * share * budget_scale
        groups.append({"name": name, "device": dev, "audience": aud, "budget": bud, "ref_budget": bud, "bid": 1.0, "paused": False, "ctr": ctr * rng.lognormal(0, .05),
                       "conv": cvr * rng.lognormal(0, .05), "cpm": rng.lognormal(0, .05), "aud_size": size, "dilution": 1.0, "creative_age": int(rng.integers(0, 6)),
                       "creative_q": 1.0, "fatigue": float(rng.uniform(.006, .014)) * fatigue_scale, "cum_users": 0.0, "landing": 1.0, "learning_until": -1})
    return {"business_type": business_type, "seed": seed, "start": start.isoformat(), "day": 0, "drift": drift, "groups": groups,
            "geos": [{"id": f"G{i + 1:02d}", "share": float(s), "conv": float(c)} for i, (s, c) in
                     enumerate(zip(rng.dirichlet([40] * N_GEOS), rng.lognormal(0, .10, N_GEOS)))],
            "issues": issues or [], "experiment": None, "history": []}


def apply_action(groups: list[dict[str, Any]], action: dict[str, Any], day: int, seed: int) -> None:
    """True effect of an action on hidden parameters. Mutates `groups`."""
    k, tgt, v = action["action_type"], action["target"], action.get("params", {})
    for i, g in enumerate(groups):
        hit = tgt in ("campaign", g["name"], g["device"], g["audience"])
        if k == "budget_reallocate":
            moved = next(x for x in groups if x["name"] == v["from"])["budget"] * v["pct"] if i == 0 else None
            if moved is not None:
                action["_moved"] = moved
            if g["name"] == v["from"]:
                g["budget"] -= action["_moved"]
            if g["name"] == v["to"]:
                g["budget"] += action["_moved"]
            continue
        if not hit:
            continue
        if k == "landing_page_fix":
            g["landing"] = 1.0 if g["landing"] >= 1 else min(1.0, g["landing"] + (1 - g["landing"]) * 0.9)
            g["landing_fixed"] = True
        elif k == "creative_refresh":
            g["creative_age"] = 0
            g["creative_q"] *= float(np.random.default_rng([seed, day, i, 5]).normal(1.01, .05))
        elif k == "audience_expand":
            p = v["pct"]
            g["aud_size"] *= 1 + p
            g["dilution"] *= 1 - 0.55 * p
            g["ctr"] *= 1 - 0.20 * p
        elif k == "budget_change":
            g["budget"] *= 1 + v["pct"]
        elif k == "bid_adjust":
            g["bid"] *= 1 + v["pct"]
        elif k in ("pause_ad_group", "resume_ad_group"):
            g["paused"] = k == "pause_ad_group"
        g["learning_until"] = day + LEARNING_DAYS


def _cell(world: dict[str, Any], g: dict[str, Any], gi: int, geo: dict[str, Any], hi: int, arm: str, share: float, expected: bool) -> dict[str, Any] | None:
    if g["paused"] or g["budget"] <= 0:
        return None
    b, day, seed = BUSINESS[world["business_type"]], world["day"], world["seed"]
    shared = np.random.default_rng([seed, day, gi, hi, 1])
    own = np.random.default_rng([seed, day, gi, hi, 2 if arm == "treatment" else 3])
    noise = (lambda s, r: 1.0) if expected else (lambda s, r: float(r.lognormal(0, s)))
    market = math.exp(world["drift"] * day) * (1 if expected else float(np.random.default_rng([seed, day, 77]).lognormal(0, .03)))
    cpm = b["cpm"] * g["cpm"] * market * g["bid"] ** 0.6 * (g["budget"] / g["ref_budget"]) ** 0.30 * noise(.04, shared)
    for iss in world["issues"]:
        if iss["field"] == "cpm" and day >= iss["day"] and iss.get("device") in (None, g["device"]):
            cpm *= iss["mult"]
    spend = g["budget"] * geo["share"] * share * noise(.03, shared)
    imp_mean = spend / cpm * 1000
    draw = (lambda n, p, r: n * p) if expected else (lambda n, p, r: int(r.binomial(int(n), min(max(p, 0), 1))))
    imp = imp_mean if expected else int(own.poisson(imp_mean))
    dow = DOW[(date.fromisoformat(world["start"]) + timedelta(day)).weekday()]
    fatigue = max(0.55, math.exp(-g["fatigue"] * max(0, g["creative_age"] - 5)))
    sat = 1 / (1 + 0.25 * g["cum_users"] / g["aud_size"])
    learn = LEARNING_PENALTY if day < g["learning_until"] else 1.0
    row: dict[str, Any] = {"date": (date.fromisoformat(world["start"]) + timedelta(day)).isoformat(), "ad_group": g["name"], "device": g["device"], "audience": g["audience"],
                           "geo": geo["id"], "arm": arm, "impressions": imp, "spend": round(spend, 2) if not expected else spend}
    # half of eligible users go to each arm; count them separately so a broken split is detectable
    row["users"] = imp / 1.8 if expected else int(own.poisson(spend / (b["cpm"] * g["cpm"]) * 1000 / 1.8))
    first = next(iter(b["rates"]))
    s_eng, s_conv = noise(.05, shared), noise(.05, shared)
    for f, (parent, p) in b["rates"].items():
        if f == first or (world["business_type"] == "brand_awareness" and parent == "impressions"):
            p *= g["ctr"] * fatigue * g["creative_q"] * sat * dow * learn * s_eng
        if f == b["landing"]:
            p *= g["conv"] * g["dilution"] * geo["conv"] * learn * s_conv * (g["landing"] if g.get("landing_fixed") else 1.0)
        for iss in world["issues"]:
            if iss["field"] == f and day >= iss["day"] and iss.get("device") in (None, g["device"]) and (iss.get("unfixable") or not (f == b["landing"] and g.get("landing_fixed"))):
                p *= iss["mult"]
        row[f] = draw(row[parent], p, own)
    if b["value"]:
        cnt, unit = row[b["value"][0]], b["value"][1]
        row["revenue"] = cnt * unit if expected else round(float(own.normal(unit, unit * .45 / math.sqrt(max(cnt, 1)))) * cnt, 2) if cnt else 0.0
    if world["business_type"] == "brand_awareness":
        row["reach"] = row["users"]
    if not expected:
        for f in b["lagged"]:
            row[f"_lag_{f}"] = [int(x) for x in own.multinomial(row[f], LAG)]
    return row


def _day_rows(world: dict[str, Any], expected: bool) -> list[dict[str, Any]]:
    ex = world["experiment"]
    rows = []
    for gi, g in enumerate(world["groups"]):
        for hi, geo in enumerate(world["geos"]):
            if ex and ex["design"] == "ab" and ex["in_scope"][gi]:
                parts = [("control", g, 1 - ex["split"]), ("treatment", ex["groups"][gi], ex["split"])]
            elif ex and ex["design"] == "geo":
                t = geo["id"] in ex["treated_geos"]
                parts = [("treatment" if t else "control", ex["groups"][gi] if t else g, 1.0)]
            else:
                parts = [("all", g, 1.0)]
            for arm, gg, sh in parts:
                r = _cell(world, gg, gi, geo, hi, arm, sh, expected)
                if r:
                    rows.append(r)
    return rows


def _age(groups: list[dict[str, Any]], rows: list[dict[str, Any]], arms: set[str]) -> None:
    for g in groups:
        g["cum_users"] += sum(r["users"] for r in rows if r["ad_group"] == g["name"] and r["arm"] in arms) * 0.15
        g["creative_age"] += 1


def step(world: dict[str, Any], expected: bool = False) -> list[dict[str, Any]]:
    rows = _day_rows(world, expected)
    _age(world["groups"], rows, {"all", "control", "treatment"})
    if world["experiment"]:
        _age(world["experiment"]["groups"], rows, {"all", "control", "treatment"})
    world["day"] += 1
    return rows


def _scope(g: dict[str, Any], action: dict[str, Any]) -> bool:
    return action["action_type"] == "budget_reallocate" or action["target"] in ("campaign", g["name"], g["device"], g["audience"])


def start_experiment(world: dict[str, Any], action: dict[str, Any], design: str, split: float = 0.5) -> dict[str, Any]:
    if world["experiment"]:
        raise ValueError("Another experiment is running.")
    groups = copy.deepcopy(world["groups"])
    apply_action(groups, action, world["day"], world["seed"])
    # both arms are reset by a change on the platform, so the learning penalty does not bias the comparison forever
    ids = [g["id"] for g in world["geos"]]
    treated = sorted(np.random.default_rng([world["seed"], world["day"], 13]).choice(ids, N_GEOS // 2, replace=False).tolist()) if design == "geo" else []
    world["experiment"] = {"action": {k: v for k, v in action.items() if not k.startswith("_")}, "design": design, "split": split, "start_day": world["day"],
                           "groups": groups, "in_scope": [_scope(g, action) for g in world["groups"]], "treated_geos": treated}
    return {"start_date": (date.fromisoformat(world["start"]) + timedelta(world["day"])).isoformat(), "treated_geos": treated}


def end_experiment(world: dict[str, Any], keep: bool) -> None:
    ex = world["experiment"]
    if not ex:
        raise ValueError("No experiment is running.")
    if keep:
        world["groups"] = ex["groups"]
    world["history"].append({"action": ex["action"], "design": ex["design"], "start_day": ex["start_day"], "end_day": world["day"], "kept": keep})
    world["experiment"] = None


def reported(row: dict[str, Any], as_of: date) -> dict[str, Any]:
    """What the platform would show on `as_of`: delayed conversions that have not arrived are missing."""
    age = (as_of - date.fromisoformat(row["date"])).days
    out = {k: v for k, v in row.items() if not k.startswith("_lag_")}
    for k, lags in row.items():
        if k.startswith("_lag_"):
            f = k[5:]
            seen = sum(lags[: max(age + 1, 0)])
            if row[f] and "revenue" in row and f in ("conversions", "payers"):
                out["revenue"] = round(row["revenue"] * seen / row[f], 2)
            out[f] = seen
    return out


def maturity(day: date, as_of: date, lagged: bool) -> float:
    return 1.0 if not lagged else float(min(1.0, sum(LAG[: max((as_of - day).days + 1, 0)])))


def true_lift(world_before: dict[str, Any], action: dict[str, Any], design: str, days: int, metric_formula: str, skip: int = LEARNING_DAYS) -> float | None:
    """GROUND TRUTH for scoring only: noise-free effect of the action over the same window."""
    from app.business import formula as fx

    w = copy.deepcopy(world_before)
    w["experiment"] = None
    start_experiment(w, copy.deepcopy(action), design)
    acc: dict[str, dict[str, float]] = {"control": {}, "treatment": {}}
    if design == "geo":   # same geos in both worlds, so geographic differences do not enter the truth
        w["experiment"]["treated_geos"] = [g["id"] for g in w["geos"]]
        base = copy.deepcopy(world_before)
        base["experiment"] = None
    for d in range(days):
        rows = step(w, expected=True)
        if design == "geo":
            rows += [dict(r, arm="control") for r in step(base, expected=True)]
        if d >= skip:
            for r in rows:
                if r["arm"] in acc:
                    for k, v in r.items():
                        if isinstance(v, (int, float)):
                            acc[r["arm"]][k] = acc[r["arm"]].get(k, 0) + v
    c, t = fx.evaluate(metric_formula, acc["control"]), fx.evaluate(metric_formula, acc["treatment"])
    return None if not c or t is None else t / c - 1
