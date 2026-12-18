from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db

router = APIRouter(tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "app": settings.app_name, "version": settings.app_version, "database": "ok"}


@router.get("/settings/llm")
def llm_settings(settings: Settings = Depends(get_settings)) -> dict:
    """Public view of LLM config. Never includes the API key."""
    return {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "base_url": settings.llm_base_url,
        "is_mock": settings.llm_is_mock,
        "configured": settings.llm_configured,
        "api_key_set": bool(settings.llm_api_key),
    }
