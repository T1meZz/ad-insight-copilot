from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.gateway import generate
from app.ai.llm import LLMRequest
from app.db.models import LLMCall
from app.db.session import get_db

router = APIRouter(prefix="/llm", tags=["llm"])

PING_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}},
    "required": ["ok", "message"],
    "additionalProperties": False,
}


@router.post("/test")
def test_connection(db: Session = Depends(get_db)):
    """One tiny structured call to check that the configured provider works. Costs a few tokens on real providers."""
    req = LLMRequest(
        prompt_name="connection_test", prompt_version="v1",
        system="You are a connectivity check. Reply with JSON only.",
        user='Return {"ok": true, "message": "<one short sentence confirming you can answer>"}.',
        schema=PING_SCHEMA, max_tokens=200,
    )
    r = generate(db, req)
    return {"ok": r.ok, "provider": r.provider, "model": r.model, "served_by": r.served_by, "is_mock": r.is_mock,
            "latency_ms": r.latency_ms, "message": (r.data or {}).get("message"), "error_kind": r.error_kind, "error": r.error}


@router.get("/calls")
def recent_calls(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.scalars(select(LLMCall).order_by(LLMCall.id.desc()).limit(limit)).all()
    return [{"id": r.id, "created_at": r.created_at, "provider": r.provider, "model": r.model, "prompt_name": r.prompt_name,
             "prompt_version": r.prompt_version, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
             "latency_ms": r.latency_ms, "status": r.status, "error": r.error} for r in rows]
