"""Human-in-the-loop review: a small state machine over AI items, with an audit log.

draft --approve--> approved          (only if the current text passes validation)
draft --reject---> rejected
draft --edit-----> draft             (edited text is re-validated against the same facts)
approved/rejected --reopen--> draft
recommendation --rescore--> same status, new confidence/effort -> new priority
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.facts import FactPack
from app.ai.insights import priority_score
from app.ai.validator import validate_text
from app.db.models import AIItem, ReviewLog

ACTIONS = ("approve", "reject", "edit", "reopen", "rescore")


class ReviewError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def _facts_for(db: Session, item: AIItem) -> FactPack:
    if item.parent_type == "report":
        from app.db.models import Report

        rep = db.get(Report, item.parent_id)
        return FactPack.from_list(((rep.metrics_snapshot or {}) if rep else {}).get("facts", []))
    insight = db.scalars(select(AIItem).where(AIItem.parent_type == item.parent_type, AIItem.parent_id == item.parent_id,
                                              AIItem.item_type == "insight").order_by(AIItem.id.desc())).first()
    return FactPack.from_list(((insight.content_json or {}) if insight else {}).get("facts", []))


def current_text(item: AIItem) -> str:
    return item.edited_text if item.edited_text is not None else (item.rendered_text or "")


def apply_action(db: Session, item: AIItem, action: str, *, text: str | None = None, reviewer: str = "local-user",
                 comment: str | None = None, confidence: int | None = None, effort: int | None = None) -> AIItem:
    if action not in ACTIONS:
        raise ReviewError(f"Unknown action '{action}'", 422)
    if item.status == "superseded":
        raise ReviewError("This item was replaced by a newer generation and can no longer be reviewed.")
    before = current_text(item)
    after = before

    if action == "edit":
        if not text or not text.strip():
            raise ReviewError("Edited text cannot be empty.", 422)
        item.edited_text = text.strip()
        item.validation = {**validate_text(item.edited_text, _facts_for(db, item)),
                           "original_validation": (item.validation or {}).get("original_validation", item.validation)}
        item.status = "draft"
        after = item.edited_text
    elif action == "approve":
        if item.status not in ("draft", "in_review"):
            raise ReviewError(f"Only draft items can be approved (current status: {item.status}).")
        v = item.validation or {}
        if not v.get("passed", False):
            raise ReviewError("This text failed validation (numbers or references that don't match the facts). Edit it before approving.")
        item.status = "approved"
    elif action == "reject":
        if item.status not in ("draft", "in_review"):
            raise ReviewError(f"Only draft items can be rejected (current status: {item.status}).")
        item.status = "rejected"
    elif action == "reopen":
        if item.status not in ("approved", "rejected"):
            raise ReviewError(f"Only approved or rejected items can be reopened (current status: {item.status}).")
        item.status = "draft"
    elif action == "rescore":
        if item.item_type != "recommendation":
            raise ReviewError("Only recommendations have confidence and effort.", 422)
        for name, v in (("confidence", confidence), ("effort", effort)):
            if v is not None and v not in (1, 2, 3):
                raise ReviewError(f"{name} must be 1, 2 or 3.", 422)
        old = f"confidence={item.confidence}, effort={item.effort}, priority={item.priority_score}"
        item.confidence = confidence or item.confidence
        item.effort = effort or item.effort
        item.priority_score = priority_score(item.impact or 0.0, item.confidence, item.effort)
        comment = (comment + " | " if comment else "") + f"{old} -> confidence={item.confidence}, effort={item.effort}, priority={item.priority_score}"

    db.add(ReviewLog(ai_item_id=item.id, action=action, reviewer=reviewer or "local-user",
                     before_text=before if action == "edit" else None, after_text=after if action == "edit" else None, comment=comment))
    db.commit()
    db.refresh(item)
    return item


def history(db: Session, item_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(select(ReviewLog).where(ReviewLog.ai_item_id == item_id).order_by(ReviewLog.id)).all()
    return [{"id": r.id, "action": r.action, "reviewer": r.reviewer, "comment": r.comment, "before_text": r.before_text,
             "after_text": r.after_text, "created_at": r.created_at} for r in rows]
