"""Insight pipeline for one anomaly incident.

facts (Python) -> KB retrieval -> prompt -> LLM (via gateway) -> validation -> one corrective
retry if validation fails -> priority scoring (Python) -> stored as draft AI items for review.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

import app.ai.mock_templates  # noqa: F401  (registers the mock template)
from app.ai import rag
from app.ai.facts import FactPack, build_incident_facts, render
from app.ai.gateway import generate
from app.ai.llm import LLMProvider, LLMRequest
from app.ai.prompts import load_prompt
from app.ai.validator import InsightOutput, validate_output
from app.db.models import AIItem, Anomaly, ReviewLog

PROMPT_NAME, PROMPT_VERSION = "anomaly_insight", "v1"


class InsightError(Exception):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.details = details or {}


# ---------------------------------------------------------------- priority (deterministic)
def impact_value(est_impact: dict[str, float]) -> tuple[float, str]:
    """Monetary impact used for prioritization, and which estimate it came from."""
    for key in ("excess_spend", "spend_without_conversions", "lost_revenue"):
        v = (est_impact or {}).get(key)
        if v:
            return float(v), key
    return 0.0, "none"


def priority_score(impact: float, confidence: int, effort: int) -> float:
    """Impact × Confidence ÷ Effort, with confidence scaled to 1/3..1 so the score stays in currency units."""
    return round(impact * (confidence / 3) / max(effort, 1), 2)


PRIORITY_FORMULA = "Priority = Impact × (Confidence ÷ 3) ÷ Effort. Impact = the incident's estimated excess spend (Python); Confidence and Effort = 1–3."


# ---------------------------------------------------------------- incident lookup
def incident_of(db: Session, anomaly: Anomaly) -> tuple[Anomaly, list[Anomaly]]:
    key = (anomaly.details or {}).get("incident_key")
    members = [a for a in db.scalars(select(Anomaly).where(Anomaly.dataset_id == anomaly.dataset_id)).all()
               if (a.details or {}).get("incident_key") == key] if key else [anomaly]
    primary = next((a for a in members if (a.details or {}).get("is_primary")), anomaly)
    return primary, [a for a in members if a.id != primary.id]


# ---------------------------------------------------------------- prompt pieces
def facts_table(pack: FactPack) -> str:
    return "\n".join(f"{f.id} | {f.label} | {f.display}" for f in pack.facts)


def kb_block(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "(no knowledge-base sections available)"
    return "\n\n".join(
        f"{h['id']} [{h['doc_type']}{', FICTIONAL' if h['is_fictional'] else ''}] {h['title']} — {h['section'] or 'Overview'}\n{h['text'].split(chr(10), 1)[-1]}"
        for h in hits)


def retrieve_kb(primary: Anomaly, related: list[Anomaly]) -> tuple[list[dict[str, Any]], str, str | None]:
    a = {"metric": primary.metric, "direction": primary.direction, "anomaly_type": primary.anomaly_type,
         "contributions": (primary.details or {}).get("contributions", {})}
    rel = [{"metric": r.metric, "direction": r.direction} for r in related]
    query = rag.build_anomaly_query(a, rel)
    try:
        hits = rag.retrieve_with_quota(query, k=5)
    except rag.KBUnavailable as e:
        return [], query, str(e)
    return [{"id": f"K{i}", "chunk_id": h.chunk_id, "document_id": h.document_id, "title": h.title, "doc_type": h.doc_type,
             "section": h.section, "is_fictional": h.is_fictional, "text": h.text, "score": h.score}
            for i, h in enumerate(hits, 1)], query, None


# ---------------------------------------------------------------- rendering stored text
def _r(text: str, pack: FactPack) -> str:
    return render(text, pack)[0]


def render_insight_markdown(out: InsightOutput, pack: FactPack) -> str:
    lines = [_r(out.summary, pack), ""]
    for i, h in enumerate(out.hypotheses, 1):
        lines += [f"**{i}. {_r(h.title, pack)}** ({h.confidence} confidence) — {_r(h.explanation, pack)}", ""]
        lines += [f"- Check: {_r(s, pack)}" for s in h.validation_steps]
        lines.append("")  # blank line ends the list so the next hypothesis is its own paragraph
    return "\n".join(lines).strip()


def render_recommendation_markdown(rec: dict[str, Any], pack: FactPack) -> str:
    return (f"**{_r(rec['action'], pack)}** — {_r(rec['target'], pack)}\n\n{_r(rec['rationale'], pack)}\n\n"
            f"Expected effect: {_r(rec['expected_effect'], pack)}")


# ---------------------------------------------------------------- pipeline
@dataclass
class Attempt:
    llm_call_id: int | None
    ok: bool
    error: str | None
    validation: dict[str, Any] | None
    latency_ms: float


@dataclass
class PipelineResult:
    primary: Anomaly
    related: list[Anomaly]
    pack: FactPack
    ctx: dict[str, Any]
    kb_hits: list[dict[str, Any]]
    kb_query: str
    kb_error: str | None
    prompt_id: str
    out: InsightOutput | None
    report: Any
    attempts: list[Attempt]
    result: Any  # last GatewayResult
    raw: dict[str, Any] | None


def run_pipeline(db: Session, anomaly_id: int, provider: LLMProvider | None = None) -> PipelineResult:
    """Facts -> retrieval -> prompt -> LLM -> validation (+1 corrective retry). Persists nothing
    except the llm_calls log, so evaluation can exercise the exact production path."""
    anomaly = db.get(Anomaly, anomaly_id)
    if not anomaly:
        raise InsightError("Anomaly not found")
    primary, related = incident_of(db, anomaly)
    pack, ctx = build_incident_facts(db, primary, related)
    kb_hits, kb_query, kb_error = retrieve_kb(primary, related)
    kb_ids = {h["id"] for h in kb_hits}

    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    p = ctx["primary"]
    user = prompt.render_user(
        campaign_name=ctx["campaign_name"], campaign_id=ctx["campaign_id"], primary_label=p["metric_label"],
        direction_word="increased" if p["direction"] == "up" else "decreased", anomaly_type=p["anomaly_type"],
        window=ctx["window"], baseline=ctx["baseline"], severity=p["severity"],
        related=", ".join(f"{r['metric_label']} ({'up' if r['direction'] == 'up' else 'down'})" for r in ctx["related"]) or "none",
        concentration="; ".join(f"{d}: {'concentrated in ' + v['segment'] if v['concentrated'] else 'not concentrated'}"
                                for d, v in ctx["concentration"].items()) or "not computed",
        facts_table=facts_table(pack), kb_block=kb_block(kb_hits),
    )
    llm_ctx = {**ctx, "facts": pack.as_list(), "kb": [{k: h[k] for k in ("id", "doc_type", "title")} for h in kb_hits]}

    attempts: list[Attempt] = []
    out, report, result, raw = None, None, None, None
    req = LLMRequest(prompt.name, prompt.version, prompt.system, user, prompt.schema, prompt.max_tokens, llm_ctx)
    for _ in range(2):  # first try + one corrective retry driven by the validator
        result = generate(db, req, provider=provider)
        if not result.ok:
            attempts.append(Attempt(result.llm_call_id, False, f"{result.error_kind}: {result.error}", None, result.latency_ms))
            break
        raw = result.data
        out, report = validate_output(result.data, pack, kb_ids)
        attempts.append(Attempt(result.llm_call_id, report.passed, None, report.as_dict(), result.latency_ms))
        if report.passed:
            break
        req = LLMRequest(prompt.name, prompt.version, prompt.system,
                         user + f"\n\nYour previous answer failed validation: {report.feedback()}. Fix these issues and reply again.",
                         prompt.schema, prompt.max_tokens, llm_ctx)
    return PipelineResult(primary, related, pack, ctx, kb_hits, kb_query, kb_error, f"{prompt.name}.{prompt.version}",
                          out, report, attempts, result, raw)


def generate_insight(db: Session, anomaly_id: int, provider: LLMProvider | None = None, reviewer: str = "local-user") -> dict[str, Any]:
    pr = run_pipeline(db, anomaly_id, provider)
    primary, pack, ctx, kb_hits, kb_query, kb_error = pr.primary, pr.pack, pr.ctx, pr.kb_hits, pr.kb_query, pr.kb_error
    out, report, attempts, result = pr.out, pr.report, pr.attempts, pr.result
    prompt = load_prompt(PROMPT_NAME, PROMPT_VERSION)
    if out is None:
        raise InsightError("The model did not return a usable answer.",
                           {"attempts": [asdict(a) for a in attempts], "validation": report.as_dict() if report else None})

    # supersede earlier items for this incident (their review history is kept)
    old = db.scalars(select(AIItem).where(AIItem.parent_type == "anomaly", AIItem.parent_id == primary.id,
                                          AIItem.status != "superseded")).all()
    for it in old:
        db.add(ReviewLog(ai_item_id=it.id, action="regenerate", reviewer=reviewer, before_text=it.edited_text or it.rendered_text,
                         after_text=None, comment=f"Superseded by a new generation (previous status: {it.status})"))
        it.status = "superseded"

    impact, impact_basis = impact_value(primary.est_impact or {})
    meta = {"provider": result.provider, "model": result.model, "served_by": result.served_by, "is_mock": result.is_mock,
            "prompt": f"{prompt.name}.{prompt.version}", "attempts": [asdict(a) for a in attempts],
            "latency_ms": round(sum(a.latency_ms for a in attempts), 1), "kb_query": kb_query, "kb_error": kb_error}
    rep = report.as_dict()
    insight = AIItem(
        item_type="insight", parent_type="anomaly", parent_id=primary.id,
        content_json={"output": out.model_dump(), "facts": pack.as_list(), "kb_sources": kb_hits, "context": ctx,
                      "meta": meta, "dataset_id": primary.dataset_id, "incident_key": (primary.details or {}).get("incident_key"),
                      "impact": {"value": impact, "basis": impact_basis, "formula": PRIORITY_FORMULA}},
        rendered_text=render_insight_markdown(out, pack),
        evidence=[{"id": r} for h in out.hypotheses for r in h.evidence],
        validation=rep, status="draft", llm_call_id=attempts[-1].llm_call_id,
    )
    db.add(insight)
    for i, rec in enumerate(out.recommendations, 1):
        where = f"recommendation {i}"
        own_issues = [v for v in rep["numeric_violations"] if v["where"] == where] + [c for c in rep["contradictions"] if c.startswith(where)]
        bad_refs = [r for r in rec.evidence if r in rep["unknown_references"]]
        rd = rec.model_dump()
        db.add(AIItem(
            item_type="recommendation", parent_type="anomaly", parent_id=primary.id, section_key=f"rec{i}",
            content_json={"recommendation": rd, "dataset_id": primary.dataset_id, "category": rec.category},
            rendered_text=render_recommendation_markdown(rd, pack), evidence=[{"id": r} for r in rec.evidence],
            impact=impact, confidence=rec.confidence, effort=rec.effort, priority_score=priority_score(impact, rec.confidence, rec.effort),
            validation={"passed": rep["schema_ok"] and not own_issues and not bad_refs, "issues": own_issues, "unknown_references": bad_refs},
            status="draft", llm_call_id=attempts[-1].llm_call_id,
        ))
    db.commit()
    return bundle(db, primary.id)


# ---------------------------------------------------------------- read model
def _item_dict(it: AIItem) -> dict[str, Any]:
    return {"id": it.id, "item_type": it.item_type, "status": it.status, "text": it.edited_text or it.rendered_text,
            "original_text": it.rendered_text, "edited": it.edited_text is not None, "evidence": [e["id"] for e in (it.evidence or [])],
            "validation": it.validation, "priority_score": it.priority_score, "impact": it.impact, "confidence": it.confidence,
            "effort": it.effort, "category": (it.content_json or {}).get("category"), "created_at": it.created_at, "updated_at": it.updated_at}


def bundle(db: Session, primary_anomaly_id: int) -> dict[str, Any] | None:
    items = db.scalars(select(AIItem).where(AIItem.parent_type == "anomaly", AIItem.parent_id == primary_anomaly_id,
                                            AIItem.status != "superseded").order_by(AIItem.id)).all()
    insight = next((i for i in items if i.item_type == "insight"), None)
    if not insight:
        return None
    c = insight.content_json or {}
    recs = sorted([i for i in items if i.item_type == "recommendation"], key=lambda r: -(r.priority_score or 0))
    return {"anomaly_id": primary_anomaly_id, "insight": {**_item_dict(insight), "output": c.get("output")},
            "recommendations": [_item_dict(r) for r in recs], "facts": c.get("facts", []), "kb_sources": c.get("kb_sources", []),
            "meta": c.get("meta", {}), "impact": c.get("impact"), "context": c.get("context")}


def supersede_for_anomalies(db: Session, anomaly_ids: list[int], reason: str) -> int:
    """Called before anomalies are re-detected: keep history, but take old items out of the active set."""
    if not anomaly_ids:
        return 0
    res = db.execute(update(AIItem).where(AIItem.parent_type == "anomaly", AIItem.parent_id.in_(anomaly_ids),
                                          AIItem.status != "superseded").values(status="superseded"))
    return res.rowcount or 0
