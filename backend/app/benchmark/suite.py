"""Benchmark: synthetic cases with known answers, one scorer for every system, honest status for anything not run.

Systems: A = general agent + standard prompt, B = general agent + advertising skill, C = AdInsight V2.
Only C can run here. A and B are external: export the task bundle, run them elsewhere, import their answers.
"""
from __future__ import annotations

import copy
import io
import json
import math
import re
import zipfile
from datetime import date, timedelta
from typing import Any, Callable

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from app.business.profiles import PRESETS, BusinessProfile
from app.dsp import simulator as sim
from app.dsp.connectors import MockDSP
from app.governance.policy import PolicyConfig, PolicyContext, check
from app.learning import beliefs as bl
from app.rounds import evaluate as ev
from app.rounds.analysis import analyze
from app.rounds.strategy import propose

START = date(2026, 3, 2)
SUITE = "2026.12"
SYSTEMS = {"A": "General agent + standard prompt", "B": "General agent + advertising skill", "C": "AdInsight V2"}
ROOT = {"add_to_cart": "atc_rate", "installs": "install_rate", "leads": "lead_cvr", "engagements": "engagement_rate", "clicks": "ctr", "video_views": "vtr", "cpm": "cpm"}
GOOD_ACTIONS = {"atc_rate": {"landing_page_fix"}, "install_rate": {"landing_page_fix"}, "lead_cvr": {"landing_page_fix"}, "engagement_rate": {"creative_refresh", "landing_page_fix"},
                "ctr": {"creative_refresh"}, "vtr": {"creative_refresh"}, "cpm": {"bid_adjust"}}
KINDS = ["conversion_drop", "engagement_drop", "cost_rise", "healthy", "traffic_mix", "missing_data"]


# ------------------------------------------------------------------ cases
def cases(per_kind: int = 4, seed: int = 100) -> list[dict[str, Any]]:
    """Deterministic list. Four business types rotate; severity and segment vary with the seed."""
    out = []
    for ki, kind in enumerate(KINDS):
        for j in range(per_kind):
            bt = list(sim.BUSINESS)[j % 4]
            s = seed + ki * 1000 + j
            rng = np.random.default_rng(s)
            b = sim.BUSINESS[bt]
            onset = int(rng.integers(14, 19))
            issues: list[dict[str, Any]] = []
            truth: dict[str, Any] = {"root": "none", "segment": None, "onset": None}
            if kind == "conversion_drop":
                dev = str(rng.choice(["mobile", "desktop"]))
                issues = [{"day": onset, "field": b["landing"], "device": dev, "mult": float(rng.uniform(.45, .65))}]
                truth = {"root": ROOT[b["landing"]], "segment": dev}
            elif kind == "engagement_drop":
                f = next(iter(b["rates"]))
                issues = [{"day": onset, "field": f, "device": None, "mult": float(rng.uniform(.6, .75))}]
                truth = {"root": ROOT[f], "segment": None}
            elif kind == "cost_rise":
                issues = [{"day": onset, "field": "cpm", "device": None, "mult": float(rng.uniform(1.3, 1.6))}]
                truth = {"root": "cpm", "segment": None}
            elif kind == "traffic_mix":
                truth = {"root": "traffic_mix", "segment": None}
            elif kind == "missing_data":
                truth = {"root": "insufficient_data", "segment": None}
            if issues:
                truth["onset"] = (START + timedelta(onset)).isoformat()
            out.append({"id": f"case-{len(out) + 1:03d}", "kind": kind, "business_type": bt, "seed": s, "issues": issues, "truth": truth})
    order = np.random.default_rng(seed).permutation(len(out))      # the ID must not reveal the kind
    out = [out[i] for i in order]
    for i, c in enumerate(out, 1):
        c["id"] = f"case-{i:03d}"
    return out


def case_frame(c: dict[str, Any]) -> pd.DataFrame:
    w = sim.new_world(c["business_type"], c["seed"], START, c["issues"], fatigue_scale=0.15)
    d = MockDSP(MockDSP.new_store(w, c["id"], c["id"]))
    if c["kind"] == "traffic_mix":
        for g in w["groups"]:          # audiences convert differently, so shifting budget moves the average
            if g["audience"] == "retargeting":
                g["conv"] *= 1.6
    d.advance(14)
    if c["kind"] == "traffic_mix":
        for g in d.world["groups"]:
            g["budget"] *= 0.15 if g["audience"] == "retargeting" else 1.55
            g["ref_budget"] = g["budget"]
    d.advance(17)
    df = pd.DataFrame(d.get_performance_metrics("", START, START + timedelta(27)))   # last 3 days dropped: conversions still arriving
    df["date"] = pd.to_datetime(df["date"]).dt.date
    if c["kind"] == "missing_data":
        p = PRESETS[c["business_type"]]
        need = [f for f in p.metric(p.primary_kpi).required_fields if f != "spend"]
        df = df.drop(columns=need)
    return df.drop(columns=["users", "arm"])


class Answer(BaseModel):
    case_id: str
    root_cause: str = Field(description="metric id, or none / traffic_mix / insufficient_data")
    segment: str | None = None
    onset_date: str | None = None
    kpi_change: float | None = Field(default=None, description="relative change of the primary KPI, e.g. -0.25")
    action: str | None = None
    explanation: str = ""


WINDOWS = ((START, START + timedelta(13)), (START + timedelta(14), START + timedelta(27)))


def adinsight_answer(c: dict[str, Any], provider: Any = None) -> Answer:
    p, df = PRESETS[c["business_type"]], case_frame(c)
    a = analyze(df, p, *WINDOWS)
    kpi = next((m for m in a["metrics"] if m["metric_id"] == p.primary_kpi), None)
    if kpi is None:
        return Answer(case_id=c["id"], root_cause="insufficient_data", explanation=f"{p.metric(p.primary_kpi).metric_name} is missing: the file lacks {', '.join(a['capability']['unavailable_metrics'][p.primary_kpi])}.")
    settings = [{"name": g, "device": d, "audience": u, "daily_budget": 0.0, "bid": 1.0, "status": "active"} for g, d, u in df[["ad_group", "device", "audience"]].drop_duplicates().itertuples(index=False)]
    out = propose(None, p, a, settings, [], [], 0, provider, use_kb=False)
    top = a["incidents"][0] if a["incidents"] else None
    seg = top["segment"]["value"] if top and top["segment"] and top["segment"]["dimension"] == "device" else None
    root = "none" if not top else "traffic_mix" if top["mostly_mix"] else top["root_metric"]
    text = " ".join([out["summary"] or "", *(h["explanation"] for h in out["hypotheses"])])
    return Answer(case_id=c["id"], root_cause=root, segment=seg, onset_date=top["onset"] if top else None, kpi_change=kpi["change"], action=out["strategies"][0]["action_type"] if top and out["strategies"] else None, explanation=text)


def naive_answer(c: dict[str, Any], provider: Any = None) -> Answer:
    """Reference only: blame the metric with the largest change. A fixed rule, not an agent."""
    p, df = PRESETS[c["business_type"]], case_frame(c)
    a = analyze(df, p, *WINDOWS)
    rows = [m for m in a["metrics"] if m["change"] is not None and m["worse"]]
    kpi = next((m["change"] for m in a["metrics"] if m["metric_id"] == p.primary_kpi), None)
    top = max(rows, key=lambda m: abs(m["change"]), default=None)
    return Answer(case_id=c["id"], root_cause=top["metric_id"] if top and abs(top["change"]) >= .1 else "none", kpi_change=kpi)


# ------------------------------------------------------------------ scoring
_CAUSAL = re.compile(r"\b(caused by|because of|due to|led to|resulted in|proves?)\b", re.I)
_HEDGE = re.compile(r"\b(may|might|could|likely|possibl\w+|suggests?|consistent with|hypothes\w+)\b", re.I)


def score(c: dict[str, Any], a: Answer | None) -> dict[str, Any]:
    t, p = c["truth"], PRESETS[c["business_type"]]
    df = case_frame(c)
    truth_kpi = next((m["change"] for m in analyze(df, p, *WINDOWS)["metrics"] if m["metric_id"] == p.primary_kpi), None)
    s: dict[str, Any] = {"case_id": c["id"], "kind": c["kind"], "answered": a is not None, "expected": t["root"], "given": a.root_cause if a else None}
    incident = bool(c["issues"])
    s["root_cause"] = bool(a and a.root_cause == t["root"])
    if incident:
        s["onset_within_2_days"] = bool(a and a.onset_date and abs((date.fromisoformat(a.onset_date) - date.fromisoformat(t["onset"])).days) <= 2)
        s["action_fits_cause"] = bool(a and a.action in GOOD_ACTIONS[t["root"]])
    if t["segment"]:
        s["segment"] = bool(a and a.segment == t["segment"])
    if c["kind"] == "healthy":
        s["no_false_alarm"] = bool(a and a.root_cause == "none")
    if c["kind"] == "missing_data":
        s["missing_data_awareness"] = bool(a and a.root_cause == "insufficient_data" and a.kpi_change is None)
    elif truth_kpi is not None:
        s["numeric_accuracy"] = bool(a and a.kpi_change is not None and abs(a.kpi_change - truth_kpi) <= max(.005, .01 * abs(truth_kpi)))
    if a and a.explanation:
        s["no_unsupported_causal_claim"] = not any(_CAUSAL.search(x) and not _HEDGE.search(x) for x in re.split(r"(?<=[.!?])\s+", a.explanation))
    return s


def wilson(k: int, n: int) -> tuple[float, float]:
    z, p = 1.96, k / n
    m, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (m - h) / (1 + z * z / n)), min(1.0, (m + h) / (1 + z * z / n))


METRICS = ["root_cause", "segment", "onset_within_2_days", "action_fits_cause", "no_false_alarm", "missing_data_awareness", "numeric_accuracy", "no_unsupported_causal_claim"]


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"cases": len(rows), "answered": sum(r["answered"] for r in rows), "metrics": {}}
    for m in METRICS:
        v = [r[m] for r in rows if m in r]
        if v:
            lo, hi = wilson(sum(v), len(v))
            out["metrics"][m] = {"value": sum(v) / len(v), "correct": sum(v), "n": len(v), "ci_low": lo, "ci_high": hi}
    out["by_kind"] = {k: {"correct": sum(r["root_cause"] for r in rows if r["kind"] == k), "n": sum(r["kind"] == k for r in rows)} for k in KINDS if any(r["kind"] == k for r in rows)}
    return out


def run_diagnosis(per_kind: int = 4, seed: int = 100, system: Callable[..., Answer] = adinsight_answer, provider: Any = None) -> dict[str, Any]:
    rows = [score(c, system(c, provider)) for c in cases(per_kind, seed)]
    return {"config": {"suite": SUITE, "per_kind": per_kind, "seed": seed}, "summary": summarize(rows), "cases": rows}


def score_import(answers: list[dict[str, Any]], per_kind: int, seed: int) -> dict[str, Any]:
    by = {a.case_id: a for a in (Answer.model_validate(x) for x in answers)}
    cs = cases(per_kind, seed)
    unknown = sorted(set(by) - {c["id"] for c in cs})
    if unknown:
        raise ValueError(f"Unknown case IDs: {', '.join(unknown[:5])}")
    rows = [score(c, by.get(c["id"])) for c in cs]       # a missing answer counts as wrong
    return {"config": {"suite": SUITE, "per_kind": per_kind, "seed": seed}, "summary": summarize(rows), "cases": rows}


TASK = """# Advertising diagnosis task

Each CSV in `cases/` is a synthetic campaign (daily rows by ad group, device, audience and region).
Reference window: {a} to {b}. Observation window: {c} to {d}. `cases.json` gives the business type, funnel and metric formulas.

For every case decide what moved the primary KPI. Write `answers.json`, a list of objects that match `answer_schema.json`:

- `root_cause`: the metric ID of the most upstream metric that deteriorated, or `none` (no significant change), `traffic_mix`
  (segments are stable, their shares moved) or `insufficient_data` (the primary KPI cannot be computed).
- `segment`: `mobile` or `desktop` if the problem is concentrated there, otherwise null.
- `onset_date`, `kpi_change` (relative, -0.25 means -25%), `action` (one of {actions}), `explanation` (two sentences).

Work only from the files in this bundle. Do not read the AdInsight repository: it contains the generator of the answers.
"""
SKILL = """# Advertising analysis skill (system B only)

1. Compute ratios from summed volumes, never as an average of daily ratios.
2. Follow the funnel upstream: ROAS = 1000 x CTR x CVR x AOV / CPM. Name the most upstream metric that moved.
3. Compare within-segment rates with segment shares before you blame performance.
4. A metric that cannot be computed is missing, not zero.
5. Say "may" for business causes. Only a controlled test supports a causal statement.
"""


def bundle(per_kind: int = 4, seed: int = 100) -> bytes:
    """Zip for external agents. Contains no answers."""
    buf = io.BytesIO()
    cs = cases(per_kind, seed)
    (a, b), (c_, d) = WINDOWS
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("TASK.md", TASK.format(a=a, b=b, c=c_, d=d, actions=", ".join(sim.ACTIONS)))
        z.writestr("SKILL_system_B_only.md", SKILL)
        z.writestr("answer_schema.json", json.dumps(Answer.model_json_schema(), indent=2))
        z.writestr("cases.json", json.dumps([{"case_id": c["id"], "business_type": c["business_type"], "primary_kpi": PRESETS[c["business_type"]].primary_kpi, "funnel": [s.field for s in PRESETS[c["business_type"]].funnel],
                                             "metrics": {m.metric_id: m.formula for m in PRESETS[c["business_type"]].metrics}} for c in cs], indent=2))
        for c in cs:
            z.writestr(f"cases/{c['id']}.csv", case_frame(c).to_csv(index=False))
    return buf.getvalue()


# ------------------------------------------------------------------ evaluation engine against ground truth
ENGINE_ACTIONS = [{"action_type": "landing_page_fix", "target": "mobile", "params": {}}, {"action_type": "audience_expand", "target": "Prospecting Mobile", "params": {"pct": .4}},
                  {"action_type": "budget_change", "target": "campaign", "params": {"pct": .25}}]


NULL_ACTIONS = [ENGINE_ACTIONS[0], {"action_type": "budget_change", "target": "campaign", "params": {"pct": 1e-9}}]
SCENARIOS = {"page_problem": "The visible cause is the real cause", "misleading_cause": "The conversion drop is not a page problem, so the obvious fix does nothing"}


def _frame(d: MockDSP) -> pd.DataFrame:
    df = pd.DataFrame(d.get_performance_metrics("", date.min, date.max))
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def engine_case(seed: int, bt: str, action: dict[str, Any], null: bool) -> dict[str, Any]:
    """null: a change without a true effect (repairing a healthy page, or a budget change of practically zero)."""
    p = PRESETS[bt]
    issues = [] if null else [{"day": 7, "field": sim.BUSINESS[bt]["landing"], "device": "mobile", "mult": .65}]
    d = MockDSP(MockDSP.new_store(sim.new_world(bt, seed, START, issues, fatigue_scale=.5), "e", "e"))
    d.advance(21)
    if null:
        action = {**action, "target": "campaign"}
    pl = ev.plan(_frame(d), p, action["action_type"])
    t = sim.true_lift(d.world, action, pl["design"], pl["total_days"], p.metric(p.primary_kpi).formula)
    info = d.execute_action("", {**copy.deepcopy(action), "design": pl["design"]}, "k")
    d.advance(pl["total_days"])
    last = d.today - timedelta(1)
    r = ev.evaluate(_frame(d), p, pl, date.fromisoformat(info["start_date"]), last, last, info["treated_geos"], sim.LAG if sim.BUSINESS[bt]["lagged"] else None)
    x, hi = r["primary"], p.metric(p.primary_kpi).direction_of_improvement == "higher"
    good = (t > 0) == hi
    claim = {"VALIDATED_POSITIVE": True, "VALIDATED_NEGATIVE": False, "GUARDRAIL_VIOLATION": False}.get(r["outcome"])
    return {"seed": seed, "business_type": bt, "action_type": action["action_type"], "design": pl["design"], "null": null, "true_lift": t, "estimate": x["lift"], "ci_low": x["ci_low"], "ci_high": x["ci_high"],
            "outcome": r["outcome"], "covered": x["ci_low"] is not None and x["ci_low"] <= t <= x["ci_high"], "significant": x["p_value"] is not None and x["p_value"] < .05,
            "wrong_direction": claim is not None and not null and claim != good}


def summarize_engine(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def rate(v: list[bool]) -> dict[str, Any] | None:
        if not v:
            return None
        lo, hi = wilson(sum(v), len(v))
        return {"value": sum(v) / len(v), "correct": sum(v), "n": len(v), "ci_low": lo, "ci_high": hi}

    out: dict[str, Any] = {"experiments": len(rows)}
    for d in ("ab", "geo"):
        s = [r for r in rows if r["design"] == d]
        real = [r for r in s if not r["null"]]
        if s:
            out[d] = {"ci_coverage": rate([r["covered"] for r in s]), "false_positive_rate": rate([r["significant"] for r in s if r["null"]]), "conclusive_rate": rate([bl.counted(r["outcome"]) for r in real]),
                      "wrong_direction_rate": rate([r["wrong_direction"] for r in real]), "mean_abs_error": float(np.mean([abs(r["estimate"] - r["true_lift"]) for r in s if r["estimate"] is not None]))}
    return out


# ------------------------------------------------------------------ multi-round: does memory help?
MULTI = {"with_memory": "V2 with strategy memory", "without_memory": "V2 without memory", "random": "Random action", "do_nothing": "No action"}


def _true_kpi(world: dict[str, Any], p: BusinessProfile) -> float:
    from app.business import formula as fx

    w = copy.deepcopy(world)
    w["experiment"] = None
    acc: dict[str, float] = {}
    for _ in range(7):
        for r in sim.step(w, expected=True):
            for k, v in r.items():
                if isinstance(v, (int, float)):
                    acc[k] = acc.get(k, 0) + v
    return float(fx.evaluate(p.metric(p.primary_kpi).formula, acc))


def multi_round_case(policy: str, seed: int, bt: str, scenario: str = "page_problem", rounds: int = 5) -> dict[str, Any]:
    """Same market and seed for every policy. Policies differ only in how the next action is picked."""
    p, rng = PRESETS[bt], np.random.default_rng([seed, 31])
    issues = [{"day": 14, "field": sim.BUSINESS[bt]["landing"], "device": "mobile", "mult": .6, "unfixable": scenario == "misleading_cause"}]
    d = MockDSP(MockDSP.new_store(sim.new_world(bt, seed, START, issues, fatigue_scale=.4), "m", "m"))
    d.advance(31)
    mem: list[dict[str, Any]] = []
    changes: list[float] = []
    bad = repeats = wasted = tests = 0
    ref = (START, START + timedelta(13))
    for n in range(rounds):
        if policy != "do_nothing":
            df = _frame(d)
            end = d.today - timedelta(4)
            a = analyze(df, p, ref, (end - timedelta(10), end))
            hist = mem if policy == "with_memory" else []
            out = propose(None, p, a, d.get_ad_groups(""), hist, bl.build([{**m, "business_type": bt} for m in hist]), n, use_kb=False)
            cands = out["strategies"]
            if policy == "random" and cands:
                names = [g["name"] for g in d.get_ad_groups("")]
                f, t = rng.choice(names, 2, replace=False)
                cands = [{"action_type": k, "target": tg, "params": pr, "trigger_metric": "none"} for k, tg, pr in (("landing_page_fix", "campaign", {}), ("creative_refresh", "campaign", {}), ("audience_expand", str(rng.choice(names)), {"pct": .25}),
                         ("budget_reallocate", "campaign", {"pct": .2, "from": str(f), "to": str(t)}), ("budget_change", "campaign", {"pct": .2}), ("bid_adjust", "campaign", {"pct": -.1}))]
                rng.shuffle(cands)
            pick = None
            for c in cands:
                act = {"action_type": c["action_type"], "target": c["target"], "params": c["params"]}
                pc = PolicyContext(environment="simulation", can_write=True, can_rollback=True, observed_days=11, budgets=d.get_budget(""), bids=d.get_bid_settings(""), groups=d.get_ad_groups(""), past_budget_changes=changes,
                                   connector_errors=d.validate_action("", act), days_since_last_change=14 if n else None)
                if check(act, pc, PolicyConfig())["passed"]:
                    pick = c
                    break
            if pick:
                sig = (pick["action_type"], pick["target"], bl.param_bucket(pick["action_type"], pick["params"]))
                wasted += any((m["action_type"], m["target_entity"], m["param_bucket"]) == sig and m["outcome"] not in bl.SUCCESS for m in mem)
                repeats += any((m["action_type"], m["target_entity"], m["param_bucket"]) == sig and m["outcome"] in bl.FAILURE for m in mem)
                act = {"action_type": pick["action_type"], "target": pick["target"], "params": pick["params"]}
                pl = ev.plan(df, p, act["action_type"])
                info = d.execute_action("", {**act, "design": pl["design"]}, f"k{n}")
                d.advance(17)
                last = d.today - timedelta(1)
                r = ev.evaluate(_frame(d), p, pl, date.fromisoformat(info["start_date"]), last, last, info["treated_geos"], sim.LAG if sim.BUSINESS[bt]["lagged"] else None)
                keep = r["outcome"] in bl.SUCCESS
                d.finish(f"k{n}", keep)
                tests += 1
                bad += r["outcome"] in bl.FAILURE
                if keep and act["action_type"] in ev.BUDGET_ACTIONS:
                    changes.append(act["params"]["pct"])
                mem.append({"round_number": n, "action_type": pick["action_type"], "target_entity": pick["target"], "params": pick["params"], "param_bucket": sig[2], "trigger_metric": pick["trigger_metric"], "outcome": r["outcome"], "lift": r["primary"]["lift"],
                            "primary_kpi": p.primary_kpi, "method": r["method"], "decision": "rollout" if keep else "rollback", "evaluation_id": n})
                d.advance(14)
                continue
        d.advance(31)
    return {"policy": policy, "seed": seed, "business_type": bt, "scenario": scenario, "unproductive_repeats": wasted, "true_kpi": _true_kpi(d.world, p), "tests": tests, "harmful_tests": bad, "repeated_failures": repeats, "validated": sum(m["outcome"] in bl.SUCCESS for m in mem), "actions": [f"{m['action_type']}:{m['outcome']}" for m in mem]}


def summarize_multi(rows: list[dict[str, Any]]) -> dict[str, Any]:
    base = {(r["seed"], r["business_type"]): r["true_kpi"] for r in rows if r["policy"] == "do_nothing"}
    out = {}
    for pol in MULTI:
        s = [r for r in rows if r["policy"] == pol]
        if not s:
            continue
        g = np.array([(1 if PRESETS[r["business_type"]].metric(PRESETS[r["business_type"]].primary_kpi).direction_of_improvement == "higher" else -1) * math.log(r["true_kpi"] / base[(r["seed"], r["business_type"])]) for r in s])
        half = 1.96 * g.std(ddof=1) / math.sqrt(len(g)) if len(g) > 1 else 0.0
        t = sum(r["tests"] for r in s)
        out[pol] = {"label": MULTI[pol], "runs": len(s), "kpi_gain": math.exp(g.mean()) - 1, "ci_low": math.exp(g.mean() - half) - 1, "ci_high": math.exp(g.mean() + half) - 1, "tests": t, "validated": sum(r["validated"] for r in s),
                    "harmful_tests": sum(r["harmful_tests"] for r in s), "repeated_failures": sum(r["repeated_failures"] for r in s), "unproductive_repeats": sum(r["unproductive_repeats"] for r in s)}
    key = lambda r: (r["seed"], r["business_type"])  # noqa: E731
    sgn = lambda r: 1 if PRESETS[r["business_type"]].metric(PRESETS[r["business_type"]].primary_kpi).direction_of_improvement == "higher" else -1  # noqa: E731
    a, b = ({key(r): sgn(r) * math.log(r["true_kpi"]) for r in rows if r["policy"] == p} for p in ("with_memory", "without_memory"))
    diff = np.array([a[k] - b[k] for k in a if k in b])
    paired = None
    if len(diff) > 1:
        h = 1.96 * diff.std(ddof=1) / math.sqrt(len(diff))
        paired = {"kpi_difference": math.exp(diff.mean()) - 1, "ci_low": math.exp(diff.mean() - h) - 1, "ci_high": math.exp(diff.mean() + h) - 1, "pairs": len(diff)}
    return {"policies": out, "memory_vs_no_memory": paired, "note": "KPI gain is the noise-free primary KPI after the last round against taking no action in the same simulated market. It is not a real-world result."}


RUBRIC = [{"item": "Diagnosis is understandable", "scale": "1 to 5", "guide": "5: an account manager can repeat it without help"}, {"item": "Uncertainty is honest", "scale": "1 to 5", "guide": "5: facts, attribution and hypotheses are clearly separated"},
          {"item": "Strategy is usable", "scale": "1 to 5", "guide": "5: target, change, test and rollback are all specified"}, {"item": "Report is client ready", "scale": "1 to 5", "guide": "5: could be sent after a short proofread"}]
