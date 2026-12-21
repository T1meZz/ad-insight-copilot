"""Public demo: visitors are separated, risky actions are refused, nothing changes when the mode is off."""
import sqlite3
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import public_demo as pd
from app.config import Settings, get_settings
from app.db.session import engine
from app.main import create_app


@pytest.fixture()
def demo(tmp_path, monkeypatch, client):      # `client` prepares the default database
    tpl = tmp_path / "template.db"
    con = sqlite3.connect(engine.url.database)
    con.execute("VACUUM INTO ?", (str(tpl),))
    con.close()
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root>")
    (dist / "favicon.svg").write_text("<svg/>")
    (dist / "assets" / "a.js").write_text("1")
    (tmp_path / "secret.txt").write_text("secret")
    for k, v in dict(PUBLIC_DEMO="true", DEMO_TEMPLATE_DB=tpl, DEMO_SANDBOX_DIR=tmp_path / "boxes", DEMO_MAX_VISITORS="2", FRONTEND_DIST=dist).items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()
    app = create_app()
    yield app
    get_settings.cache_clear()


def visitor(app):
    c = TestClient(app)
    assert c.get("/optimize").status_code == 200
    return c


def names(c):
    return {x["name"] for x in c.get("/api/v2/campaigns").json()}


def test_visitors_are_separate_and_can_reset(demo):
    a, b = visitor(demo), visitor(demo)
    before = names(a)
    assert a.post("/api/v2/campaigns", json={"name": "Mine only", "profile_key": "ecommerce"}).status_code == 201
    assert "Mine only" in names(a) and "Mine only" not in names(b)
    with engine.connect() as con:
        assert not con.exec_driver_sql("select 1 from v2_campaigns where name='Mine only'").all()     # the shared database is untouched
    assert a.post("/api/demo/reset").status_code == 200 and names(a) == before


def test_cookie_rules(demo):
    c = TestClient(demo)
    assert c.get("/api/v2/campaigns").status_code == 403 and c.get("/api/health").status_code == 200
    r = c.get("/", headers={"x-forwarded-proto": "https"})
    k = r.headers["set-cookie"]
    assert "HttpOnly" in k and "SameSite=Lax" in k and "Secure" in k and r.headers["cache-control"] == "no-store"
    bad = TestClient(demo, cookies={pd.COOKIE: "../../etc/passwd"})
    assert bad.get("/api/v2/campaigns").status_code == 403


def test_refused_actions_match_real_routes(demo):
    routes = [(m, r.path) for r in demo.router.routes for m in getattr(r, "methods", []) or []]
    if not any(p.startswith("/api/") for _, p in routes):       # newer FastAPI keeps included routers nested
        routes = [(m.upper(), p) for p, ms in FastAPI.openapi(demo)["paths"].items() for m in ms]
    writes = [p.replace("{cid}", "1") for m, p in routes if m in pd.WRITES]
    for rx, _ in pd.BLOCKED:
        assert any(rx.search(p) for p in writes), rx.pattern
    c = visitor(demo)
    for p in ("/api/datasets/upload", "/api/v2/mapping/import", "/api/kb/documents", "/api/eval/runs", "/api/v2/benchmark/run", "/api/v2/campaigns/1/schedule"):
        assert c.request("PUT" if p.endswith("schedule") else "POST", p).status_code == 403
    assert c.post("/api/kb/search", json={"query": "ctr"}).status_code == 200
    assert c.post("/api/v2/campaigns", content=b"x" * (pd.MAX_BODY + 1)).status_code == 413
    assert c.post("/api/v2/campaigns", content=iter([b"{}"])).status_code == 413          # length not stated


def test_limits_and_expiry(demo, monkeypatch):
    box = pd.Sandboxes(get_settings())
    a, b = (box.enter(x * 32) for x in "ab")
    with pytest.raises(pd.Busy):
        box.enter("c" * 32)                       # both copies are in use
    box.leave(a)
    box.leave(b)
    box.enter("c" * 32)
    assert set(box.boxes) == {"b" * 32, "c" * 32} and not list(box.dir.glob("a*"))          # longest idle made room
    box.boxes["b" * 32].used = time.monotonic() - 99999
    box.leave(box.enter("c" * 32))
    assert "b" * 32 not in box.boxes
    monkeypatch.setattr(pd, "MAX_PER_MINUTE", 3)
    c = visitor(demo)
    assert [c.get("/api/v2/profiles").status_code for _ in range(4)] == [200, 200, 200, 429]
    monkeypatch.setattr(pd, "MAX_PER_MINUTE", 99)
    monkeypatch.setattr(pd, "MAX_DB", 1)
    assert c.post("/api/v2/campaigns", json={"name": "x", "profile_key": "ecommerce"}).status_code == 409


def test_frontend_files_and_headers(demo):
    c = visitor(demo)
    assert c.get("/assets/a.js").text == "1" and c.get("/favicon.svg").text == "<svg/>"
    for p in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"):
        assert "secret" not in c.get(p).text
    assert c.get("/api/nothing").status_code == 404 and "id=root" in c.get("/openapi.json").text
    assert "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]


def test_unsafe_settings_stop_the_server(tmp_path):
    t = tmp_path / "t.db"
    t.touch()
    with pytest.raises(ValidationError, match="mock"):
        Settings(public_demo=True, demo_template_db=t, llm_provider="anthropic")
    with pytest.raises(ValidationError, match="mock"):
        Settings(public_demo=True, demo_template_db=t, llm_api_key="x")
    with pytest.raises(ValidationError, match="DEMO_TEMPLATE_DB"):
        Settings(public_demo=True)


def test_few_worker_threads(demo):
    from anyio import to_thread

    c = visitor(demo)
    with c:
        c.get("/api/health")
        assert c.portal.call(lambda: to_thread.current_default_thread_limiter().total_tokens) == pd.WORKERS


def test_normal_mode_is_unchanged(client):
    assert client.get("/api/demo/status").json()["public_demo"] is False
    r = client.get("/api/v2/campaigns")
    assert r.status_code == 200 and "content-security-policy" not in r.headers


