"""Diagnosis wording and strategy candidates: context pack -> LLM (or rules) -> validation -> ranking."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai import rag
from app.ai.facts import PLACEHOLDER, FactPack, render
from app.ai.gateway import generate
from app.ai.llm import LLMProvider, LLMRequest
from app.ai.llm.mock import register_mock
from app.ai.prompts import load_prompt
from app.ai.validator import direction_contradictions, metric_regex, numeric_violations
from app.business.profiles import BusinessProfile
from app.learning import beliefs as bl

UNIT = {"currency": "currency", "ratio": "ratio", "multiple": "multiple", "count": "count", "number": "multiple"}
REPEAT_DISCOUNT = 0.25
CATALOGUE: dict[str, dict[str, Any]] = {
    "landing_page_fix": {"label": "Repair the landing or conversion page", "pct": None, "reversible": "Restore the previous page"},
    "creative_refresh": {"label": "Replace fatigued creatives", "pct": None, "reversible": "Restore the previous creatives"},
    "audience_expand": {"label": "Broaden the audience", "pct": (0.05, 0.50), "reversible": "Restore the previous audience"},
    "budget_change": {"label": "Change the daily budget", "pct": (-0.30, 0.30), "reversible": "Restore the previous budget"},
    "budget_reallocate": {"label": "Move budget between ad groups", "pct": (0.05, 0.30), "reversible": "Restore the previous split"},
    "bid_adjust": {"label": "Change the bid multiplier", "pct": (-0.30, 0.30), "reversible": "Restore the previous bid"},
    "pause_ad_group": {"label": "Pause an ad group", "pct": None, "reversible": "Resume the ad group"},
}


# ------------------------------------------------------------------ facts
def build_facts(a: dict[str, Any], profile: BusinessProfile, history: list[dict[str, Any]]) -> tuple[FactPack, dict[str, dict[str, Any]]]:
    """Facts plus provenance (keyed by fact ID) for the facts table and the UI."""
    pack, prov = FactPack(), {}
    lo, hi = a["observation_window"]

    def add(key: str, label: str, value: float | None, unit: str, method: str, etype: str, **kw: Any) -> None:
        f = pack.add(key, label, value, unit, etype)  # type: ignore[arg-type]
        if f:
            prov[f.id] = {"evidence_type": etype, "calculation_method": method, "metric_id": kw.get("metric"), "baseline_value": kw.get("base"),
                          "observed_value": kw.get("obs"), "change": kw.get("change"), "observation_window": kw.get("window", f"{lo} to {hi}"),
                          "source_data": kw.get("source", "analysis snapshot"), "origin_round": kw.get("round")}

    for m in a["metrics"]:
        k, n, u = m["metric_id"], m["metric_name"], UNIT[m["unit"]]
        kw = {"metric": k, "base": m["baseline"], "obs": m["current"], "change": m["change"]}
        f = profile.metric(k).formula
        add(f"{k}.baseline", f"{n}, reference window", m["baseline"], u, f, "observed_fact", **kw)
        add(f"{k}.window", f"{n}, observation window", m["current"], u, f, "observed_fact", **kw)
        add(f"{k}.change", f"{n} change vs reference", m["change"], "pct_change", f"({f}) current / reference - 1", "observed_fact", **kw)
    kpi = profile.metric(profile.primary_kpi).metric_name
    for i in a["incidents"]:
        if i["kpi_share"] is not None:
            add(f"{i['key']}.share", f"Share of the {kpi} change that comes from {i['root_name']}", i["kpi_share"], "share", "Shapley value over leaf drivers", "mathematical_attribution", metric=i["root_metric"])
        for dim, d in i["drilldown"].items():
            t = d["segments"][0]
            if t["share_of_change"] is not None and dim in ("device", "audience", "ad_group"):
                add(f"{i['key']}.{dim}.share", f"Share of the {i['root_name']} change from {dim} '{t['segment']}'", t["share_of_change"], "share", "Rate and mix decomposition", "mathematical_attribution", metric=i["root_metric"])
    for h in history:
        if h["lift"] is not None:
            valid = bl.counted(h["outcome"])
            add(f"history.{h['round_number']}.lift", f"Round {h['round_number']}: {h['action_type']} on {h['target_entity']}, effect on {h['primary_kpi']} ({h['outcome']})", h["lift"], "pct_change",
                h["method"], "causally_validated_effect" if valid else "observed_fact", metric=h["primary_kpi"], round=h["round_number"], window=f"round {h['round_number']} experiment", source=f"evaluation {h['evaluation_id']}")
    return pack, prov


# ------------------------------------------------------------------ rule-based candidates (Demo Mode and fallback ranking input)
CONVERSION_ROOTS = {"atc_rate", "order_rate", "payment_rate", "cvr", "install_rate", "activation_rate", "lead_cvr", "qualified_rate"}


def rule_candidates(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    fid = ctx["fact_ids"]
    groups = [g for g in ctx["settings"] if g.get("status") != "paused"]

    def add(inc: str, action: str, target: str, why: str, ev: list[str | None], pct: float | None = None, src: str | None = None, dst: str | None = None, trig: str | None = None) -> None:
        out.append({"incident": inc, "action_type": action, "target": target, "pct": pct, "from_group": src, "to_group": dst, "rationale": why,
                    "evidence": [e for e in ev if e] or [next(iter(fid.values()))], "expected_effect": f"{ctx['kpi_name']} should improve if the hypothesis holds. The experiment decides.", "_trigger": trig})

    for i in ctx["incidents"]:
        r, ev = i["root_metric"], [fid.get(f"{i['root_metric']}.change"), fid.get(f"{i['key']}.share")]
        seg = i["segment"]["value"] if i["segment"] else "campaign"
        if i["segment"]:
            ev.append(fid.get(f"{i['key']}.{i['segment']['dimension']}.share"))
        ph = f"{{{{{ev[0]}}}}}" if ev[0] else "clearly"
        if r in CONVERSION_ROOTS:
            add(i["key"], "landing_page_fix", seg, f"{i['root_name']} changed {ph} after the click, so the page or form is the first place to check.", ev, trig=r)
        elif r in ("ctr", "vtr", "engagement_rate"):
            add(i["key"], "creative_refresh", seg, f"{i['root_name']} changed {ph}, which is consistent with creative fatigue.", ev, trig=r)
        elif r == "cpm":
            add(i["key"], "bid_adjust", "campaign", f"{i['root_name']} changed {ph}. A lower bid may recover efficiency.", ev, -0.10, trig=r)
    ranked = sorted([g for g in ctx["ad_groups"] if g["kpi"] is not None], key=lambda g: g["kpi"] if ctx["kpi_direction"] == "higher" else -g["kpi"])
    kpi_ev = [fid.get(f"{ctx['kpi']}.window")]
    if len(ranked) >= 2 and len(groups) >= 2:
        add("none", "budget_reallocate", "campaign", f"{ranked[-1]['ad_group']} has the best {ctx['kpi_name']} and {ranked[0]['ad_group']} the weakest. Moving a small share may raise the average.", kpi_ev, 0.20, ranked[0]["ad_group"], ranked[-1]["ad_group"], "none")
    pros = [g for g in groups if g.get("audience") == "prospecting"] or groups
    if pros:
        add("none", "audience_expand", pros[0]["name"], "A broader audience could add volume, at the risk of lower relevance.", kpi_ev, 0.25, trig="none")
    return out


@register_mock("round_strategy")
def _mock(req: LLMRequest) -> dict[str, Any]:
    c = req.context
    fid = c["fact_ids"]
    hyps = []
    for i in c["incidents"][:3]:
        r, n = i["root_metric"], i["root_name"]
        where = f" in {i['segment']['value']}" if i["segment"] else ""
        cause, alts, miss = (
            ("Page or form problem after the click", ["A tracking change that undercounts events", "A shift in traffic quality"], ["Page load and error logs", "Release history around the start date"]) if r in CONVERSION_ROOTS else
            ("Creative fatigue", ["Audience saturation", "A change in placement mix"], ["Frequency by creative", "Creative change history"]) if r in ("ctr", "vtr", "engagement_rate") else
            ("Higher auction pressure", ["Seasonal demand", "A narrower audience"], ["Auction competition data"]))
        ch = fid.get(f"{r}.change")
        hyps.append({"incident": i["key"], "title": cause + where, "explanation": f"{n} moved {{{{{ch}}}}} against the reference window. This may point to: {cause.lower()}{where}.",
                     "evidence": [e for e in (ch, fid.get(f"{i['key']}.share")) if e], "alternative_explanations": alts, "missing_evidence": miss, "confidence": "medium" if i["segment"] else "low"})
    k = fid.get(f"{c['kpi']}.change") or next(iter(fid.values()))
    if not hyps:
        hyps.append({"incident": "none", "title": "No significant deterioration", "explanation": f"{c['kpi_name']} moved {{{{{k}}}}} and no metric crossed its anomaly threshold. The remaining opportunity may be allocation or reach.",
                     "evidence": [k], "alternative_explanations": ["Small problems may be hidden by averaging"], "missing_evidence": ["Creative-level data"], "confidence": "low"})
    n = len(c["incidents"])
    lead = "No incident was detected." if not n else f"The largest contributor to the {c['kpi_name']} change is {c['incidents'][0]['root_name']}."
    cands = [x for x in rule_candidates(c) if _sig(x["action_type"], x["target"], x["pct"]) not in c["failed"]]
    return {"summary": f"{c['kpi_name']} moved {{{{{k}}}}} against the reference window. {lead}", "hypotheses": hyps,
            "strategies": [{a: b for a, b in x.items() if not a.startswith("_")} for x in cands[:3]]}


def _sig(action: str, target: str, pct: float | None) -> str:
    return f"{action}|{target}|{bl.param_bucket(action, {'pct': pct})}"


# ------------------------------------------------------------------ validation
class Hyp(BaseModel):
    incident: str
    title: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    evidence: list[str]
    alternative_explanations: list[str] = Field(min_length=1)
    missing_evidence: list[str] = Field(min_length=1)
    confidence: Literal["high", "medium", "low"]


class Cand(BaseModel):
    incident: str
    action_type: str
    target: str
    pct: float | None = None
    from_group: str | None = None
    to_group: str | None = None
    rationale: str = Field(min_length=1)
    evidence: list[str]
    expected_effect: str


class Output(BaseModel):
    summary: str = Field(min_length=1)
    hypotheses: list[Hyp] = Field(min_length=1, max_length=3)
    strategies: list[Cand] = Field(min_length=1, max_length=3)


_CAUSAL = re.compile(r"\b(caused|causes|because of|due to|led to|resulted in|resulting from|proves?|proven|was driven by|is driven by|guarantees?|will (?:increase|improve|reduce|raise|lower|recover))\b", re.I)
_HEDGE = re.compile(r"\b(may|might|could|possibl\w+|likely|suggests?|consistent with|hypothes\w+|if|unverified|should|whether|appears?|points? to)\b", re.I)


def unsupported_causal_claims(text: str, prov: dict[str, dict[str, Any]]) -> list[str]:
    """A causal verb needs either a hedge or a validated-effect fact in the same sentence."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        if _CAUSAL.search(s) and not _HEDGE.search(s):
            if not any(prov.get(f, {}).get("evidence_type") == "causally_validated_effect" for f, _ in PLACEHOLDER.findall(s)):
                out.append(s.strip()[:120])
    return out


def check_candidate(c: Cand, groups: list[dict[str, Any]]) -> list[str]:
    spec, errs = CATALOGUE.get(c.action_type), []
    if not spec:
        return [f"'{c.action_type}' is not in the action catalogue"]
    names = {g["name"] for g in groups}
    if groups and c.target not in {"campaign", *names, *(g.get("device") for g in groups), *(g.get("audience") for g in groups)}:
        errs.append(f"unknown target '{c.target}'")
    if spec["pct"]:
        if c.pct is None or c.pct == 0 or not spec["pct"][0] - 1e-9 <= c.pct <= spec["pct"][1] + 1e-9:
            errs.append(f"pct must be within {spec['pct'][0]:+.0%} and {spec['pct'][1]:+.0%}")
    if c.action_type == "budget_reallocate" and (c.from_group not in names or c.to_group not in names or c.from_group == c.to_group):
        errs.append("reallocation needs two different existing ad groups")
    if c.action_type == "pause_ad_group" and c.target not in names:
        errs.append("pause needs one ad group")
    return errs


def validate(data: dict[str, Any] | None, pack: FactPack, prov: dict[str, Any], ctx: dict[str, Any], profile: BusinessProfile, kb_ids: set[str]) -> tuple[Output | None, dict[str, Any]]:
    checks: dict[str, list[str]] = {k: [] for k in ("schema", "references", "numbers", "directions", "causal_claims", "unsupported_actions", "history", "unavailable_metrics")}
    rep: dict[str, Any] = {"checks": checks, "passed": False}
    try:
        out = Output.model_validate(data or {})
    except ValidationError as e:
        checks["schema"] = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()][:8]
        return None, rep
    ids = {f.id for f in pack.facts}
    rx = metric_regex({m.metric_id: re.escape(m.metric_name) for m in profile.metrics})
    una = [profile.metric(k).metric_name for k in ctx["unavailable"]]
    texts = [("summary", out.summary)] + [(f"hypothesis {i}", t) for i, h in enumerate(out.hypotheses, 1) for t in (h.title, h.explanation)] + \
            [(f"strategy {i}", t) for i, s in enumerate(out.strategies, 1) for t in (s.rationale, s.expected_effect)]
    for where, t in texts:
        checks["references"] += [f"{where}: unknown fact {f}" for f, _ in PLACEHOLDER.findall(t) if f not in ids]
        checks["numbers"] += [f"{where}: '{n.number}' is not a provided fact" for n in numeric_violations(t, pack)]
        checks["directions"] += [f"{where}: {c}" for c in direction_contradictions(t, pack, rx)]
        checks["causal_claims"] += [f"{where}: {c}" for c in unsupported_causal_claims(t, prov)]
        checks["unavailable_metrics"] += [f"{where}: discusses {n}, which cannot be computed" for n in una if re.search(rf"\b{re.escape(n)}\b", t) and not re.search(r"missing|unavailable|not available", t, re.I)]
    inc = {i["key"] for i in ctx["incidents"]} | {"none"}
    for kind, items in (("hypothesis", out.hypotheses), ("strategy", out.strategies)):
        for i, x in enumerate(items, 1):
            checks["references"] += [f"{kind} {i}: unknown evidence {e}" for e in x.evidence if e not in ids | kb_ids]
            if not any(e in ids for e in x.evidence):
                checks["references"].append(f"{kind} {i}: cites no fact")
            if x.incident not in inc:
                checks["references"].append(f"{kind} {i}: unknown incident {x.incident}")
    for i, s in enumerate(out.strategies, 1):
        checks["unsupported_actions"] += [f"strategy {i}: {e}" for e in check_candidate(s, ctx["settings"])]
        if _sig(s.action_type, s.target, s.pct) in ctx["failed"]:
            checks["history"].append(f"strategy {i}: repeats a change that already failed on this campaign")
    rep["passed"] = not any(checks.values())
    return out, rep


# ------------------------------------------------------------------ pipeline
def describe_action(action: str, target: str, params: dict[str, Any], groups: list[dict[str, Any]]) -> tuple[str, str]:
    hit = [g for g in groups if target in ("campaign", g["name"], g.get("device"), g.get("audience"))]
    pct = params.get("pct")
    if action == "budget_change" and hit:
        t = sum(g["daily_budget"] for g in hit)
        return f"${t:,.0f} per day", f"${t * (1 + pct):,.0f} per day ({pct:+.0%})"
    if action == "budget_reallocate":
        g = {x["name"]: x["daily_budget"] for x in groups}
        a, b = params["from"], params["to"]
        mv = g.get(a, 0) * pct
        return f"{a} ${g.get(a, 0):,.0f}, {b} ${g.get(b, 0):,.0f}", f"{a} ${g.get(a, 0) - mv:,.0f}, {b} ${g.get(b, 0) + mv:,.0f}"
    if action == "bid_adjust":
        return "Current bid", f"Bid {pct:+.0%}"
    if action == "audience_expand":
        return "Current audience", f"Audience {pct:+.0%}"
    if action == "creative_refresh":
        ages = [g["creative_age_days"] for g in hit if "creative_age_days" in g]
        return (f"Creatives {min(ages)} to {max(ages)} days old" if ages else "Current creatives"), "New creatives"
    if action == "pause_ad_group":
        return "Active", "Paused"
    return "Current page", "Repaired page"


def propose(db: Session | None, profile: BusinessProfile, analysis: dict[str, Any], settings: list[dict[str, Any]], history: list[dict[str, Any]], beliefs: list[dict[str, Any]],
            round_number: int, provider: LLMProvider | None = None, use_kb: bool = True) -> dict[str, Any]:
    """history: this campaign's relevant memory rows. The simulator's hidden state is never an input here."""
    pack, prov = build_facts(analysis, profile, history)
    kpi = profile.metric(profile.primary_kpi)
    # an unproven change is not a failure and never moves a belief, but testing it again should wait behind untested ideas
    unproven: dict[str, int] = {}
    for h in history:
        if not bl.counted(h["outcome"]):
            k = _sig(h["action_type"], h["target_entity"], h["params"].get("pct"))
            unproven[k] = unproven.get(k, 0) + 1
    failed = {_sig(h["action_type"], h["target_entity"], h["params"].get("pct")): h["round_number"] for h in history if h["outcome"] in bl.FAILURE}
    ctx = {"incidents": [{k: i[k] for k in ("key", "root_metric", "root_name", "change", "kpi_share", "segment", "severity", "onset", "path")} for i in analysis["incidents"]],
           "facts": pack.as_list(), "fact_ids": {f.key: f.id for f in pack.facts}, "settings": settings, "ad_groups": analysis["ad_groups"], "kpi": kpi.metric_id, "kpi_name": kpi.metric_name,
           "kpi_direction": kpi.direction_of_improvement, "failed": failed, "history": history, "unavailable": list(analysis["capability"]["unavailable_metrics"]), "round_number": round_number}
    kb: list[dict[str, Any]] = []
    if use_kb:
        q = " ".join([kpi.metric_name, *(f"{i['root_name']} {'increase' if i['change'] > 0 else 'drop'}" for i in ctx["incidents"][:2])]) + " optimization"
        try:   # fictional case studies are excluded: they are not evidence for a decision
            seen: set[int] = set()
            for h in rag.search(q, k=8, doc_types=["strategy", "metric_definition", "custom"]):
                if h.document_id not in seen and len(kb) < 3:
                    seen.add(h.document_id)
                    kb.append({"id": f"K{len(kb) + 1}", "title": h.title, "section": h.section, "doc_type": h.doc_type, "text": h.text, "document_id": h.document_id})
        except rag.KBUnavailable:
            pass
    p = load_prompt("round_strategy")
    user = p.render_user(
        business=profile.name, objective=profile.objective, kpi=kpi.metric_name, round_number=str(round_number),
        incidents="\n".join(f"{i['key']}: {i['root_name']} ({i['severity']}), path {' > '.join(i['path']) or i['root_metric']}, " + (f"concentrated in {i['segment']['dimension']} '{i['segment']['value']}'" if i["segment"] else "not concentrated") for i in ctx["incidents"]) or "none",
        facts="\n".join(f"{f.id} | {prov[f.id]['evidence_type']} | {f.label} | {f.display}" for f in pack.facts),
        settings="\n".join(", ".join(f"{k}={v}" for k, v in g.items()) for g in settings) or "not available",
        history="\n".join(f"Round {h['round_number']}: {h['action_type']} on {h['target_entity']} {h['params']} -> {h['outcome']}, {h['decision']}" for h in history) or "none",
        unavailable=", ".join(ctx["unavailable"]) or "none",
        catalogue="\n".join(f"{k}: {v['label']}" + (f", pct {v['pct'][0]} to {v['pct'][1]}" if v["pct"] else ", no pct") for k, v in CATALOGUE.items()),
        kb="\n\n".join(f"{h['id']} {h['title']}: {h['text']}" for h in kb) or "none")
    out, rep, attempts, res = None, {"passed": False, "checks": {}}, [], None
    msg = user
    for _ in range(2):
        res = generate(db, LLMRequest(p.name, p.version, p.system, msg, p.schema, p.max_tokens, ctx), provider=provider)
        if not res.ok:
            attempts.append({"ok": False, "error": f"{res.error_kind}: {res.error}"})
            break
        out, rep = validate(res.data, pack, prov, ctx, profile, {h["id"] for h in kb})
        attempts.append({"ok": rep["passed"], "issues": [x for v in rep["checks"].values() for x in v][:10]})
        if rep["passed"]:
            break
        msg = user + "\n\nYour previous answer failed validation: " + "; ".join(attempts[-1]["issues"]) + ". Fix these issues and reply again."
    meta = {"provider": res.provider, "model": res.model, "is_mock": res.is_mock, "prompt": "round_strategy.v1", "attempts": attempts}
    base = {"facts": [{**f.as_dict(), **prov[f.id]} for f in pack.facts], "kb_sources": kb, "validation": rep, "meta": meta, "context": {k: ctx[k] for k in ("history", "failed", "unavailable", "incidents")}}
    if out is None or not rep["passed"]:
        return {**base, "ok": False, "summary": None, "hypotheses": [], "strategies": []}
    rd = lambda t: render(t, pack)[0]  # noqa: E731
    inc = {i["key"]: i for i in ctx["incidents"]}
    cands = []
    for s in out.strategies:
        params = {k: v for k, v in (("pct", s.pct), ("from", s.from_group), ("to", s.to_group)) if v is not None}
        trig = inc[s.incident]["root_metric"] if s.incident in inc else "none"
        bk = (profile.business_type, s.action_type, trig, bl.param_bucket(s.action_type, params))
        b = bl.lookup(beliefs, bk)
        weight = abs(inc[s.incident]["kpi_share"] or 0.3) if s.incident in inc else 0.3
        tried = unproven.get(_sig(s.action_type, s.target, s.pct), 0)
        cur, new = describe_action(s.action_type, s.target, params, settings)
        cands.append({"action_type": s.action_type, "target": s.target, "params": params, "trigger_metric": trig, "current_value": cur, "proposed_value": new,
                      "rationale": rd(s.rationale), "expected_effect": rd(s.expected_effect), "evidence": s.evidence,
                      "ranking": {"score": round(b["mean"] * weight * REPEAT_DISCOUNT**tried, 4), "unproven_tests_here": tried, "success_belief": b["mean"], "belief_ci": [b["ci_low"], b["ci_high"]], "validated_results": b["successes"] + b["failures"], "kpi_weight": weight,
                                  "formula": "mean success belief x share of the KPI change x 0.25 for each earlier unproven test on this campaign"}})
    cands.sort(key=lambda c: -c["ranking"]["score"])
    return {**base, "ok": True, "summary": rd(out.summary), "hypotheses": [{**h.model_dump(), "title": rd(h.title), "explanation": rd(h.explanation), "evidence_type": "business_hypothesis"} for h in out.hypotheses], "strategies": cands}
