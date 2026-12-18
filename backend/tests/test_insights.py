"""Phase 5: fact packs, validation (incl. injected hallucinations), pipeline, review workflow, API."""
import copy
import json

import pytest

import app.ai.mock_templates  # noqa: F401
from app.ai import insights as ins
from app.ai import rag
from app.ai.facts import FactPack, build_incident_facts, format_value, render
from app.ai.llm import LLMRequest, LLMResponse
from app.ai.llm.mock import MockProvider
from app.ai.validator import direction_contradictions, numeric_violations, validate_output
from app.db.models import AIItem, Anomaly, LLMCall, ReviewLog
from app.db.session import SessionLocal


@pytest.fixture()
def demo(client):
    ds = client.post("/api/datasets/demo").json()["dataset"]
    client.get("/api/anomalies", params={"dataset_id": ds["id"]})
    with SessionLocal() as db:
        prim = {a.scope_id: a.id for a in db.query(Anomaly).filter_by(dataset_id=ds["id"]).all() if (a.details or {}).get("is_primary")}
    return ds["id"], prim


def incident(db, anomaly_id):
    primary, related = ins.incident_of(db, db.get(Anomaly, anomaly_id))
    pack, ctx = build_incident_facts(db, primary, related)
    return primary, related, pack, ctx


def mock_output(db, anomaly_id):
    primary, related, pack, ctx = incident(db, anomaly_id)
    kb, _, _ = ins.retrieve_kb(primary, related)
    llm_ctx = {**ctx, "facts": pack.as_list(), "kb": [{k: h[k] for k in ("id", "doc_type", "title")} for h in kb]}
    data = json.loads(MockProvider().complete(LLMRequest("anomaly_insight", "v1", "", "", {}, 100, llm_ctx)).text)
    return data, pack, {h["id"] for h in kb}


class Scripted:
    name, model = "scripted", "scripted-1"

    def __init__(self, *outs):
        self.outs, self.reqs = list(outs), []

    def complete(self, r):
        self.reqs.append(r)
        o = self.outs.pop(0)
        return LLMResponse(text=o if isinstance(o, str) else json.dumps(o), provider=self.name, model=self.model)


# ---------------------------------------------------------------- facts
def test_fact_pack_matches_detection_and_formats(demo):
    _, prim = demo
    with SessionLocal() as db:
        primary, related, pack, ctx = incident(db, prim["C03"])
    cvr_b, cvr_w = pack.by_key["cvr.baseline"].value, pack.by_key["cvr.window"].value
    assert cvr_b == pytest.approx(primary.baseline_value, rel=1e-9)  # same windows as detection
    assert cvr_w == pytest.approx(primary.current_value, rel=1e-9)
    assert [f.id for f in pack.facts] == [f"F{i}" for i in range(1, len(pack.facts) + 1)]
    assert pack.by_key["impact.excess_spend"].value == primary.est_impact["excess_spend"]
    assert pack.by_key["attr.device.top_contribution"].label == "Share of the change explained by device 'mobile'"
    assert ctx["concentration"]["device"] == {"segment": "mobile", "concentrated": True}
    assert {r["metric"] for r in ctx["related"]} == {"cpa", "roas"}


@pytest.mark.parametrize("v,unit,out", [
    (10397.48, "currency", "$10,397"), (26.65, "currency", "$26.65"), (0.0322, "ratio", "3.22%"), (2.04, "multiple", "2.04x"),
    (-0.347, "pct_change", "-34.7%"), (0.52, "pct_change", "+52.0%"), (0.84, "share", "84%"), (1, "days", "1 day"),
    (18, "days", "18 days"), (7e-8, "p_value", "p < 0.000001"), (3772, "count", "3,772"), (None, "ratio", "n/a"),
])
def test_format_value(v, unit, out):
    assert format_value(v, unit) == out


def test_render_placeholders():
    p = FactPack()
    p.add("cvr.change", "c", -0.347, "pct_change", "metric")
    assert render("fell {{F1|abs}} ({{ F1 }})", p) == ("fell 34.7% (-34.7%)", [])
    assert render("x {{F9}}", p) == ("x {{F9}}", ["F9"])


# ---------------------------------------------------------------- validator: AC-06 hallucination injection
INJECTIONS = ["CPA rose 61% last week.", "We wasted $12,345 so far.", "ROAS is now 3.7x.", "Excess spend reached $48.2K.",
              "CTR is 1.93% today.", "About 4,812 conversions were lost.", "Spend was 1.6M in total.", "CPC hit $7.77."]


def test_all_demo_mock_outputs_pass_validation(demo):
    _, prim = demo
    with SessionLocal() as db:
        for cid, aid in prim.items():
            data, pack, kb_ids = mock_output(db, aid)
            _, rep = validate_output(data, pack, kb_ids)
            assert rep.passed, (cid, rep.as_dict())
            assert rep.placeholders_used >= 3 and rep.evidence_refs >= 4


def test_injected_hallucinated_numbers_are_always_caught(demo):
    """AC-06: inject wrong numbers in several formats into every kind of text field of every incident."""
    _, prim = demo
    total = caught = 0
    with SessionLocal() as db:
        for aid in prim.values():
            base, pack, kb_ids = mock_output(db, aid)
            targets = [("summary",), ("hypotheses", 0, "explanation"), ("hypotheses", 0, "title"),
                       ("recommendations", 0, "rationale"), ("recommendations", 0, "expected_effect"), ("recommendations", 0, "action")]
            for path in targets:
                for inj in INJECTIONS:
                    data = copy.deepcopy(base)
                    node = data
                    for k in path[:-1]:
                        node = node[k]
                    node[path[-1]] = node[path[-1]] + " " + inj
                    _, rep = validate_output(data, pack, kb_ids)
                    total += 1
                    caught += bool(rep.numeric_violations) and not rep.passed
    assert total == 5 * 6 * 8
    assert caught == total


def test_correct_numbers_typed_as_digits_are_accepted(demo):
    _, prim = demo
    with SessionLocal() as db:
        _, _, pack, _ = incident(db, prim["C03"])
    rendered = " ".join(f"{f.label} was {f.display}." for f in pack.facts if f.unit != "p_value")
    assert numeric_violations(rendered, pack) == []


def test_reference_and_citation_checks(demo):
    _, prim = demo
    with SessionLocal() as db:
        data, pack, kb_ids = mock_output(db, prim["C07"])
    bad = copy.deepcopy(data)
    bad["hypotheses"][0]["evidence"] = ["K99"]                 # unknown + no fact cited
    bad["recommendations"][0]["evidence"] = ["F999"]
    bad["summary"] += " See {{F777}}."
    _, rep = validate_output(bad, pack, kb_ids)
    assert not rep.passed
    assert {"K99", "F999", "F777"} <= set(rep.unknown_references)
    assert "hypothesis 1 (needs at least one fact)" in rep.uncited_items and "recommendation 1" in rep.uncited_items
    assert "F777" in rep.feedback()


def test_direction_contradiction_caught(demo):
    _, prim = demo
    with SessionLocal() as db:
        data, pack, kb_ids = mock_output(db, prim["C07"])  # CTR fell
    data["hypotheses"][0]["explanation"] += " CTR increased sharply."
    _, rep = validate_output(data, pack, kb_ids)
    assert not rep.passed and rep.contradictions
    assert direction_contradictions("CPA rose while CTR fell", pack) == []


@pytest.mark.parametrize("mutate", [
    lambda d: d.pop("summary"),
    lambda d: d["hypotheses"].clear(),
    lambda d: d["recommendations"][0].update(confidence=5),
    lambda d: d["recommendations"][0].update(category="magic"),
    lambda d: d["hypotheses"][0].update(confidence="certain"),
])
def test_schema_errors(demo, mutate):
    _, prim = demo
    with SessionLocal() as db:
        data, pack, kb_ids = mock_output(db, prim["C10"])
    mutate(data)
    out, rep = validate_output(data, pack, kb_ids)
    assert out is None and not rep.schema_ok and rep.schema_errors


# ---------------------------------------------------------------- pipeline
def test_pipeline_mock_end_to_end_and_priority(demo):
    _, prim = demo
    with SessionLocal() as db:
        b = ins.generate_insight(db, prim["C03"])
        assert b["insight"]["validation"]["passed"] and b["meta"]["is_mock"] and b["meta"]["prompt"] == "anomaly_insight.v1"
        assert b["insight"]["status"] == "draft" and len(b["recommendations"]) == 3
        assert "{{" not in b["insight"]["text"]
        impact = b["impact"]["value"]
        assert b["impact"]["basis"] == "excess_spend" and impact == db.get(Anomaly, prim["C03"]).est_impact["excess_spend"]
        for r in b["recommendations"]:
            assert r["priority_score"] == pytest.approx(impact * r["confidence"] / 3 / r["effort"], abs=0.01)
        scores = [r["priority_score"] for r in b["recommendations"]]
        assert scores == sorted(scores, reverse=True)
        cited = {k for k in b["insight"]["evidence"] if k.startswith("K")}
        assert cited <= {h["id"] for h in b["kb_sources"]}


def test_pipeline_retries_once_with_validator_feedback(demo):
    _, prim = demo
    with SessionLocal() as db:
        good, _, _ = mock_output(db, prim["C10"])
        bad = copy.deepcopy(good)
        bad["summary"] += " Overspend was $99,999."
        p = Scripted(bad, good)
        n_calls = db.query(LLMCall).count()
        b = ins.generate_insight(db, prim["C10"], provider=p)
        assert len(p.reqs) == 2 and "$99,999" in p.reqs[1].user and "failed validation" in p.reqs[1].user
        assert b["insight"]["validation"]["passed"] and len(b["meta"]["attempts"]) == 2
        assert b["meta"]["attempts"][0]["ok"] is False and b["meta"]["attempts"][1]["ok"] is True
        assert db.query(LLMCall).count() == n_calls + 2


def test_persistent_violation_is_stored_flagged_and_blocks_approval(demo, client):
    _, prim = demo
    with SessionLocal() as db:
        good, pack, _ = mock_output(db, prim["C12"])
        bad = copy.deepcopy(good)
        bad["recommendations"][0]["rationale"] += " This will save $4,321."
        b = ins.generate_insight(db, prim["C12"], provider=Scripted(bad, bad))
    v = b["insight"]["validation"]
    assert not v["passed"] and v["numeric_violations"][0]["number"] == "$4,321"
    flagged = [r for r in b["recommendations"] if not r["validation"]["passed"]]
    assert len(flagged) == 1
    rid = flagged[0]["id"]
    r = client.patch(f"/api/ai-items/{rid}", json={"action": "approve"})
    assert r.status_code == 409 and "failed validation" in r.json()["detail"]
    # a human edit with a wrong number is still blocked...
    r = client.patch(f"/api/ai-items/{rid}", json={"action": "edit", "text": "Review bids. CPA rose 77%."})
    assert r.status_code == 200
    item = next(x for x in r.json()["recommendations"] if x["id"] == rid)
    assert item["validation"]["passed"] is False and item["edited"]
    # ...and a correct edit (values from the fact pack) can be approved
    cpa = pack.by_key["cpa.change"].display
    r = client.patch(f"/api/ai-items/{rid}", json={"action": "edit", "text": f"Review the bid strategy; CPA changed by {cpa}."})
    assert next(x for x in r.json()["recommendations"] if x["id"] == rid)["validation"]["passed"] is True
    assert client.patch(f"/api/ai-items/{rid}", json={"action": "approve", "reviewer": "olivia"}).status_code == 200
    hist = client.get(f"/api/ai-items/{rid}/history").json()
    assert [h["action"] for h in hist] == ["edit", "edit", "approve"] and hist[-1]["reviewer"] == "olivia"
    assert hist[0]["before_text"].startswith("**Review the bid strategy") and hist[0]["after_text"] == "Review bids. CPA rose 77%."


def test_unusable_output_raises(demo, client):
    _, prim = demo
    with SessionLocal() as db, pytest.raises(ins.InsightError):
        ins.generate_insight(db, prim["C05"], provider=Scripted({"summary": "x"}, {"summary": "y"}))


def test_regenerate_supersedes_and_keeps_history(demo):
    _, prim = demo
    with SessionLocal() as db:
        first = ins.generate_insight(db, prim["C07"])
        second = ins.generate_insight(db, prim["C07"])
        old_ids = [first["insight"]["id"]] + [r["id"] for r in first["recommendations"]]
        assert all(db.get(AIItem, i).status == "superseded" for i in old_ids)
        assert second["insight"]["id"] not in old_ids
        assert db.query(ReviewLog).filter(ReviewLog.ai_item_id.in_(old_ids), ReviewLog.action == "regenerate").count() == len(old_ids)


def test_kb_unavailable_still_generates(demo, monkeypatch):
    _, prim = demo

    def boom(*a, **k):
        raise rag.KBUnavailable("offline")
    monkeypatch.setattr(rag, "retrieve_with_quota", boom)
    with SessionLocal() as db:
        b = ins.generate_insight(db, prim["C10"])
    assert b["kb_sources"] == [] and b["meta"]["kb_error"] == "offline" and b["insight"]["validation"]["passed"]


def test_redetection_supersedes_items(demo, client):
    ds_id, prim = demo
    with SessionLocal() as db:
        b = ins.generate_insight(db, prim["C03"])
    client.post("/api/anomalies/detect", params={"dataset_id": ds_id})
    with SessionLocal() as db:
        assert db.get(AIItem, b["insight"]["id"]).status == "superseded"


# ---------------------------------------------------------------- API + review state machine
def test_api_generate_via_related_anomaly_and_fetch(demo, client):
    _, prim = demo
    with SessionLocal() as db:
        related = [a.id for a in db.query(Anomaly).all() if a.scope_id == "C03" and not (a.details or {}).get("is_primary")]
    r = client.post("/api/insights/generate", json={"anomaly_id": related[0]})
    assert r.status_code == 200 and r.json()["anomaly_id"] == prim["C03"]
    assert client.get("/api/insights", params={"anomaly_id": related[0]}).json()["insight"]["id"] == r.json()["insight"]["id"]
    assert client.get("/api/insights", params={"anomaly_id": prim["C05"]}).json() is None
    assert client.post("/api/insights/generate", json={"anomaly_id": 999999}).status_code == 404


def test_review_transitions(demo, client):
    ds_id, prim = demo
    b = client.post("/api/insights/generate", json={"anomaly_id": prim["C05"]}).json()
    iid, rid = b["insight"]["id"], b["recommendations"][0]["id"]
    p = lambda i, **body: client.patch(f"/api/ai-items/{i}", json=body)  # noqa: E731
    assert p(iid, action="reopen").status_code == 409                       # draft can't be reopened
    assert p(iid, action="approve").status_code == 200
    assert p(iid, action="reject").status_code == 409                       # approved can't be rejected
    assert p(iid, action="reopen").status_code == 200
    assert p(iid, action="reject", comment="not convinced").status_code == 200
    assert p(iid, action="edit", text="").status_code == 422
    assert p(iid, action="rescore", confidence=2).status_code == 422          # insights have no score
    before = next(r for r in b["recommendations"] if r["id"] == rid)
    out = p(rid, action="rescore", confidence=1, effort=3).json()
    after = next(r for r in out["recommendations"] if r["id"] == rid)
    assert after["priority_score"] == pytest.approx(before["impact"] / 3 / 3, abs=0.01) and after["status"] == "draft"
    assert p(rid, action="rescore", effort=7).status_code == 422
    assert client.patch("/api/ai-items/999999", json={"action": "approve"}).status_code == 404
    hist = client.get(f"/api/ai-items/{iid}/history").json()
    assert [h["action"] for h in hist] == ["approve", "reopen", "reject"] and hist[-1]["comment"] == "not convinced"
    st = client.get("/api/insights/status", params={"dataset_id": ds_id}).json()
    assert st[str(prim["C05"])]["rejected"] == 1


def test_recommendations_endpoint_sorted(demo, client):
    ds_id, prim = demo
    for c in ("C03", "C10"):
        client.post("/api/insights/generate", json={"anomaly_id": prim[c]})
    recs = client.get("/api/recommendations", params={"dataset_id": ds_id}).json()
    scores = [r["priority_score"] for r in recs]
    assert len(recs) >= 6 and scores == sorted(scores, reverse=True)
    assert {r["campaign_id"] for r in recs} >= {"C03", "C10"}
    assert client.get("/api/recommendations", params={"dataset_id": 999}).json() == []
