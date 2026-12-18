"""Phase 6: report snapshot (AC-09), narrative validation, review gating and export (AC-10)."""
import copy
import json
import re

import pandas as pd
import pytest

from app.ai import report as rp
from app.ai.llm import LLMRequest, LLMResponse
from app.ai.llm.mock import MockProvider
from app.core import demo_data as dd
from app.db.models import AIItem, Anomaly
from app.db.session import SessionLocal

PERIOD = {"start": "2026-03-04", "end": "2026-03-31"}


@pytest.fixture()
def demo(client):
    ds = client.post("/api/datasets/demo").json()["dataset"]
    client.get("/api/anomalies", params={"dataset_id": ds["id"]})
    with SessionLocal() as db:
        prim = {a.scope_id: a.id for a in db.query(Anomaly).filter_by(dataset_id=ds["id"]).all() if (a.details or {}).get("is_primary")}
    return ds["id"], prim


def make(client, ds_id, campaigns=("C03", "C04"), **kw):
    r = client.post("/api/reports", json={"dataset_id": ds_id, "client_name": "Lumelle Skincare", "campaign_ids": list(campaigns), **PERIOD, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def ai_items(b):
    return [s["item"] for s in b["sections"] if s["kind"] == "ai"]


class Scripted:
    name, model = "scripted", "scripted-1"

    def __init__(self, *outs):
        self.outs, self.reqs = list(outs), []

    def complete(self, r):
        self.reqs.append(r)
        o = self.outs.pop(0)
        return LLMResponse(text=json.dumps(o), provider=self.name, model=self.model)


# ---------------------------------------------------------------- AC-09: numbers
def test_key_metrics_match_independent_computation(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    raw = pd.read_csv(dd.DEMO_CSV, parse_dates=["date"])
    sub = raw[(raw.date >= PERIOD["start"]) & (raw.date <= PERIOD["end"]) & raw.campaign_id.isin(["C03", "C04"])]
    exp = {"Spend": f"${sub.spend.sum():,.0f}", "Conversions": f"{sub.conversions.sum():,.0f}",
           "CPA": f"${sub.spend.sum() / sub.conversions.sum():,.2f}", "ROAS": f"{sub.revenue.sum() / sub.spend.sum():.2f}x",
           "CTR": f"{sub.clicks.sum() / sub.impressions.sum() * 100:.2f}%"}
    table = next(s for s in b["sections"] if s["key"] == "key_metrics")["markdown"]
    for label, value in exp.items():
        row = next(line for line in table.splitlines() if line.startswith(f"| {label} |"))
        assert row.split("|")[2].strip() == value, (label, row)


def test_narrative_numbers_all_come_from_facts(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    displays = {f["display"] for f in b["facts"]}
    for it in ai_items(b):
        assert it["validation"]["passed"], it
        assert "{{" not in it["text"]
        text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", it["text"])  # dates are not business values
        for tok in re.findall(r"[$+-]?\d[\d,]*\.?\d*[%x]?", text):
            if re.fullmatch(r"\d{1,2}", tok) or re.fullmatch(r"\d{4}-?\d*", tok) or tok.startswith("-") and tok[1:].isdigit():
                continue
            assert any(tok in d or d in tok for d in displays), tok


def test_campaign_table_and_snapshot_consistent(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    table = next(s for s in b["sections"] if s["key"] == "campaign_table")["markdown"]
    assert "Lumelle Skincare - Brand Video" in table and "Lumelle Skincare - Serum Launch Feed" in table
    assert "Fernbrook" not in table  # only selected campaigns
    shares = [int(x) for x in re.findall(r"\| (\d+)% \|", table)]
    assert sum(shares) in (99, 100, 101)


# ---------------------------------------------------------------- reviewed content flows in
def test_only_approved_recommendations_and_reviewed_causes_appear(client, demo):
    ds_id, prim = demo
    g = client.post("/api/insights/generate", json={"anomaly_id": prim["C03"]}).json()
    rec_ok, rec_other = g["recommendations"][0], g["recommendations"][1]
    client.patch(f"/api/ai-items/{rec_ok['id']}", json={"action": "approve"})
    b = make(client, ds_id)
    recs = next(s for s in b["sections"] if s["key"] == "recommendations")["markdown"]
    assert rec_ok["text"].splitlines()[0] in recs and rec_other["text"].splitlines()[0] not in recs
    issues = next(s for s in b["sections"] if s["key"] == "issues")["item"]["text"]
    assert "being investigated" in issues  # insight itself not approved yet
    client.patch(f"/api/ai-items/{g['insight']['id']}", json={"action": "approve"})
    b2 = client.post(f"/api/reports/{b['id']}/regenerate").json()
    issues2 = next(s for s in b2["sections"] if s["key"] == "issues")["item"]["text"]
    assert "review points to: site or landing-page problem affecting mobile" in issues2
    assert b2["version"] == 2


def test_no_recommendations_message(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id, campaigns=("C01",))
    assert "No recommendations have been approved" in next(s for s in b["sections"] if s["key"] == "recommendations")["markdown"]
    assert b["anomaly_count"] == 0
    assert "No issues were detected" in next(s for s in b["sections"] if s["key"] == "issues")["item"]["text"]


# ---------------------------------------------------------------- AC-10: review gating & export
def test_finalize_requires_all_sections_approved_and_export_watermark(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    rid = b["id"]
    assert b["status"] == "draft" and b["readiness"] == {"approved": 0, "total": 4, "ready": False, "blocked_by_validation": 0}
    r = client.post(f"/api/reports/{rid}/finalize")
    assert r.status_code == 409 and "0/4" in r.json()["detail"]
    md = client.get(f"/api/reports/{rid}/export", params={"format": "md"})
    assert md.headers["content-disposition"].endswith('-draft.md"') and md.text.startswith("> **DRAFT")
    html = client.get(f"/api/reports/{rid}/export", params={"format": "html"}).text
    assert '<div class="watermark">DRAFT</div>' in html and "<table>" in html
    for it in ai_items(b)[:3]:
        client.patch(f"/api/ai-items/{it['id']}", json={"action": "approve"})
    assert client.post(f"/api/reports/{rid}/finalize").status_code == 409
    last = ai_items(b)[3]
    out = client.patch(f"/api/ai-items/{last['id']}", json={"action": "approve"}).json()
    assert out["readiness"]["ready"] is True  # PATCH returns the report bundle for report sections
    fin = client.post(f"/api/reports/{rid}/finalize").json()
    assert fin["status"] == "final" and fin["finalized_at"]
    md = client.get(f"/api/reports/{rid}/export", params={"format": "md"})
    assert "DRAFT" not in md.text and md.headers["content-disposition"].endswith('-final.md"')
    assert "watermark" not in client.get(f"/api/reports/{rid}/export", params={"format": "html"}).text.split("<body>")[1].split("<h1")[0]
    # reopening a section sends the final report back to draft
    client.patch(f"/api/ai-items/{last['id']}", json={"action": "reopen"})
    assert client.get(f"/api/reports/{rid}").json()["status"] == "draft"


def test_export_contains_all_sections_and_disclaimer(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    md = client.get(f"/api/reports/{b['id']}/export").text
    for title in rp.SECTION_TITLES.values():
        assert f"## {title}" in md
    assert "Synthetic demo data" in md and dd.DISCLAIMER in md
    assert "Mock LLM" in md  # appendix discloses how narrative was drafted


def test_section_edit_is_validated_against_report_facts(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    summ = ai_items(b)[0]
    out = client.patch(f"/api/ai-items/{summ['id']}", json={"action": "edit", "text": "Spend was $250,000 this month."}).json()
    s = next(x for x in out["sections"] if x["key"] == "executive_summary")["item"]
    assert s["validation"]["passed"] is False and s["validation"]["numeric_violations"][0]["number"] == "$250,000"
    assert client.patch(f"/api/ai-items/{summ['id']}", json={"action": "approve"}).status_code == 409
    spend = next(f["display"] for f in b["facts"] if f["key"] == "spend.value")
    out = client.patch(f"/api/ai-items/{summ['id']}", json={"action": "edit", "text": f"Spend was {spend} this period."}).json()
    assert next(x for x in out["sections"] if x["key"] == "executive_summary")["item"]["validation"]["passed"] is True


# ---------------------------------------------------------------- narrative validation & retry
def _mock_narrative(db, report_id):
    rep = db.get(rp.Report, report_id)
    snap = rep.metrics_snapshot
    pack = rp.FactPack.from_list(snap["facts"])
    _, ctx = rp._prompt_inputs(snap, pack, rep.tone, rep.client_name)
    data = json.loads(MockProvider().complete(LLMRequest("report_narrative", "v1", "", "", {}, 100, ctx)).text)
    allowed = {f"A{i}" for i in range(1, len(snap["anomalies"]) + 1)} | {f"R{i}" for i in range(1, len(snap["approved_recommendations"]) + 1)}
    return data, pack, allowed


def test_injected_numbers_in_narrative_are_caught(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    with SessionLocal() as db:
        data, pack, allowed = _mock_narrative(db, b["id"])
    caught = total = 0
    for inj in ["CPA rose 22%.", "Spend reached $123,456.", "ROAS hit 4.2x.", "We gained 7,777 conversions."]:
        for target in ("executive_summary", "highlights", "issues", "next_steps"):
            d = copy.deepcopy(data)
            if target == "executive_summary":
                d[target] += " " + inj
            elif d[target]:
                d[target][0]["text"] += " " + inj
            else:
                continue
            _, checks = rp.validate_narrative(d, pack, allowed)
            total += 1
            caught += not checks[target]["passed"]
    assert total == 16 and caught == total


def test_unknown_reference_and_contradiction(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    with SessionLocal() as db:
        data, pack, allowed = _mock_narrative(db, b["id"])
    d = copy.deepcopy(data)
    d["next_steps"][0]["evidence"] = ["R99"]
    d["executive_summary"] += " CPA decreased overall."  # CPA actually rose
    _, checks = rp.validate_narrative(d, pack, allowed)
    assert checks["next_steps"]["unknown_references"] == ["R99"] and not checks["next_steps"]["passed"]
    assert checks["executive_summary"]["contradictions"] and not checks["executive_summary"]["passed"]


def test_retry_then_success_and_unusable_output(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    with SessionLocal() as db:
        good, _, _ = _mock_narrative(db, b["id"])
        bad = copy.deepcopy(good)
        bad["executive_summary"] += " Revenue was $9,999,999."
        rep = db.get(rp.Report, b["id"])
        p = Scripted(bad, good)
        rp.regenerate(db, rep, provider=p)
        assert len(p.reqs) == 2 and "$9,999,999" in p.reqs[1].user
        assert rep.metrics_snapshot["meta"]["attempts"][0]["ok"] is False and rep.metrics_snapshot["meta"]["attempts"][1]["ok"] is True
        with pytest.raises(rp.ReportError):
            rp.regenerate(db, rep, provider=Scripted({"x": 1}, {"y": 2}))


def test_regenerate_supersedes_sections(client, demo):
    ds_id, _ = demo
    b = make(client, ds_id)
    old = [i["id"] for i in ai_items(b)]
    b2 = client.post(f"/api/reports/{b['id']}/regenerate").json()
    assert not set(old) & {i["id"] for i in ai_items(b2)}
    with SessionLocal() as db:
        assert all(db.get(AIItem, i).status == "superseded" for i in old)
    assert client.patch(f"/api/ai-items/{old[0]}", json={"action": "approve"}).status_code == 409


# ---------------------------------------------------------------- API edges
def test_api_validation_and_listing(client, demo):
    ds_id, _ = demo
    assert client.post("/api/reports", json={"dataset_id": 9999, "client_name": "x"}).status_code == 404
    assert client.post("/api/reports", json={"dataset_id": ds_id, "client_name": ""}).status_code == 422
    assert client.post("/api/reports", json={"dataset_id": ds_id, "client_name": "x", "start": "2026-03-10", "end": "2026-03-01"}).status_code == 422
    assert client.post("/api/reports", json={"dataset_id": ds_id, "client_name": "x", "campaign_ids": ["NOPE"]}).status_code == 422
    d = client.post("/api/reports", json={"dataset_id": ds_id, "client_name": "All", "tone": "detailed"})
    assert d.status_code == 201 and d.json()["period"] == {"start": "2026-03-04", "end": "2026-03-31"} and d.json()["tone"] == "detailed"
    lst = client.get("/api/reports", params={"dataset_id": ds_id}).json()
    assert lst[0]["id"] == d.json()["id"] and lst[0]["readiness"]["total"] == 4
    assert client.get("/api/reports/99999").status_code == 404
    assert client.delete(f"/api/reports/{d.json()['id']}").status_code == 204
    assert client.get(f"/api/reports/{d.json()['id']}").status_code == 404
