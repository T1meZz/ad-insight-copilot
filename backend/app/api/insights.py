from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import review
from app.ai.insights import InsightError, bundle, generate_insight, incident_of
from app.db.models import AIItem, Anomaly
from app.db.session import get_db

router = APIRouter(tags=["insights"])


class GenerateIn(BaseModel):
    anomaly_id: int
    reviewer: str = "local-user"


class ReviewIn(BaseModel):
    action: Literal["approve", "reject", "edit", "reopen", "rescore"]
    text: str | None = Field(default=None, max_length=8000)
    comment: str | None = Field(default=None, max_length=2000)
    reviewer: str = Field(default="local-user", max_length=100)
    confidence: int | None = None
    effort: int | None = None


def _primary_id(db: Session, anomaly_id: int) -> int:
    a = db.get(Anomaly, anomaly_id)
    if not a:
        raise HTTPException(404, detail="Anomaly not found")
    return incident_of(db, a)[0].id


@router.post("/insights/generate")
def generate(body: GenerateIn, db: Session = Depends(get_db)):
    try:
        return generate_insight(db, body.anomaly_id, reviewer=body.reviewer)
    except InsightError as e:
        if str(e) == "Anomaly not found":
            raise HTTPException(404, detail=str(e)) from e
        raise HTTPException(502, detail={"message": str(e), **e.details}) from e


@router.get("/insights")
def get_insight(anomaly_id: int, db: Session = Depends(get_db)):
    """Latest active insight for the anomaly's incident, or null if none was generated yet."""
    return bundle(db, _primary_id(db, anomaly_id))


@router.get("/insights/status")
def insight_status(dataset_id: int, db: Session = Depends(get_db)):
    """Which incidents have an active insight, and review progress, for list badges."""
    items = db.scalars(select(AIItem).where(AIItem.parent_type == "anomaly", AIItem.status != "superseded")).all()
    out: dict[int, dict] = {}
    for it in items:
        if (it.content_json or {}).get("dataset_id") not in (dataset_id, None):
            continue
        s = out.setdefault(it.parent_id, {"has_insight": False, "total": 0, "approved": 0, "rejected": 0, "failed_validation": 0})
        s["has_insight"] |= it.item_type == "insight"
        s["total"] += 1
        s["approved"] += it.status == "approved"
        s["rejected"] += it.status == "rejected"
        s["failed_validation"] += not (it.validation or {}).get("passed", False)
    return {str(k): v for k, v in out.items() if v["has_insight"]}


@router.get("/recommendations")
def list_recommendations(dataset_id: int, status: str | None = None, db: Session = Depends(get_db)):
    """Active recommendations across all incidents, highest priority first."""
    recs = db.scalars(select(AIItem).where(AIItem.item_type == "recommendation", AIItem.status != "superseded")).all()
    recs = [r for r in recs if (r.content_json or {}).get("dataset_id") == dataset_id and (not status or r.status == status)]
    anomalies = {a.id: a for a in db.scalars(select(Anomaly).where(Anomaly.id.in_({r.parent_id for r in recs}))).all()} if recs else {}
    out = []
    for r in sorted(recs, key=lambda x: -(x.priority_score or 0)):
        a = anomalies.get(r.parent_id)
        out.append({"id": r.id, "anomaly_id": r.parent_id, "campaign_id": a.scope_id if a else None,
                    "campaign_name": (a.details or {}).get("campaign_name") if a else None,
                    "metric_label": (a.details or {}).get("metric_label") if a else None, "status": r.status,
                    "text": review.current_text(r), "priority_score": r.priority_score, "impact": r.impact,
                    "confidence": r.confidence, "effort": r.effort, "category": (r.content_json or {}).get("category"),
                    "validation_passed": (r.validation or {}).get("passed", False)})
    return out


@router.patch("/ai-items/{item_id}")
def review_item(item_id: int, body: ReviewIn, db: Session = Depends(get_db)):
    item = db.get(AIItem, item_id)
    if not item:
        raise HTTPException(404, detail="Item not found")
    try:
        review.apply_action(db, item, body.action, text=body.text, reviewer=body.reviewer, comment=body.comment,
                            confidence=body.confidence, effort=body.effort)
    except review.ReviewError as e:
        raise HTTPException(e.status_code, detail=str(e)) from e
    if item.parent_type == "report":
        from app.ai import report as rp
        from app.db.models import Report

        rp.on_section_changed(db, item.parent_id)
        return rp.bundle(db, db.get(Report, item.parent_id))
    return bundle(db, item.parent_id)


@router.get("/ai-items/{item_id}/history")
def item_history(item_id: int, db: Session = Depends(get_db)):
    if not db.get(AIItem, item_id):
        raise HTTPException(404, detail="Item not found")
    return review.history(db, item_id)
