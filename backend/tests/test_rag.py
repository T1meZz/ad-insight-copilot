"""Knowledge base: parsing, chunking, sync, search, quotas, API. Uses the hash embedder (no download)."""
import re
import shutil

import pytest
from sqlalchemy import create_engine, text

from app.ai import rag
from app.db.models import KBDocument
from app.db.session import SessionLocal, init_db

REAL_PLATFORMS = ["tiktok", "facebook", "instagram", "google", "youtube", "meta ", "snapchat", "pinterest", "linkedin", "amazon"]


def test_parse_front_matter():
    meta, body = rag.parse_markdown("---\ntitle: T\ndoc_type: strategy\ntags: [a, b]\n---\n# T\n\nBody")
    assert meta == {"title": "T", "doc_type": "strategy", "tags": ["a", "b"]} and body.startswith("# T")
    assert rag.parse_markdown("no front matter") == ({}, "no front matter")


def test_chunking_by_section_with_prefix_and_split():
    long = " ".join(f"w{i}" for i in range(500))
    chunks = rag.chunk_markdown(f"# Doc\n\nIntro text\n\n## Alpha\nfirst\n\n## Beta\n{long}", "Doc")
    assert chunks[0].text.startswith("Doc\nIntro") and chunks[0].section is None
    assert chunks[1].text.startswith("Doc — Alpha\n")
    beta = [c for c in chunks if c.section == "Beta"]
    assert len(beta) == 3  # 500 words, 220 per chunk, 30 overlap
    assert beta[0].text.split()[-1] == "w219" and beta[1].text.split("\n", 1)[1].split()[0] == "w190"


def test_builtin_documents_are_labelled(client):
    with SessionLocal() as db:
        docs = db.query(KBDocument).filter_by(source="builtin").all()
    assert len(docs) == 18
    for d in docs:
        if d.file_name.startswith("case_"):
            assert d.is_fictional and d.doc_type == "case_study" and "Fictional." in d.content
        else:
            assert not d.is_fictional
        low = d.content.lower()
        for name in REAL_PLATFORMS:
            assert name not in low, (d.file_name, name)
    assert {d.doc_type for d in docs} == {"metric_definition", "strategy", "case_study"}


def test_sync_is_idempotent_and_index_consistent(client):
    with SessionLocal() as db:
        s = rag.sync_builtin(db)
        assert s["unchanged"] == 18 and s["added"] == s["updated"] == s["removed"] == 0
        total = sum(d.chunk_count for d in db.query(KBDocument).all())
    assert rag.get_collection().count() == total


def test_sync_add_update_remove_and_rebuild(client, tmp_path):
    for f in rag.KB_DIR.glob("*.md"):
        shutil.copy(f, tmp_path / f.name)
    try:
        with SessionLocal() as db:
            p = tmp_path / "play_budget_pacing.md"
            p.write_text(p.read_text() + "\n## Extra\nA brand new section about pacing alerts.\n")
            (tmp_path / "case_budget_cap_overspend.md").unlink()
            (tmp_path / "custom_new.md").write_text("---\ntitle: New doc\ndoc_type: strategy\n---\n# New doc\n\n## S\nhello world\n")
            s = rag.sync_builtin(db, tmp_path)
            assert (s["added"], s["updated"], s["removed"], s["unchanged"]) == (1, 1, 1, 16)
            # wipe vectors -> next sync rebuilds everything
            coll = rag.get_collection()
            coll.delete(ids=coll.get()["ids"])
            s = rag.sync_builtin(db, tmp_path)
            assert s["updated"] == 18
    finally:
        with SessionLocal() as db:
            rag.sync_builtin(db)  # restore the real built-in set for other tests


def test_search_and_filters(client):
    hits = rag.search("conversion tracking tag zero conversions", k=5)
    assert hits and all(-1.0 <= h.score <= 1.0 for h in hits)
    assert hits == sorted(hits, key=lambda h: -h.score)
    only_cases = rag.search("tracking", k=5, doc_types=["case_study"])
    assert only_cases and all(h.doc_type == "case_study" and h.is_fictional for h in only_cases)
    assert rag.search("   ") == []


def test_retrieve_with_quota(client):
    hits = rag.retrieve_with_quota("CTR click-through rate decreased creative", k=5, quotas={"metric_definition": 1, "strategy": 2, "case_study": 1})
    types = [h.doc_type for h in hits]
    assert types.count("metric_definition") <= 1 and types.count("strategy") <= 2 and types.count("case_study") <= 1
    assert len({h.document_id for h in hits}) == len(hits)  # one chunk per document


def test_build_anomaly_query_uses_only_computed_fields():
    a = {"metric": "cvr", "direction": "down", "anomaly_type": "level_shift",
         "contributions": {"device": {"top_segment": "mobile", "concentrated": True}, "ad_group": {"top_segment": "x", "concentrated": False}}}
    q = rag.build_anomaly_query(a, [{"metric": "cpa", "direction": "up"}])
    assert q == "CVR conversion rate decreased; sustained change; CPA cost per acquisition increased; concentrated in device mobile"
    assert rag.build_anomaly_query({**a, "contributions": {}}).endswith("broad-based across segments")


# ---------------------------------------------------------------- API
def test_kb_api_list_get_status(client):
    docs = client.get("/api/kb/documents").json()
    assert len(docs) >= 18
    cases = client.get("/api/kb/documents", params={"doc_type": "case_study"}).json()
    assert len(cases) == 5 and all(d["is_fictional"] for d in cases)
    one = client.get(f"/api/kb/documents/{cases[0]['id']}").json()
    assert "Fictional." in one["content"]
    st = client.get("/api/kb/status").json()
    assert st["available"] and st["embedding_model"] == "hash-bow-512" and st["indexed_chunks"] == st["chunks"]
    assert client.get("/api/kb/documents/999999").status_code == 404


def test_kb_api_upload_search_delete(client):
    md = "# Pacing alerts\n\n## How\nSet an alert when the zebra-unicorn budget exceeds plan."
    r = client.post("/api/kb/documents", files={"file": ("alerts.md", md)}, data={"doc_type": "custom"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["source"] == "upload" and doc["chunk_count"] == 1 and doc["title"] == "alerts"
    hits = client.post("/api/kb/search", json={"query": "zebra-unicorn budget", "k": 3}).json()["hits"]
    assert hits[0]["document_id"] == doc["id"]
    assert client.delete(f"/api/kb/documents/{doc['id']}").status_code == 204
    hits = client.post("/api/kb/search", json={"query": "zebra-unicorn budget", "k": 3}).json()["hits"]
    assert all(h["document_id"] != doc["id"] for h in hits)


def test_kb_api_validation(client):
    builtin = client.get("/api/kb/documents").json()[0]
    assert client.delete(f"/api/kb/documents/{builtin['id']}").status_code == 403
    assert client.post("/api/kb/documents", files={"file": ("x.pdf", b"%PDF")}).status_code == 422
    assert client.post("/api/kb/documents", files={"file": ("x.md", b"   ")}).status_code == 422
    assert client.post("/api/kb/documents", files={"file": ("x.md", b"\xff\xfe\x00bad")}).status_code == 422
    assert client.post("/api/kb/documents", files={"file": ("x.md", b"hi")}, data={"doc_type": "nope"}).status_code == 422
    assert client.post("/api/kb/search", json={"query": ""}).status_code == 422


def test_additive_migration_adds_nullable_columns(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:  # a kb_documents table from an older version, without tags/content/content_hash
        c.execute(text("CREATE TABLE kb_documents (id INTEGER PRIMARY KEY, title VARCHAR(255), doc_type VARCHAR(30), "
                       "source VARCHAR(20), is_fictional BOOLEAN, file_name VARCHAR(255), chunk_count INTEGER, created_at DATETIME)"))
        c.execute(text("INSERT INTO kb_documents (title) VALUES ('kept')"))
    init_db(eng)
    with eng.connect() as c:
        cols = {r[1] for r in c.execute(text("PRAGMA table_info(kb_documents)"))}
        assert {"tags", "content", "content_hash"} <= cols
        assert c.execute(text("SELECT title FROM kb_documents")).scalar() == "kept"
