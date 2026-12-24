"""Public demo: visitors are separated, risky actions are refused, nothing changes when the mode is off."""
import json
import sqlite3
import time
import tracemalloc
from pathlib import Path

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
    for p in ("/api/kb/documents", "/api/eval/runs", "/api/v2/benchmark/run", "/api/v2/campaigns/1/schedule"):
        assert c.request("PUT" if p.endswith("schedule") else "POST", p).status_code == 403
    assert c.post("/api/kb/search", json={"query": "ctr"}).status_code == 200
    assert c.post("/api/v2/campaigns", content=b"x" * (pd.MAX_BODY + 1)).status_code == 413
    assert c.post("/api/v2/campaigns", content=iter([b"{}"])).status_code == 413          # length not stated


SAMPLE = (Path(__file__).resolve().parents[2] / "frontend/public/sample-campaign.csv").read_bytes()


def imported(c, content=SAMPLE, name="s.csv", **mapping):
    f = {"file": (name, content)}
    p = c.post("/api/v2/mapping/preview", files=f, data={"profile_key": "ecommerce"})
    if p.status_code != 200:
        return p
    m = json.dumps({**p.json()["suggested"], **mapping})
    return c.post("/api/v2/mapping/import", files=f, data={"profile_key": "ecommerce", "name": "My file", "mapping": m, "confirmed": "true"})


def test_upload_gives_a_private_first_analysis(demo):
    a, b = visitor(demo), visitor(demo)
    ds = a.post("/api/datasets/upload", files={"file": ("s.csv", SAMPLE)})
    assert ds.status_code == 201 and ds.json()["row_count"] == 180
    assert any(x["metric"] == "cvr" for x in a.get(f"/api/anomalies?dataset_id={ds.json()['id']}").json()["anomalies"])
    cid = imported(a).json()["campaign_id"]
    r = a.post(f"/api/v2/campaigns/{cid}/rounds", json={}).json()["id"]
    inc = a.post(f"/api/v2/rounds/{r}/analyze").json()["analysis"]["incidents"][0]
    assert (inc["root_metric"], inc["segment"]["value"], inc["onset"]) == ("atc_rate", "mobile", "2026-09-29")       # the hidden problem of the sample
    assert a.post(f"/api/v2/rounds/{r}/propose").json()["strategies"][0]["action_type"] == "landing_page_fix"
    assert "My file" not in names(b) and all(d["id"] != ds.json()["id"] or d["name"] != "s" for d in b.get("/api/datasets").json())
    a.post("/api/demo/reset")
    assert "My file" not in names(a)


@pytest.mark.parametrize("name,content,why", [
    ("wide.csv", ",".join(f"c{i}" for i in range(150_000)).encode() + b"\n1" * 100_000, "columns"),
    ("wide-row.csv", b"a,b\n" + b"," * 1_500_000, "header"),
    ("quoted.csv", b'"' + b"a," * 900_000, ""),
    ("keys.json", json.dumps([{f"k{i}": 1} for i in range(19_000)]).encode(), "columns"),
    ("deep.json", b'{"a":' * 100_000 + b"1" + b"}" * 100_000, ""),
    ("rows.csv", b"date,impressions,spend\n" + b"2026-01-01,1,1\n" * 20_001, "rows"),
    ("book.xlsx", b"PK", "CSV"), ("years.csv", b"date,impressions,spend\n1990-01-01,1,1\n2026-01-01,1,1\n", "days"),
    ("not-text.csv", bytes(range(256)) * 50, ""), ("empty.csv", b"", "empty")])
def test_hostile_files_are_refused_quickly(demo, name, content, why):
    c = visitor(demo)
    t = time.monotonic()
    tracemalloc.start()
    r = imported(c, content, name)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert r.status_code == 422 and why in r.text, r.text[:200]
    assert peak < 120e6 and time.monotonic() - t < 15


def test_upload_limits(demo, monkeypatch):
    c = visitor(demo)
    big = c.post("/api/datasets/preview", files={"file": ("a.csv", b"x" * (2 * 1024 * 1024 + 70_000))})
    assert big.status_code == 413 and "2 MB" in big.text
    many = "date,campaign_id,impressions,clicks,spend,conversions\n" + "\n".join(f"2026-01-01,C{i},9,1,1,0" for i in range(51))
    assert "campaigns" in c.post("/api/datasets/upload", files={"file": ("m.csv", many.encode())}).text
    st = c.get("/api/demo/status").json()["upload"]
    assert st == {"max_mb": 2, "max_rows": 20000, "excel": False}
    monkeypatch.setattr(pd, "MAX_UPLOADS_PER_HOUR", 1)
    assert c.post("/api/datasets/preview", files={"file": ("s.csv", SAMPLE)}).status_code == 429


def test_uploaded_names_are_not_html(demo):
    c = visitor(demo)
    evil = SAMPLE.replace(b"Synthetic sample - Garden Tools", b"<img src=x onerror=alert(1)>")
    ds = c.post("/api/datasets/upload", files={"file": ("e.csv", evil)}).json()
    rep = c.post("/api/reports", json={"dataset_id": ds["id"], "client_name": "<script>x</script>", "campaign_ids": [], "start": "2026-09-20", "end": "2026-10-10", "tone": "executive"})
    assert rep.status_code == 201, rep.text[:200]
    page = c.get(f"/api/reports/{rep.json()['id']}/export?format=html").text
    assert "<img src=x" not in page and "<script>" not in page and "&lt;img" in page


def test_idle_files_go_even_without_visitors(demo):
    c = visitor(demo)
    imported(c)
    box = demo.middleware_stack
    while not isinstance(box, pd.SandboxMiddleware):
        box = box.app
    sb = box.sandboxes
    assert list(sb.dir.glob("*.db"))
    for b in sb.boxes.values():
        b.used -= 99999
    TestClient(demo).get("/api/health")
    assert not list(sb.dir.glob("*"))


def test_mapping_errors_reach_the_page(client):
    r = imported(client, impressions="clicks")
    assert r.status_code == 422 and "already mapped" in str(r.json()["detail"]["details"]["mapping_errors"])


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


