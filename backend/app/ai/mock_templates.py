"""Mock LLM templates for the anomaly_insight prompt.

These are fixed rules keyed on the anomaly type, metric and segment concentration. They do not
reason. They exist so the whole pipeline (facts, placeholders, citations, validation, review)
can be demonstrated and tested without an API key. Output is labelled "Mock LLM" everywhere.
Numbers appear only as {{F#}} placeholders.
"""
from __future__ import annotations

from typing import Any

from app.ai.llm.base import LLMRequest
from app.ai.llm.mock import register_mock


class _Facts:
    def __init__(self, facts: list[dict[str, Any]]):
        self.by_key = {f["key"]: f for f in facts}

    def has(self, key: str) -> bool:
        return key in self.by_key

    def ph(self, key: str, absolute: bool = False) -> str:
        f = self.by_key.get(key)
        if not f:
            return "n/a"
        return f"{{{{{f['id']}{'|abs' if absolute else ''}}}}}"

    def id(self, *keys: str) -> list[str]:
        return [self.by_key[k]["id"] for k in keys if k in self.by_key]


def _kb(ctx_kb: list[dict[str, Any]], doc_type: str, prefer: tuple[str, ...] = ()) -> list[str]:
    """First retrieved section of this type whose title mentions the topic; else the first of the type."""
    of_type = [k for k in ctx_kb if k["doc_type"] == doc_type]
    for k in of_type:
        if any(w in k["title"].lower() for w in prefer):
            return [k["id"]]
    return [k["id"] for k in of_type][:1]


_TOPIC = {
    "zero_conversion": ("tracking", "conversions vanished"),
    "overpacing": ("budget", "pacing", "overspend"),
    "cpm": ("cpm", "auction"),
    "ctr": ("creative", "fatigue", "ctr"),
    "cvr": ("conversion-rate", "landing", "checkout", "cvr"),
}


def _join(*parts: str | None) -> str:
    return " ".join(p for p in parts if p)


@register_mock("anomaly_insight")
def anomaly_insight(req: LLMRequest) -> dict[str, Any]:
    c = req.context
    F = _Facts(c["facts"])
    p = c["primary"]
    kb = c.get("kb", [])
    metric, typ = p["metric"], p["anomaly_type"]
    topic = _TOPIC.get(typ) or _TOPIC.get(metric, ())
    play, case, defn = _kb(kb, "strategy", topic), _kb(kb, "case_study", topic), _kb(kb, "metric_definition", topic)
    conc = {d: v["segment"] for d, v in (c.get("concentration") or {}).items() if v.get("concentrated")}
    label = p["metric_label"]

    def chg(m: str) -> str:
        return F.ph(f"{m}.change", absolute=True)

    if typ == "zero_conversion":
        summary = _join(
            f"No conversions were recorded for {F.ph('window.days')} while clicks continued ({F.ph('clicks.window_total')} clicks in the window),",
            f"against roughly {F.ph('conversions.expected')} expected at the baseline conversion rate." if F.has("conversions.expected") else None,
            "A sudden zero with normal click volume usually points to measurement, not demand.")
        hyps = [
            {"title": "Conversion tracking stopped firing", "confidence": "high",
             "explanation": f"Clicks per day changed by {F.ph('clicks.daily_change')} while conversions went to zero, which is the typical signature of a broken tag or event.",
             "evidence": F.id("clicks.daily_change", "conversions.expected") + play + case,
             "validation_steps": ["Complete a test conversion and confirm the event fires", "Compare with the site's own order or lead records for the same days"]},
            {"title": "Checkout or form outage on the site", "confidence": "low",
             "explanation": "If the site's own records also show no orders or leads, the outage is real rather than a tracking gap.",
             "evidence": F.id("conversions.expected") + defn,
             "validation_steps": ["Check site uptime and release history for the start date"]},
        ]
        recs = [
            {"action": "Verify and restore the conversion event", "target": "Site tag / event configuration",
             "rationale": "Normal clicks with zero conversions is most likely a tracking failure.", "category": "tracking",
             "evidence": F.id("clicks.window_total") + play, "confidence": 3, "effort": 1,
             "expected_effect": "Conversions are recorded again from the day of the fix."},
            {"action": "Annotate the outage and hold automated bidding targets", "target": c["campaign_name"],
             "rationale": "Bidding that learns from false zeros can shift delivery in the wrong direction.", "category": "tracking",
             "evidence": F.id("impact.spend_without_conversions") + play, "confidence": 2, "effort": 1,
             "expected_effect": "Reporting and bidding are not distorted by the missing days."},
            {"action": "Add a zero-conversion alert", "target": "Account monitoring",
             "rationale": "Catching the next outage on day one limits the spend without measurable results.", "category": "tracking",
             "evidence": F.id("impact.spend_without_conversions") + case, "confidence": 2, "effort": 2,
             "expected_effect": f"Future outages are caught before {F.ph('impact.spend_without_conversions')} of untracked spend accumulates."},
        ]
    elif typ == "overpacing":
        summary = _join(f"Daily spend changed by {F.ph('spend.daily_change')} versus the baseline for {F.ph('window.days')},",
                        f"an estimated {F.ph('impact.excess_spend')} above the normal level.",
                        f"CVR changed by {F.ph('cvr.change')} in the same window." if F.has("cvr.change") else None)
        hyps = [
            {"title": "Budget setting changed or entered incorrectly", "confidence": "medium",
             "explanation": f"A step change in daily spend of {F.ph('spend.daily_change')} that ends abruptly usually follows a budget, schedule or duplication edit.",
             "evidence": F.id("spend.daily_change", "impact.excess_spend") + play + case,
             "validation_steps": ["Check the change history for budget and schedule edits on the start date"]},
            {"title": "Lifetime budget spending faster near its end date", "confidence": "low",
             "explanation": "Lifetime budgets can accelerate delivery late in a flight.", "evidence": F.id("window.days") + play,
             "validation_steps": ["Confirm the budget type and end date"]},
        ]
        recs = [
            {"action": "Correct the budget cap and confirm the daily limit", "target": c["campaign_name"],
             "rationale": "Stops further overspend immediately.", "category": "budget_pacing",
             "evidence": F.id("impact.excess_spend") + play, "confidence": 3, "effort": 1,
             "expected_effect": "Spend returns to plan from the next day."},
            {"action": "Add a spend alert above plan", "target": "Account monitoring", "category": "budget_pacing",
             "rationale": "Overspend incidents are usually process failures that alerts catch early.",
             "evidence": F.id("spend.daily_change") + case, "confidence": 2, "effort": 1,
             "expected_effect": "The next overspend is caught within a day."},
            {"action": "Report the overspend and its cause to the client", "target": "Client communication", "category": "reporting",
             "rationale": "Transparency about the estimated excess preserves trust.",
             "evidence": F.id("impact.excess_spend") + case, "confidence": 2, "effort": 1,
             "expected_effect": f"The client sees the estimated {F.ph('impact.excess_spend')} and the fix together."},
        ]
    elif metric == "cpm":
        summary = _join(f"CPM changed by {F.ph('cpm.change')} (from {F.ph('cpm.baseline')} to {F.ph('cpm.window')}) while CTR changed by {F.ph('ctr.change')} and CVR by {F.ph('cvr.change')},",
                        f"so the cost increase passes through to CPC ({F.ph('cpc.change')}) and CPA ({F.ph('cpa.change')}).")
        hyps = [
            {"title": "Higher auction competition", "confidence": "medium",
             "explanation": "A broad price increase with steady engagement is typical of more advertisers competing for the same audience.",
             "evidence": F.id("cpm.change", "ctr.change", "cvr.change") + play + case,
             "validation_steps": ["Check whether the rise is present in all segments", "Compare with the same weeks in earlier periods if available"]},
            {"title": "Targeting or bid changes on the campaign", "confidence": "low",
             "explanation": "Narrower audiences or higher bids can also raise the price per impression.",
             "evidence": F.id("cpm.change") + defn, "validation_steps": ["Review recent bid, audience and exclusion edits"]},
        ]
        recs = [
            {"action": "Review the bid strategy against the CPA target", "target": c["campaign_name"], "category": "bidding",
             "rationale": "A cost-cap or target-CPA strategy protects efficiency when prices rise.",
             "evidence": F.id("cpa.change") + play, "confidence": 2, "effort": 1,
             "expected_effect": "CPA stays closer to target, possibly with lower volume."},
            {"action": "Shift part of the budget to placements whose prices rose less", "target": "Channel and placement mix",
             "rationale": "Spreading spend reduces exposure to the most expensive inventory.", "category": "bidding",
             "evidence": F.id("cpm.window", "impact.excess_spend") + play, "confidence": 2, "effort": 2,
             "expected_effect": "Blended CPM rises less than this campaign's CPM."},
            {"action": "Set expectations with the client about the market-wide price increase", "target": "Client communication",
             "category": "reporting", "rationale": "If the rise is market-wide, it is a cost of the period, not a campaign defect.",
             "evidence": F.id("cpm.change") + case, "confidence": 2, "effort": 1,
             "expected_effect": "The client understands why CPA rose and what is being done."},
        ]
    elif metric == "ctr":
        broad = not conc
        summary = _join(f"CTR changed by {F.ph('ctr.change')} (from {F.ph('ctr.baseline')} to {F.ph('ctr.window')}) over {F.ph('window.days')} while CPM changed by {F.ph('cpm.change')},",
                        f"which raised CPC by {chg('cpc')} and CPA by {chg('cpa')}." if F.has("cpc.change") and F.has("cpa.change") else None)
        hyps = [
            {"title": "Creative fatigue", "confidence": "medium" if broad else "low",
             "explanation": ("The decline is broad-based across segments and CPM is roughly stable, which matches an audience tiring of the same creative."
                             if broad else "Creative fatigue is possible, but the decline is concentrated in one segment."),
             "evidence": F.id("ctr.change", "cpm.change") + play + case,
             "validation_steps": ["Check how long the current creatives have run and whether frequency rose"]},
            {"title": "Placement or audience mix shift", "confidence": "low",
             "explanation": "Delivery moving to lower-CTR placements or broader audiences lowers CTR without any creative change.",
             "evidence": F.id("ctr.change") + defn, "validation_steps": ["Compare CTR by placement and audience before and during the window"]},
        ]
        recs = [
            {"action": "Launch two to four new creative variants", "target": c["campaign_name"], "category": "creative_refresh",
             "rationale": "A fresh hook and opening restore engagement when fatigue is the cause.",
             "evidence": F.id("ctr.change") + play, "confidence": 2, "effort": 2,
             "expected_effect": f"CTR moves back toward {F.ph('ctr.baseline')}, lowering CPC."},
            {"action": "Pause the lowest-CTR creatives and cap frequency", "target": "Ad rotation",
             "rationale": "Limits repeated exposure while new creatives ramp up.", "category": "creative_refresh",
             "evidence": F.id("ctr.window") + play, "confidence": 2, "effort": 1,
             "expected_effect": "Slows the decline while the refresh ships."},
            {"action": "Set up a recurring creative refresh cadence", "target": "Account process", "category": "creative_refresh",
             "rationale": "A steady pipeline prevents the next decline.", "evidence": F.id("ctr.change") + case,
             "confidence": 2, "effort": 2, "expected_effect": "Fewer and smaller fatigue episodes."},
        ]
    elif metric == "cvr":
        seg_dim = next(iter(conc), None)
        seg = conc.get(seg_dim) if seg_dim else None
        summary = _join(f"CVR changed by {F.ph('cvr.change')} (from {F.ph('cvr.baseline')} to {F.ph('cvr.window')}) while CTR changed by {F.ph('ctr.change')} and CPC by {F.ph('cpc.change')},",
                        f"so the problem is after the click; CPA changed by {F.ph('cpa.change')}.",
                        f"The {seg_dim.replace('_', ' ')} '{seg}' explains {F.ph(f'attr.{seg_dim}.top_contribution')} of the change with {F.ph(f'attr.{seg_dim}.top_traffic')} of the traffic." if seg else None)
        if seg:
            hyps = [
                {"title": f"Site or landing-page problem affecting {seg}", "confidence": "high",
                 "explanation": f"CVR in {seg} changed by {F.ph(f'attr.{seg_dim}.top_change')}, far more than its traffic share explains, while engagement before the click is stable.",
                 "evidence": F.id(f"attr.{seg_dim}.top_contribution", f"attr.{seg_dim}.top_change", "ctr.change") + play + case,
                 "validation_steps": [f"Test the full journey on {seg}", "Check site releases around the start date"]},
                {"title": "Partial tracking loss on one segment", "confidence": "low",
                 "explanation": "A tag that fails only on some browsers or devices produces the same pattern.",
                 "evidence": F.id("cvr.change") + defn, "validation_steps": ["Compare with site analytics for the same segment"]},
            ]
        else:
            hyps = [
                {"title": "Landing page, offer or checkout change", "confidence": "medium",
                 "explanation": "Engagement before the click is steady, so the drop is in what happens after it.",
                 "evidence": F.id("cvr.change", "ctr.change") + play,
                 "validation_steps": ["Check site, offer and pricing changes around the start date"]},
                {"title": "Lower-intent traffic", "confidence": "low",
                 "explanation": "A shift toward broader audiences can lower conversion rate.", "evidence": F.id("cvr.change") + defn,
                 "validation_steps": ["Compare CVR by audience type before and during the window"]},
            ]
        recs = [
            {"action": f"Test and fix the conversion journey{' on ' + seg if seg else ''}", "target": "Landing page and checkout",
             "rationale": "The fastest recovery is fixing or rolling back the site change.", "category": "landing_page",
             "evidence": F.id("cvr.change", "impact.excess_spend") + play, "confidence": 3 if seg else 2, "effort": 2,
             "expected_effect": f"CVR returns toward {F.ph('cvr.baseline')}."},
            {"action": f"Temporarily shift budget away from {seg}" if seg else "Temporarily cap spend on the affected campaign",
             "target": c["campaign_name"], "category": "targeting",
             "rationale": "Limits spend at the degraded conversion rate while the fix ships.",
             "evidence": F.id("impact.excess_spend") + play, "confidence": 2, "effort": 1,
             "expected_effect": f"Reduces further excess spend (so far {F.ph('impact.excess_spend')})."},
            {"action": "Add a journey check to the release checklist", "target": "Site release process", "category": "landing_page",
             "rationale": "Prevents the same regression from recurring.", "evidence": F.id("cvr.change") + case,
             "confidence": 2, "effort": 2, "expected_effect": "Regressions are caught before launch."},
        ]
    else:  # generic downstream metric (CPA, CPC, ROAS) as primary
        summary = _join(f"{label} changed by {F.ph(f'{metric}.change')}.",
                        f"Its drivers moved as follows: CPM {F.ph('cpm.change')}, CTR {F.ph('ctr.change')}, CVR {F.ph('cvr.change')}.")
        hyps = [{"title": "Driver decomposition", "confidence": "low",
                 "explanation": "The largest driver change above is the most likely source.",
                 "evidence": F.id(f"{metric}.change", "cpm.change", "ctr.change", "cvr.change") + defn,
                 "validation_steps": ["Investigate the driver with the largest change"]}]
        recs = [{"action": "Investigate the largest driver change", "target": c["campaign_name"], "category": "other",
                 "rationale": "The fix depends on which driver moved.", "evidence": F.id(f"{metric}.change") + defn + play,
                 "confidence": 1, "effort": 1, "expected_effect": "A clear root cause to act on."}]
    return {"summary": summary, "hypotheses": hyps, "recommendations": recs}


# ---------------------------------------------------------------- report narrative (Mock)
@register_mock("report_narrative")
def report_narrative(req: LLMRequest) -> dict[str, Any]:
    """Fixed rules over the report fact pack. Not a model; labelled Mock in the report appendix."""
    c = req.context
    F = _Facts(c["facts"])
    val = {f["key"]: f["value"] for f in c["facts"]}
    detailed = c.get("tone") == "detailed"

    def trend(key: str, good_when_up: bool) -> str:
        v = val.get(key)
        if v is None or abs(v) < 0.01:
            return "was broadly stable"
        return "improved" if (v > 0) == good_when_up else "weakened"

    summary = _join(
        f"Across the selected campaigns, spend was {F.ph('spend.value')} and conversions totalled {F.ph('conversions.value')}"
        + (f" ({F.ph('conversions.change')} vs the previous period)." if F.has("conversions.change") else "."),
        f"Cost per acquisition was {F.ph('cpa.value')}" + (f" ({F.ph('cpa.change')})" if F.has("cpa.change") else "")
        + (f" and return on ad spend was {F.ph('roas.value')}" if F.has("roas.value") else "") + ".",
        f"{len(c['anomalies'])} performance issue{'s were' if len(c['anomalies']) != 1 else ' was'} detected and {'is' if len(c['anomalies']) == 1 else 'are'} covered below." if c["anomalies"] else "No significant performance issues were detected.",
    )

    # highlights: campaigns whose efficiency improved most (by ROAS change, then CPA decrease)
    rows = c["campaign_rows"]
    scored = sorted(((val.get(f"camp.{r['key']}.roas.change") or 0) - (val.get(f"camp.{r['key']}.cpa.change") or 0), r) for r in rows)
    best = [r for s, r in reversed(scored) if s > 0][: (4 if detailed else 2)]
    highlights = [{"text": f"{r['label']} delivered {F.ph(f'camp.{r['key']}.conversions.value')} conversions at a CPA of "
                           f"{F.ph(f'camp.{r['key']}.cpa.value')} ({F.ph(f'camp.{r['key']}.cpa.change')} vs the previous period).",
                   "evidence": F.id(f"camp.{r['key']}.conversions.value", f"camp.{r['key']}.cpa.value", f"camp.{r['key']}.cpa.change")}
                  for r in best if F.has(f"camp.{r['key']}.cpa.value")]
    if not highlights:
        highlights = [{"text": f"Delivery remained steady with {F.ph('impressions.value')} impressions and {F.ph('clicks.value')} clicks.",
                       "evidence": F.id("impressions.value", "clicks.value")}]

    issues = []
    for i, a in enumerate(c["anomalies"], 1):
        cause = (f"The team's review points to: {a['approved_hypotheses'][0].lower()}." if a["approved_hypotheses"]
                 else "The cause is being investigated.")
        impact = f" Estimated impact: {F.ph(f'anom.{i}.impact')}." if F.has(f"anom.{i}.impact") else ""
        issues.append({"text": f"{a['campaign_name']}: {a['metric_label']} moved {F.ph(f'anom.{i}.change')} against its recent baseline "
                               f"from {a['window_start']} to {a['window_end']}. {cause}{impact}",
                       "evidence": [f"A{i}"] + F.id(f"anom.{i}.change", f"anom.{i}.impact")})

    recs = c["recommendations"]
    if recs:
        next_steps = [{"text": r["text"].splitlines()[0].replace("**", "").split(" — ")[0].rstrip(".") + f" ({r['campaign_name']}).",
                       "evidence": [f"R{i}"]} for i, r in enumerate(recs[: (4 if detailed else 3)], 1)]
    else:
        next_steps = [{"text": "The account team is reviewing corrective actions for the issues above and will share an action plan.",
                       "evidence": [f"A{i}" for i in range(1, len(c["anomalies"]) + 1)] or F.id("spend.value")}]
    return {"executive_summary": summary, "highlights": highlights, "issues": issues, "next_steps": next_steps}
