"""Campaign Performance Report (English, client-facing).

Sections, in order:
  executive_summary  AI narrative   (reviewed)
  key_metrics        Python table   (deterministic, no review needed)
  highlights         AI narrative   (reviewed)
  issues             AI narrative   (reviewed)
  campaign_table     Python table
  recommendations    assembled from APPROVED recommendation items (already reviewed)
  next_steps         AI narrative   (reviewed)
  appendix           methodology + data-source disclaimer (template)

A report can be finalized only when every AI section is approved. Exports of a
non-final report carry a DRAFT watermark.
"""
from __future__ import annotations

import html

from datetime import date, datetime, timedelta, timezone
from typing import Any

import markdown as md
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.ai.mock_templates  # noqa: F401  (registers mock templates)
from app.ai.facts import FactPack, format_value, render
from app.ai.gateway import generate
from app.ai.llm import LLMProvider, LLMRequest
from app.ai.prompts import load_prompt
from app.ai.validator import direction_contradictions, numeric_violations
from app.core import metrics as m
from app.core.demo_data import DISCLAIMER
from app.db.models import AIItem, Anomaly, Dataset, Report, ReviewLog

AI_SECTIONS = ["executive_summary", "highlights", "issues", "next_steps"]
SECTION_ORDER = ["executive_summary", "key_metrics", "highlights", "issues", "campaign_table", "recommendations", "next_steps", "appendix"]
SECTION_TITLES = {
    "executive_summary": "Executive Summary", "key_metrics": "Key Metrics", "highlights": "Performance Highlights",
    "issues": "Issues & Root-Cause Analysis", "campaign_table": "Campaign Breakdown",
    "recommendations": "Recommendations", "next_steps": "Next Steps", "appendix": "Appendix: Methodology & Data",
}
KPI_ORDER = ["spend", "impressions", "clicks", "ctr", "cpc", "cpm", "conversions", "cvr", "cpa", "revenue", "roas"]
PROMPT_NAME, PROMPT_VERSION = "report_narrative", "v1"


class ReportError(Exception):
    def __init__(self, message: str, status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details or {}


# ---------------------------------------------------------------- snapshot (Python only)
def _unit(metric: str) -> str:
    u = m.METRICS[metric].unit
    if metric == "roas":
        return "multiple"
    return {"currency": "currency", "count": "count", "ratio": "ratio"}[u]


def build_snapshot(db: Session, ds: Dataset, campaign_ids: list[str], start: date, end: date) -> dict[str, Any]:
    period = m.Period(start, end)
    cmp_period = period.previous()
    if cmp_period.end < ds.date_min:
        cmp_period = None
    lo = cmp_period.start if cmp_period else start
    df = m.load_frame(db, ds.id, lo, end, {"campaign_id": campaign_ids} if campaign_ids else None)
    if df.empty or m.filter_period(df, period).empty:
        raise ReportError("No data for the selected campaigns and period.", 422)
    ov = m.overview(df, period, cmp_period)
    cur_rows = m.breakdown(m.filter_period(df, period), "campaign_id")
    prev = {r["key"]: r for r in m.breakdown(m.filter_period(df, cmp_period), "campaign_id")} if cmp_period else {}
    for r in cur_rows:
        p = prev.get(r["key"])
        r["change_pct"] = {k: m.change_pct(r[k], p[k] if p else None) for k in m.METRIC_KEYS}
    names = {r["key"]: r["label"] for r in cur_rows}
    chosen = campaign_ids or list(names)

    # anomalies (primary) overlapping the period, with their review state
    anoms = [a for a in db.scalars(select(Anomaly).where(Anomaly.dataset_id == ds.id)).all()
             if (a.details or {}).get("is_primary") and a.scope_id in chosen and a.window_start <= end and a.window_end >= start]
    items = db.scalars(select(AIItem).where(AIItem.parent_type == "anomaly", AIItem.parent_id.in_([a.id for a in anoms]),
                                            AIItem.status != "superseded")).all() if anoms else []
    anomalies, approved_recs = [], []
    sev = {"high": 0, "medium": 1, "low": 2}
    for a in sorted(anoms, key=lambda x: (sev[x.severity], x.window_start)):
        mine = [i for i in items if i.parent_id == a.id]
        insight = next((i for i in mine if i.item_type == "insight"), None)
        hyps = [h["title"] for h in ((insight.content_json or {}).get("output") or {}).get("hypotheses", [])] if insight else []
        from app.ai.insights import impact_value  # local import: avoid cycle
        imp, basis = impact_value(a.est_impact or {})
        anomalies.append({
            "anomaly_id": a.id, "campaign_id": a.scope_id, "campaign_name": (a.details or {}).get("campaign_name", a.scope_id),
            "metric": a.metric, "metric_label": (a.details or {}).get("metric_label", a.metric), "anomaly_type": a.anomaly_type,
            "direction": a.direction, "severity": a.severity, "window_start": a.window_start.isoformat(), "window_end": a.window_end.isoformat(),
            "change_pct": a.change_pct, "impact": imp, "impact_basis": basis,
            "insight_status": insight.status if insight else "none",
            "approved_hypotheses": hyps if insight and insight.status == "approved" else [],
        })
        for r in mine:
            if r.item_type == "recommendation" and r.status == "approved":
                approved_recs.append({"id": r.id, "anomaly_id": a.id, "campaign_name": (a.details or {}).get("campaign_name", a.scope_id),
                                      "text": r.edited_text or r.rendered_text, "priority_score": r.priority_score})
    approved_recs.sort(key=lambda r: -(r["priority_score"] or 0))
    return {
        "dataset_id": ds.id, "dataset_name": ds.name, "is_synthetic": ds.is_synthetic,
        "period": period.as_dict(), "compare_period": cmp_period.as_dict() if cmp_period else None,
        "campaigns": [{"id": c, "name": names.get(c, c)} for c in chosen],
        "kpis": ov["metrics"], "campaign_rows": cur_rows, "anomalies": anomalies, "approved_recommendations": approved_recs,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def build_report_facts(snap: dict[str, Any]) -> FactPack:
    pack = FactPack()
    for k in KPI_ORDER:
        v = snap["kpis"][k]
        label = m.METRICS[k].label
        pack.add(f"{k}.value", f"{label}, report period (all selected campaigns)", v["value"], _unit(k), "metric")
        pack.add(f"{k}.previous", f"{label}, previous period", v["previous"], _unit(k), "metric")
        pack.add(f"{k}.change", f"{label} change vs previous period", v["change_pct"], "pct_change", "metric")
    for r in snap["campaign_rows"]:
        for k in ("spend", "conversions", "cpa", "roas"):
            pack.add(f"camp.{r['key']}.{k}.value", f"{r['label']}: {m.METRICS[k].label}", r[k], _unit(k), "campaign")
            pack.add(f"camp.{r['key']}.{k}.change", f"{r['label']}: {m.METRICS[k].label} change vs previous period",
                     (r.get("change_pct") or {}).get(k), "pct_change", "campaign")
        pack.add(f"camp.{r['key']}.spend_share", f"{r['label']}: share of total spend", r["spend_share"], "share", "campaign")
    for i, a in enumerate(snap["anomalies"], 1):
        pack.add(f"anom.{i}.change", f"Anomaly {i} ({a['campaign_name']}, {a['metric_label']}): change vs its baseline", a["change_pct"], "pct_change", "anomaly")
        if a["impact"]:
            pack.add(f"anom.{i}.impact", f"Anomaly {i} ({a['campaign_name']}): estimated {a['impact_basis'].replace('_', ' ')}", a["impact"], "currency", "anomaly")
    return pack


# ---------------------------------------------------------------- narrative (LLM) + validation
class Point(BaseModel):
    text: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)


class ReportNarrative(BaseModel):
    executive_summary: str = Field(min_length=1)
    highlights: list[Point] = Field(min_length=1, max_length=4)
    issues: list[Point] = Field(max_length=5)
    next_steps: list[Point] = Field(min_length=1, max_length=4)


def _section_text(key: str, n: ReportNarrative, pack: FactPack) -> str:
    r = lambda t: render(t, pack)[0]  # noqa: E731
    if key == "executive_summary":
        return r(n.executive_summary)
    pts = {"highlights": n.highlights, "issues": n.issues, "next_steps": n.next_steps}[key]
    if not pts:
        return "_No issues were detected in this period._" if key == "issues" else ""
    return "\n".join(f"- {r(p.text)}" for p in pts)


def validate_narrative(data: dict | None, pack: FactPack, allowed_refs: set[str]) -> tuple[ReportNarrative | None, dict[str, dict]]:
    """Per-section validation. Direction checks run on the executive summary only: other sections talk
    about individual campaigns, whose direction can legitimately differ from the account total."""
    try:
        n = ReportNarrative.model_validate(data or {})
    except ValidationError as e:
        return None, {"_schema": {"passed": False, "schema_errors": [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()][:10]}}
    fact_ids = {f.id for f in pack.facts}
    out: dict[str, dict] = {}
    for key in AI_SECTIONS:
        raw_texts = [n.executive_summary] if key == "executive_summary" else [p.text for p in getattr(n, key)]
        refs = [] if key == "executive_summary" else [r for p in getattr(n, key) for r in p.evidence]
        unknown = sorted({r for r in refs if r not in fact_ids and r not in allowed_refs})
        unknown += sorted({f for t in raw_texts for f in render(t, pack)[1]})
        nums = [{"where": key, "number": v.number, "context": v.context} for t in raw_texts for v in numeric_violations(t, pack)]
        contra = [c for t in raw_texts for c in direction_contradictions(t, pack)] if key == "executive_summary" else []
        out[key] = {"passed": not unknown and not nums and not contra, "schema_ok": True, "numeric_violations": nums,
                    "unknown_references": unknown, "contradictions": contra, "evidence": refs}
    return n, out


def _prompt_inputs(snap: dict[str, Any], pack: FactPack, tone: str, client: str) -> tuple[str, dict[str, Any]]:
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    anomalies = "\n".join(
        f"A{i} | {a['campaign_name']} | {a['metric_label']} {a['anomaly_type']} {a['window_start']}..{a['window_end']} | severity {a['severity']}"
        f" | reviewed causes: {', '.join(a['approved_hypotheses']) or 'not yet reviewed'}"
        for i, a in enumerate(snap["anomalies"], 1)) or "(none)"
    recs = "\n".join(f"R{i} | {r['campaign_name']} | {r['text'].splitlines()[0].replace('**', '')}"
                     for i, r in enumerate(snap["approved_recommendations"], 1)) or "(none approved yet)"
    user = prompt.render_user(
        client=client, period=f"{snap['period']['start']} to {snap['period']['end']}",
        compare=(f"{snap['compare_period']['start']} to {snap['compare_period']['end']}" if snap["compare_period"] else "none"),
        campaigns=", ".join(c["name"] for c in snap["campaigns"]), tone=tone,
        facts_table="\n".join(f"{f.id} | {f.label} | {f.display}" for f in pack.facts), anomalies=anomalies, recommendations=recs,
    )
    ctx = {"facts": pack.as_list(), "anomalies": snap["anomalies"], "recommendations": snap["approved_recommendations"],
           "campaign_rows": [{"key": r["key"], "label": r["label"]} for r in snap["campaign_rows"]], "tone": tone, "client": client}
    return user, ctx


def dry_run_narrative(db: Session, ds: Dataset, start: date, end: date, provider: LLMProvider | None = None,
                      campaign_ids: list[str] | None = None, tone: str = "executive"):
    """Generate + validate a narrative without creating a report (used by evaluation)."""
    snap = build_snapshot(db, ds, campaign_ids or [], start, end)
    pack = build_report_facts(snap)
    user, ctx = _prompt_inputs(snap, pack, tone, "the client")
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    allowed = {f"A{i}" for i in range(1, len(snap["anomalies"]) + 1)} | {f"R{i}" for i in range(1, len(snap["approved_recommendations"]) + 1)}
    res = generate(db, LLMRequest(prompt.name, prompt.version, prompt.system, user, prompt.schema, prompt.max_tokens, ctx), provider=provider)
    if not res.ok:
        return None, {}, pack, [{"ok": False, "error": res.error}]
    n, checks = validate_narrative(res.data, pack, allowed)
    return n, checks, pack, [{"ok": n is not None and all(c["passed"] for c in checks.values()), "latency_ms": res.latency_ms}]


# ---------------------------------------------------------------- deterministic sections
def _fmt(k: str, v: float | None) -> str:
    return format_value(v, _unit(k))


def key_metrics_md(snap: dict[str, Any]) -> str:
    has_cmp = snap["compare_period"] is not None
    head = "| Metric | This period | Previous period | Change |\n|---|---:|---:|---:|" if has_cmp else "| Metric | This period |\n|---|---:|"
    rows = []
    for k in KPI_ORDER:
        v = snap["kpis"][k]
        if has_cmp:
            rows.append(f"| {m.METRICS[k].label} | {_fmt(k, v['value'])} | {_fmt(k, v['previous'])} | {format_value(v['change_pct'], 'pct_change')} |")
        else:
            rows.append(f"| {m.METRICS[k].label} | {_fmt(k, v['value'])} |")
    return head + "\n" + "\n".join(rows)


def campaign_table_md(snap: dict[str, Any]) -> str:
    head = "| Campaign | Spend | Share | Conversions | CPA | CPA change | ROAS | ROAS change |\n|---|---:|---:|---:|---:|---:|---:|---:|"
    rows = []
    for r in snap["campaign_rows"]:
        ch = r.get("change_pct") or {}
        rows.append(f"| {r['label']} | {_fmt('spend', r['spend'])} | {format_value(r['spend_share'], 'share')} | {_fmt('conversions', r['conversions'])} | "
                    f"{_fmt('cpa', r['cpa'])} | {format_value(ch.get('cpa'), 'pct_change')} | {_fmt('roas', r['roas'])} | {format_value(ch.get('roas'), 'pct_change')} |")
    return head + "\n" + "\n".join(rows)


def recommendations_md(snap: dict[str, Any]) -> str:
    recs = snap["approved_recommendations"]
    if not recs:
        return "_No recommendations have been approved for the anomalies in this period yet. Review them on the AI Insights page and regenerate the report._"
    out = []
    for i, r in enumerate(recs, 1):
        body = r["text"].replace("\n\n", "\n   ")
        out.append(f"{i}. {body}\n   _Campaign: {r['campaign_name']}_")
    return "\n".join(out)


def appendix_md(snap: dict[str, Any], meta: dict[str, Any]) -> str:
    lines = [
        "**Data source.** " + (DISCLAIMER if snap["is_synthetic"] else f"Dataset \"{snap['dataset_name']}\" uploaded by the account team."),
        "",
        f"**Period.** {snap['period']['start']} to {snap['period']['end']}"
        + (f", compared with {snap['compare_period']['start']} to {snap['compare_period']['end']}." if snap["compare_period"] else ". No comparison period available."),
        "",
        "**Calculations.** All figures are computed directly from the campaign data: rates are ratios of totals "
        "(for example CPA = total spend ÷ total conversions), never averages of daily rates. Values shown as \"n/a\" could not be computed (for example, no conversions).",
        "",
        "**Anomaly detection.** Statistical tests on daily data compare each campaign with its own recent baseline "
        "(7-day window vs 21-day baseline, Mann-Whitney U test; spend spikes via robust z-score; zero-conversion days via expected-count test).",
        "",
        f"**AI assistance.** Narrative sections were drafted by {'a template engine (Mock LLM)' if meta.get('is_mock') else meta.get('model', 'an AI model')} "
        "using only the figures in this report, checked automatically against those figures, and reviewed by the account team before release.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- create / regenerate
def _supersede(db: Session, report: Report, reviewer: str) -> None:
    for it in db.scalars(select(AIItem).where(AIItem.parent_type == "report", AIItem.parent_id == report.id, AIItem.status != "superseded")).all():
        db.add(ReviewLog(ai_item_id=it.id, action="regenerate", reviewer=reviewer, before_text=it.edited_text or it.rendered_text,
                         comment=f"Superseded by report regeneration (previous status: {it.status})"))
        it.status = "superseded"


def generate_narrative(db: Session, report: Report, provider: LLMProvider | None = None, reviewer: str = "local-user") -> None:
    ds = db.get(Dataset, report.dataset_id)
    snap = build_snapshot(db, ds, report.campaign_ids or [], report.period_start, report.period_end)
    pack = build_report_facts(snap)
    user, ctx = _prompt_inputs(snap, pack, report.tone, report.client_name or "the client")
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    allowed = {f"A{i}" for i in range(1, len(snap["anomalies"]) + 1)} | {f"R{i}" for i in range(1, len(snap["approved_recommendations"]) + 1)}
    req = LLMRequest(prompt.name, prompt.version, prompt.system, user, prompt.schema, prompt.max_tokens, ctx)
    attempts, narrative, checks, result = [], None, {}, None
    for _ in range(2):
        result = generate(db, req, provider=provider)
        if not result.ok:
            attempts.append({"ok": False, "error": f"{result.error_kind}: {result.error}", "llm_call_id": result.llm_call_id, "latency_ms": result.latency_ms})
            break
        narrative, checks = validate_narrative(result.data, pack, allowed)
        passed = narrative is not None and all(c["passed"] for c in checks.values())
        attempts.append({"ok": passed, "error": None, "llm_call_id": result.llm_call_id, "latency_ms": result.latency_ms})
        if passed:
            break
        problems = "; ".join(
            [f"{v['number']} in {v['where']} is not a provided fact" for c in checks.values() for v in c.get("numeric_violations", [])][:5]
            + [f"unknown reference {u}" for c in checks.values() for u in c.get("unknown_references", [])][:5]
            + [x for c in checks.values() for x in c.get("contradictions", [])][:3]
            + checks.get("_schema", {}).get("schema_errors", [])[:3])
        req = LLMRequest(prompt.name, prompt.version, prompt.system,
                         user + f"\n\nYour previous answer failed validation: {problems}. Use {{{{F#}}}} placeholders for every number.",
                         prompt.schema, prompt.max_tokens, ctx)
    if narrative is None:
        raise ReportError("The model did not return a usable report narrative.", 502, {"attempts": attempts, "checks": checks})

    meta = {"provider": result.provider, "model": result.model, "served_by": result.served_by, "is_mock": result.is_mock,
            "prompt": f"{prompt.name}.{prompt.version}", "attempts": attempts}
    _supersede(db, report, reviewer)
    for key in AI_SECTIONS:
        c = checks[key]
        db.add(AIItem(item_type="report_section", parent_type="report", parent_id=report.id, section_key=key,
                      content_json={"section": key, "raw": getattr(narrative, key) if key == "executive_summary"
                                    else [p.model_dump() for p in getattr(narrative, key)]},
                      rendered_text=_section_text(key, narrative, pack), evidence=[{"id": e} for e in c["evidence"]],
                      validation=c, status="draft", llm_call_id=attempts[-1]["llm_call_id"]))
    snap["facts"] = pack.as_list()
    snap["meta"] = meta
    report.metrics_snapshot = snap
    report.status = "draft"
    report.finalized_at = None
    db.commit()


def create_report(db: Session, *, dataset_id: int, client_name: str, campaign_ids: list[str], start: date, end: date,
                  tone: str = "executive", title: str | None = None, provider: LLMProvider | None = None) -> Report:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise ReportError("Dataset not found", 404)
    if start > end:
        raise ReportError("start must be on or before end", 422)
    if tone not in ("executive", "detailed"):
        raise ReportError("tone must be 'executive' or 'detailed'", 422)
    prev = m.Period(start, end).previous()
    report = Report(dataset_id=ds.id, title=title or f"Campaign Performance Report — {client_name}", client_name=client_name,
                    campaign_ids=campaign_ids, period_start=start, period_end=end,
                    compare_start=prev.start if prev.end >= ds.date_min else None, compare_end=prev.end if prev.end >= ds.date_min else None,
                    tone=tone, status="draft", version=1)
    db.add(report)
    db.flush()
    try:
        generate_narrative(db, report, provider=provider)
    except ReportError:
        db.rollback()
        raise
    db.refresh(report)
    return report


def regenerate(db: Session, report: Report, provider: LLMProvider | None = None, reviewer: str = "local-user") -> Report:
    generate_narrative(db, report, provider=provider, reviewer=reviewer)
    report.version += 1
    db.commit()
    db.refresh(report)
    return report


# ---------------------------------------------------------------- read model, finalize, export
def sections(db: Session, report: Report) -> list[AIItem]:
    return list(db.scalars(select(AIItem).where(AIItem.parent_type == "report", AIItem.parent_id == report.id,
                                                AIItem.status != "superseded").order_by(AIItem.id)).all())


def readiness(items: list[AIItem]) -> dict[str, Any]:
    ai = [i for i in items if i.section_key in AI_SECTIONS]
    return {"approved": sum(i.status == "approved" for i in ai), "total": len(ai),
            "ready": bool(ai) and all(i.status == "approved" for i in ai),
            "blocked_by_validation": sum(not (i.validation or {}).get("passed", False) for i in ai)}


def bundle(db: Session, report: Report) -> dict[str, Any]:
    from app.ai.insights import _item_dict  # reuse item serialization

    items = {i.section_key: i for i in sections(db, report)}
    snap = report.metrics_snapshot or {}
    out_sections = []
    for key in SECTION_ORDER:
        if key in AI_SECTIONS:
            it = items.get(key)
            out_sections.append({"key": key, "title": SECTION_TITLES[key], "kind": "ai", "item": _item_dict(it) if it else None})
        else:
            out_sections.append({"key": key, "title": SECTION_TITLES[key], "kind": "data", "markdown": _data_section(key, snap)})
    return {
        "id": report.id, "title": report.title, "client_name": report.client_name, "dataset_id": report.dataset_id,
        "campaign_ids": report.campaign_ids, "period": snap.get("period"), "compare_period": snap.get("compare_period"),
        "tone": report.tone, "status": report.status, "version": report.version, "created_at": report.created_at,
        "finalized_at": report.finalized_at, "is_synthetic": snap.get("is_synthetic"), "meta": snap.get("meta"),
        "readiness": readiness(list(items.values())), "sections": out_sections, "facts": snap.get("facts", []),
        "anomaly_count": len(snap.get("anomalies", [])), "approved_recommendation_count": len(snap.get("approved_recommendations", [])),
    }


def _data_section(key: str, snap: dict[str, Any]) -> str:
    if not snap:
        return ""
    return {"key_metrics": key_metrics_md, "campaign_table": campaign_table_md, "recommendations": recommendations_md}.get(
        key, lambda s: appendix_md(s, s.get("meta") or {}))(snap)


def finalize(db: Session, report: Report) -> Report:
    r = readiness(sections(db, report))
    if not r["ready"]:
        raise ReportError(f"All AI-written sections must be approved before finalizing ({r['approved']}/{r['total']} approved).", 409)
    report.status = "final"
    report.finalized_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(report)
    return report


def on_section_changed(db: Session, report_id: int) -> None:
    """Any review change to a section of a final report puts it back to draft."""
    rep = db.get(Report, report_id)
    if rep and rep.status == "final" and not readiness(sections(db, rep))["ready"]:
        rep.status = "draft"
        rep.finalized_at = None
        db.commit()


def to_markdown(db: Session, report: Report) -> str:
    b = bundle(db, report)
    p, c = b["period"], b["compare_period"]
    lines = []
    if b["status"] != "final":
        lines += [f"> **DRAFT — not approved for client use.** {b['readiness']['approved']}/{b['readiness']['total']} AI-written sections approved.", ""]
    lines += [f"# {b['title']}", "",
              f"**Client:** {b['client_name']}  ",
              f"**Period:** {p['start']} to {p['end']}" + (f" (vs {c['start']} to {c['end']})  " if c else "  "),
              f"**Version:** {b['version']} · **Status:** {b['status'].upper()}" + (f" · finalized {b['finalized_at']:%Y-%m-%d}" if b["finalized_at"] else ""), ""]
    if b["is_synthetic"]:
        lines += ["> **Synthetic demo data.** Not from any real advertising platform; all brands are fictional.", ""]
    for s in b["sections"]:
        body = s["markdown"] if s["kind"] == "data" else ((s["item"] or {}).get("text") or "_Section missing._")
        lines += [f"## {s['title']}", "", body, ""]
    return "\n".join(lines).strip() + "\n"


_CSS = """
body{font-family:-apple-system,Segoe UI,Inter,Roboto,sans-serif;color:#0f172a;max-width:860px;margin:40px auto;padding:0 32px;line-height:1.55;font-size:14px}
h1{font-size:24px;margin:0 0 8px} h2{font-size:15px;text-transform:uppercase;letter-spacing:.04em;color:#475569;border-bottom:1px solid #e2e8f0;padding-bottom:6px;margin-top:32px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums} th,td{border-bottom:1px solid #e2e8f0;padding:6px 8px;text-align:left}
th{color:#64748b;font-weight:600} td:not(:first-child),th:not(:first-child){text-align:right}
blockquote{margin:12px 0;padding:8px 12px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;color:#78350f}
.watermark{position:fixed;top:40%;left:0;right:0;text-align:center;font-size:120px;font-weight:800;color:rgba(220,60,61,.10);transform:rotate(-24deg);pointer-events:none;z-index:0}
@media print{body{margin:0}.noprint{display:none}}
"""


def to_html(db: Session, report: Report) -> str:
    # names come from uploaded files: show them as text, never as HTML
    body = md.markdown(html.escape(to_markdown(db, report), quote=False).replace("&gt; ", "> "), extensions=["tables", "sane_lists"])
    wm = '<div class="watermark">DRAFT</div>' if report.status != "final" else ""
    return (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{html.escape(report.title)}</title><style>{_CSS}</style></head>"
            f"<body>{wm}<p class=\"noprint\" style=\"color:#64748b;font-size:12px\">Use your browser's Print → Save as PDF to create a PDF.</p>{body}</body></html>")


def default_period(ds: Dataset) -> tuple[date, date]:
    end = ds.date_max
    return max(ds.date_min, end - timedelta(days=27)), end
