"""Views over all rounds of a campaign: timeline, comparison, conclusions, reports."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import markdown as md
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.facts import format_value
from app.db.models_v2 import CampaignV2, EvaluationRow, OptimizationRound
from app.learning import beliefs as bl
from app.rounds.service import approved_strategy, memory_rows, profile_of, rounds
from app.rounds.strategy import CATALOGUE, UNIT

NO_SUM = "Effects are measured against each round's own control group. They are not added up: conditions change between rounds, so a sum would not be a causal total."


def fmt(v: float | None, unit: str) -> str:
    return format_value(v, UNIT.get(unit, unit))


def _kpi(r: OptimizationRound) -> dict[str, Any] | None:
    return next((m for m in (r.analysis or {}).get("metrics", []) if m["metric_id"] == r.analysis["primary_kpi"]), None)


def final_eval(db: Session, r: OptimizationRound) -> EvaluationRow | None:
    return db.scalars(select(EvaluationRow).where(EvaluationRow.round_id == r.id).order_by(EvaluationRow.is_final.desc(), EvaluationRow.id.desc())).first()


def timeline(db: Session, c: CampaignV2) -> list[dict[str, Any]]:
    out, prev = [], None
    for r in rounds(db, c.id):
        k, s, e = _kpi(r), approved_strategy(db, r), final_eval(db, r)
        cur = k["current"] if k else None
        out.append({
            "id": r.id, "round_number": r.round_number, "kind": r.kind, "state": r.state, "observation": [str(r.observation_start), str(r.observation_end)],
            "kpi": k and {"metric_id": k["metric_id"], "name": k["metric_name"], "unit": k["unit"], "value": cur, "reference": k["baseline"], "vs_reference": k["change"],
                          "vs_previous": (cur / prev - 1) if cur is not None and prev else None},
            "incidents": [{x: i[x] for x in ("key", "root_metric", "root_name", "change", "severity", "segment", "kpi_share")} for i in (r.analysis or {}).get("incidents", [])],
            "strategy": s and {"id": s.id, "action_type": s.action_type, "label": CATALOGUE[s.action_type]["label"], "target": s.target_entity, "params": s.params, "origin": s.origin},
            "outcome": r.outcome, "decision": r.decision, "note": r.note, "error": r.error,
            "effect": e and {"lift": e.result["primary"].get("lift"), "ci_low": e.result["primary"].get("ci_low"), "ci_high": e.result["primary"].get("ci_high"), "method": e.result["method"], "is_final": e.is_final, "evidence_quality": e.result["evidence_quality"]}})
        prev = cur if cur is not None else prev
    return out


def conclusions(db: Session, c: CampaignV2) -> dict[str, Any]:
    mem = memory_rows(db, c.workspace_id, campaign_id=c.id)
    line = lambda m: {"round_number": m["round_number"], "action_type": m["action_type"], "label": CATALOGUE[m["action_type"]]["label"], "target": m["target_entity"], "params": m["params"], "lift": m["lift"], "ci_low": m["ci_low"], "ci_high": m["ci_high"], "outcome": m["outcome"], "decision": m["decision"]}  # noqa: E731
    works, failed, open_ = [m for m in mem if m["outcome"] in bl.SUCCESS], [m for m in mem if m["outcome"] in bl.FAILURE], [m for m in mem if not bl.counted(m["outcome"])]
    sig = lambda m: (m["action_type"], m["target_entity"], m["param_bucket"])  # noqa: E731
    repeated = [k for k in {sig(m) for m in failed} if sum(sig(m) == k for m in failed) > 1]
    conflicts = [k for k in {sig(m) for m in works} if k in {sig(m) for m in failed}]
    rs = rounds(db, c.id)
    last = rs[-1] if rs else None
    if not last:
        step = "Start a baseline round."
    elif last.state == "OBSERVING":
        step = "Continue. The test has not reached its planned end."
    elif last.state == "EVALUATING" and last.outcome:
        step = "Roll back. The change did harm." if last.outcome in bl.FAILURE else "Decide whether to roll out." if last.outcome in bl.SUCCESS else "Roll back, or keep the change with a written reason. The result is not conclusive."
    elif last.state in ("COMPLETED", "ROLLED_BACK", "INCONCLUSIVE", "REJECTED", "CANCELLED"):
        inc = (last.analysis or {}).get("incidents", [])
        solved = {m["trigger_metric"] for m in works if m["round_id"] == last.id}
        rest = [i["root_name"] for i in inc if i["root_metric"] not in solved]
        step = f"Start the next round. Still open: {', '.join(rest)}." if rest else "Start the next round and check whether the improvement holds."
    else:
        step = f"Finish round {last.round_number} ({last.state.replace('_', ' ').lower()})."
    return {"worked": [line(m) for m in works], "failed": [line(m) for m in failed], "unverified": [line(m) for m in open_], "repeated_failures": [" / ".join(k) for k in repeated],
            "conflicts": [" / ".join(k) for k in conflicts], "next_step": step, "note": NO_SUM}


def compare(db: Session, c: CampaignV2, a: int, b: int) -> dict[str, Any]:
    by = {r.round_number: r for r in rounds(db, c.id)}
    ra, rb = by.get(a), by.get(b)
    if not ra or not rb or not ra.analysis or not rb.analysis:
        raise KeyError("Both rounds need a finished analysis.")
    mb = {m["metric_id"]: m for m in rb.analysis["metrics"]}
    rows = []
    for m in ra.analysis["metrics"]:
        o = mb.get(m["metric_id"])
        if o:
            ch = None if m["current"] in (None, 0) or o["current"] is None else o["current"] / m["current"] - 1
            rows.append({"metric_id": m["metric_id"], "metric_name": m["metric_name"], "unit": m["unit"], "direction_of_improvement": m["direction_of_improvement"], "a": m["current"], "b": o["current"], "change": ch})
    ia, ib = ({i["root_metric"]: i["root_name"] for i in r.analysis["incidents"]} for r in (ra, rb))
    return {"a": a, "b": b, "metrics": rows, "resolved": [n for k, n in ia.items() if k not in ib], "new": [n for k, n in ib.items() if k not in ia], "persisting": [n for k, n in ib.items() if k in ia],
            "windows": {"a": ra.analysis["observation_window"], "b": rb.analysis["observation_window"]}, "same_profile_version": ra.profile_id == rb.profile_id,
            "note": "A difference between two rounds is an observed change, not the effect of a strategy. See each round's experiment for effects."}


# ------------------------------------------------------------------ reports
REPORTS = {"round": "Single round report", "lifecycle": "Campaign lifecycle report", "strategies": "Strategy evaluation report", "executive": "Executive summary"}


def _pct(v: float | None) -> str:
    return fmt(v, "pct_change")


def _effect(e: dict[str, Any] | None) -> str:
    return "n/a" if not e or e["lift"] is None else f"{_pct(e['lift'])}" + (f" ({_pct(e['ci_low'])} to {_pct(e['ci_high'])})" if e["ci_low"] is not None else " (no interval)")


def _params(p: dict[str, Any]) -> str:
    return ", ".join(x for x in ([f"{p['pct']:+.0%}"] if p.get("pct") else []) + ([f"{p['from']} to {p['to']}"] if p.get("from") else []))


def _table(head: list[str], rows: list[list[Any]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(str(x).replace("|", "/") for x in r) + " |" for r in rows)])


def _round_md(db: Session, c: CampaignV2, r: OptimizationRound, t: dict[str, Any]) -> str:
    out = [f"## Round {r.round_number}{' (observation only)' if r.kind == 'baseline' else ''}", f"State: {r.state.replace('_', ' ').lower()}. Observation window: {t['observation'][0]} to {t['observation'][1]}.", ""]
    a = r.analysis
    if a:
        out += ["### What changed (observed facts)", _table(["Metric", "Reference", "Observed", "Change", "Flag"], [[m["metric_name"], fmt(m["baseline"], m["unit"]), fmt(m["current"], m["unit"]), _pct(m["change"]), "Anomaly" if m["anomalous"] else ""] for m in a["metrics"]]), ""]
        if a["incidents"]:
            out += ["### Where it came from (mathematical attribution)", *[f"- **{i['root_name']}** {_pct(i['change'])}" + (f", {fmt(i['kpi_share'], 'share')} of the KPI change" if i["kpi_share"] is not None else "") + (f", concentrated in {i['segment']['dimension']} {i['segment']['value']}" if i["segment"] else "") + (f". Likely start: {i['onset']}" if i["onset"] else "") for i in a["incidents"]], ""]
        if a["capability"]["unavailable_metrics"]:
            out += ["Not computed because fields are missing: " + ", ".join(a["capability"]["unavailable_metrics"]) + ".", ""]
    hyps = (r.proposal or {}).get("hypotheses", [])
    if hyps:
        out += ["### Possible causes (business hypotheses, not verified)"]
        for h in hyps:
            out += [f"- **{h['title']}** ({h['confidence']} confidence). {h['explanation']} Alternatives: {'; '.join(h['alternative_explanations'])}. Missing evidence: {'; '.join(h['missing_evidence'])}."]
        out.append("")
    s, e = approved_strategy(db, r), final_eval(db, r)
    if s:
        out += ["### Strategy", f"{CATALOGUE[s.action_type]['label']} on {s.target_entity}. {s.current_value} → {s.proposed_value}. Risk: {s.risk_level}. {'Added by a person' if s.origin == 'human' else 'Proposed by the agent'}, approved by a person.", ""]
    if e:
        p = e.result["primary"]
        out += ["### Result " + ("(causally validated effect)" if bl.counted(e.outcome) else "(not validated)"), f"**{e.outcome.replace('_', ' ').capitalize()}**{'' if e.is_final else ' (interim look)'}. {p.get('metric_name', '')} effect {_effect({**p, 'ci_low': p.get('ci_low'), 'ci_high': p.get('ci_high')})}. {' '.join(e.result['reasons'])}", "",
                f"Method: {'A/B test' if e.result['method'] == 'ab_test' else 'difference-in-differences' if e.result['method'] == 'did' else 'before and after only'}. Evidence quality: {e.result['evidence_quality']}. Data maturity: {e.result['maturity']:.0%}. Decision: {r.decision or 'pending'}.", ""]
    return "\n".join(out)


def report_markdown(db: Session, c: CampaignV2, kind: str = "lifecycle", round_number: int | None = None) -> str:
    p, ts, con = profile_of(db, c.profile_id), timeline(db, c), conclusions(db, c)
    rs = rounds(db, c.id)
    sim = c.source == "simulation"
    out = [f"# {REPORTS[kind]}: {c.name}", f"Business: {p.name}. Primary KPI: {p.metric(p.primary_kpi).metric_name}. Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC.", "",
           "> **SIMULATION.** All data comes from the Mock DSP. No real advertising account or customer is involved." if sim else "> Data source: uploaded file. Figures were computed by code from the confirmed field mapping.", ""]
    prov = next((r.proposal["meta"] for r in reversed(rs) if r.proposal), None)
    if prov and prov["is_mock"] and kind != "executive":
        out += ["> Demo Mode: hypotheses come from rule-based templates, not from a language model.", ""]
    if kind == "round":
        t = next((x for x in ts if x["round_number"] == round_number), None)
        if not t:
            raise KeyError("Unknown round.")
        return "\n".join([*out, _round_md(db, c, next(r for r in rs if r.round_number == round_number), t)])
    if kind in ("lifecycle", "executive"):
        done = [t for t in ts if t["kpi"]]
        if done:
            k = done[-1]["kpi"]
            out += ["## Summary", f"{k['name']} was {fmt(k['value'], k['unit'])} in round {done[-1]['round_number']}, {_pct(k['vs_reference'])} against the reference window. {len(con['worked'])} strategies were validated, {len(con['failed'])} failed and {len(con['unverified'])} stayed unverified.", "", f"Next step: {con['next_step']}", ""]
        out += ["## Rounds", _table(["Round", "KPI", "vs reference", "vs previous", "Strategy", "Effect (95% CI)", "Outcome", "Decision"],
                [[t["round_number"], fmt(t["kpi"]["value"], t["kpi"]["unit"]) if t["kpi"] else "n/a", _pct(t["kpi"]["vs_reference"]) if t["kpi"] else "n/a", _pct(t["kpi"]["vs_previous"]) if t["kpi"] else "n/a",
                  f"{t['strategy']['label']} ({t['strategy']['target']})" if t["strategy"] else "None", _effect(t["effect"]), (t["outcome"] or "").replace("_", " ").lower() or "n/a", t["decision"] or "n/a"] for t in ts]), "", NO_SUM, ""]
    if kind in ("strategies", "lifecycle"):
        out += ["## Strategies"]
        for title, key in (("Validated", "worked"), ("Failed", "failed"), ("Unverified", "unverified")):
            out += [f"### {title}", *([f"- Round {m['round_number']}: {m['label']} on {m['target']}" + (f" ({_params(m['params'])})" if _params(m["params"]) else "") + f". Effect {_effect(m)}." for m in con[key]] or ["None."]), ""]
        if con["conflicts"]:
            out += ["Conflicting results: " + "; ".join(con["conflicts"]), ""]
    if kind == "lifecycle":
        out += [_round_md(db, c, r, t) for r, t in zip(rs, ts)]
    return "\n".join(out)


def report_html(text: str, title: str, lang: str = "en") -> str:
    import html

    body = md.markdown(html.escape(text, quote=False).replace("&gt; ", "> "), extensions=["tables", "sane_lists"])
    return f"""<!doctype html><html lang="{'zh-CN' if lang == 'zh' else 'en'}"><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>
body{{font:15px/1.55 system-ui,'PingFang SC','Microsoft YaHei',sans-serif;color:#1c2430;max-width:960px;margin:40px auto;padding:0 24px}}h1{{font-size:24px}}h2{{font-size:18px;margin-top:32px;border-top:1px solid #dde2e8;padding-top:20px}}h3{{font-size:15px}}
table{{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}}th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #e5e8ec;vertical-align:top}}blockquote{{margin:12px 0;padding:8px 12px;background:#f3f5f8}}
@media print{{body{{margin:0;max-width:none}}h2{{break-after:avoid}}tr{{break-inside:avoid}}}}</style></head><body>{body}</body></html>"""


