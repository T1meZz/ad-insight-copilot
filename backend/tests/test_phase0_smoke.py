"""Phase 0 smoke tests: app boots, DB schema is created, config never leaks secrets."""
from datetime import date

from sqlalchemy import inspect

from app.db import models
from app.db.session import SessionLocal, engine

EXPECTED_TABLES = {
    "datasets", "ad_records", "anomalies", "llm_calls", "reports", "ai_items",
    "review_logs", "kb_documents", "kb_chunks", "eval_cases", "eval_runs", "eval_results",
}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


def test_all_tables_created(client):
    tables = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES <= tables


def test_llm_settings_never_exposes_key(client, monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-should-not-leak")
    try:
        r = client.get("/api/settings/llm")
        assert r.status_code == 200
        assert "sk-test-should-not-leak" not in r.text
        assert r.json()["api_key_set"] is True
        assert r.json()["is_mock"] is False
    finally:
        get_settings.cache_clear()


def test_default_llm_is_mock(client):
    body = client.get("/api/settings/llm").json()
    assert body["provider"] == "mock"
    assert body["is_mock"] is True


def test_dataset_cascade_delete(client):
    with SessionLocal() as db:
        ds = models.Dataset(name="t", source_type="synthetic", is_synthetic=True)
        ds.records.append(models.AdRecord(
            date=date(2026, 1, 1), campaign_id="C01", campaign_name="Test",
            impressions=100, clicks=5, conversions=1, spend=10.0, revenue=30.0,
        ))
        db.add(ds)
        db.commit()
        ds_id = ds.id
        db.delete(ds)
        db.commit()
        assert db.query(models.AdRecord).filter_by(dataset_id=ds_id).count() == 0


def test_openapi_available(client):
    assert client.get("/openapi.json").status_code == 200
