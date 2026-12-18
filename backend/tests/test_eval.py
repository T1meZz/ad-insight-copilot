"""Phase 7: evaluation metrics, runner and API. Includes a 'bad model' to prove scores are not trivially perfect."""
import copy
import json

import pytest

import app.ai.mock_templates  # noqa: F401
from app.ai.facts import FactPack
from app.ai.llm import LLMRequest, LLMResponse
from app.ai.llm.mock import MockProvider
from app.ai.validator import InsightOutput
from app.db.models import AIItem, Anomaly, EvalResult, EvalRun
from app.db.session import SessionLocal
from app.eval import metrics as em
from app.eval import runner


@pytest.fixture()
def demo(client):
    ds = client.post("/api/datasets/demo").json()["dataset"]
    client.get("/api/anomalies", params={"dataset_id": ds["id"]})
    return ds["id"]


def pack():
    p = FactPack()
    p.add("ctr.change", "CTR change", -0.43, "pct_change", "metric")
    p.add("cpa.window", "CPA", 93.37, "currency", "metric")
    return p


def out(**over):
    base = {
        "summary": "CTR changed by {{F1}} and CPA reached $93.37.",
        "hypotheses": [{"title": "Creative fatigue", "explanation": "CTR fell.", "evidence": ["F1", "K1"], "confidence": "medium", "validation_steps": []}],
        "recommendations": [{"action": "Launch new creative variants", "target": "Campaign", "rationale": "Restore CTR.", "evidence": ["F1"],
                             "category": "creative_refresh", "confidence": 2, "effort": 2, "expected_effect": "CTR moves back up."}],
    }
    base.update(over)
    return InsightOutput.model_validate(base)


# ---------------------------------------------------------------- metric functions
def test_numbers_in_output_counts_placeholders_and_typed():
    n = em.numbers_in_output(out(summary="CTR changed by {{F1}}; CPA $93.37; also $12,000 lost."), pack())
    assert n == {"placeholders": 1, "bare_checked": 2, "bare_violations": 1, "total": 3}


def test_citation_and_grounding():
    o = out(hypotheses=[{"title": "x", "explanation": "y", "evidence": ["K1"], "confidence": "low", "validation_steps": []}],
            recommendations=[{"action": "Fix the tag now", "target": "t", "rationale": "r", "evidence": ["F9"], "category": "tracking",
                              "confidence": 1, "effort": 1, "expected_effect": "it works again"}])
    s = em.citation_stats(o, {"F1", "F2"}, {"K1"})
    assert s == {"refs": 2, "valid_refs": 1, "hypotheses": 1, "grounded_hypotheses": 0, "kb_refs": 1}


def test_contradiction_count():
    k, n = em.contradiction_count(out(summary="CTR increased sharply. It is great."), pack())
    assert k == 1 and n >= 3


@pytest.mark.parametrize("action,ok", [
    ("Launch two new creative variants", True), ("Pause the lowest-CTR creatives", True), ("Creative refresh soon", False),
    ("Optimize the campaign", False), ("Fix", False),
])
def test_recommendation_rules(action, ok):
    r = out().recommendations[0].model_copy(update={"action": action})
    assert all(em.recommendation_rule_checks(r).values()) is ok


def test_latency_and_rate_helpers():
    assert em.latency_summary([10, 20, 30, 40]) == {"n": 4, "p50_ms": 25.0, "p95_ms": 38.5, "max_ms": 40}
    assert em.latency_summary([]) == {"n": 0, "p50_ms": None, "p95_ms": None, "max_ms": None}
    assert em.rate(1, 0) is None and em.rate(1, 4) == 0.25


# ---------------------------------------------------------------- runner
def test_mock_run_covers_all_suites_labels_mock_and_writes_no_ai_items(demo):
    with SessionLocal() as db:
        before = db.query(AIItem).count()
        run = runner.execute_run(db, runner.create_run(db, demo, None, "t").id)
        s = run.summary
        assert run.status == "done" and s["is_mock"] and "not a language model" in s["caveat"]
        assert set(s["suites"]) == set(runner.SUITES)
        assert all("error" not in v for v in s["suites"].values()), s["suites"]
        assert s["suites"]["anomaly_detection"]["recall"] == 1.0
        assert s["suites"]["numeric_accuracy"]["usable_outputs"] == "5/5"
        assert s["suites"]["numeric_accuracy"]["report_narrative"]["usable"] is True
        rv = s["suites"]["recommendation_validity"]
        # the DB is shared across tests, so don't assume "nobody reviewed": the rate must be consistent with the count
        assert (rv["human_acceptance_rate"] is None) == (rv["human_decisions"] == 0)
        assert db.query(EvalResult).filter_by(run_id=run.id).count() > 20
        assert db.query(AIItem).count() == before  # evaluation never creates review items


class BadModel:
    """Valid JSON, but with invented numbers, a fake citation, a vague recommendation and a contradiction."""
    name, model = "badmodel", "bad-1"

    def complete(self, req: LLMRequest) -> LLMResponse:
        good = json.loads(MockProvider().complete(req).text)
        if req.prompt_name == "anomaly_insight":
            bad = copy.deepcopy(good)
            bad["summary"] += " We lost $123,456 and CTR rose 12%."
            bad["hypotheses"][0]["evidence"] = ["K42"]
            bad["recommendations"][0]["action"] = "Optimize the campaign"
            return LLMResponse(text=json.dumps(bad), provider=self.name, model=self.model)
        return LLMResponse(text=json.dumps(good), provider=self.name, model=self.model)


def test_scores_drop_for_a_bad_model(demo):
    with SessionLocal() as db:
        run = runner.execute_run(db, runner.create_run(db, demo, ["numeric_accuracy", "factual_consistency", "recommendation_validity"], "bad").id,
                                 provider=BadModel())
    s = run.summary["suites"]
    assert not run.summary["is_mock"] and run.summary["caveat"] is None
    assert s["numeric_accuracy"]["numeric_accuracy"] < 1 and s["numeric_accuracy"]["typed_number_violations"] >= 5
    assert s["numeric_accuracy"]["first_attempt_validation_pass_rate"] == 0
    assert s["factual_consistency"]["citation_validity"] < 1 and s["factual_consistency"]["grounded_hypotheses"] < 1
    assert s["factual_consistency"]["contradictions"] >= 1
    assert s["recommendation_validity"]["rule_pass_rate"] < 1 and s["recommendation_validity"]["rule_breakdown"]["specific"] < 1


def test_human_acceptance_from_real_reviews(client, demo):
    with SessionLocal() as db:
        aid = next(a.id for a in db.query(Anomaly).filter_by(dataset_id=demo).all() if (a.details or {}).get("is_primary"))
    b = client.post("/api/insights/generate", json={"anomaly_id": aid}).json()
    r = b["recommendations"]
    client.patch(f"/api/ai-items/{r[0]['id']}", json={"action": "approve"})
    client.patch(f"/api/ai-items/{r[1]['id']}", json={"action": "reject"})
    with SessionLocal() as db:
        run = runner.execute_run(db, runner.create_run(db, demo, ["recommendation_validity"], "h").id)
    rv = run.summary["suites"]["recommendation_validity"]
    assert rv["human_decisions"] >= 2 and 0 < rv["human_acceptance_rate"] < 1


def test_detection_suite_skipped_for_uploaded_data(client):
    csv = "date,campaign_id,impressions,clicks,spend,conversions\n2026-01-01,C1,100,5,10,1\n"
    ds = client.post("/api/datasets/upload", files={"file": ("x.csv", csv)}).json()
    with SessionLocal() as db:
        run = runner.execute_run(db, runner.create_run(db, ds["id"], ["anomaly_detection", "numeric_accuracy"], "u").id)
    s = run.summary["suites"]
    assert "Ground truth exists only" in s["anomaly_detection"]["skipped"]
    assert s["numeric_accuracy"]["n"] == 0


# ---------------------------------------------------------------- API
def test_api_run_lifecycle(client, demo):
    r = client.post("/api/eval/runs", json={"dataset_id": demo, "suites": ["anomaly_detection", "latency"]})
    assert r.status_code == 202 and r.json()["status"] == "running"
    rid = r.json()["id"]
    got = client.get(f"/api/eval/runs/{rid}").json()  # TestClient runs background tasks before returning
    assert got["status"] == "done" and set(got["summary"]["suites"]) == {"anomaly_detection", "latency"}
    assert any(x["metric"] == "anomaly_detection.truth_case" for x in got["results"])
    assert client.get("/api/eval/runs").json()[0]["id"] == rid
    assert client.get("/api/eval/suites").json() == runner.SUITES
    assert client.delete(f"/api/eval/runs/{rid}").status_code == 204
    assert client.get(f"/api/eval/runs/{rid}").status_code == 404


def test_api_validation_and_concurrency(client, demo):
    assert client.post("/api/eval/runs", json={"dataset_id": 9999}).status_code == 404
    assert client.post("/api/eval/runs", json={"dataset_id": demo, "suites": ["vibes"]}).status_code == 422
    with SessionLocal() as db:
        stuck = EvalRun(name="stuck", provider="mock", model="m", status="running")
        db.add(stuck)
        db.commit()
        sid = stuck.id
    assert client.post("/api/eval/runs", json={"dataset_id": demo}).status_code == 409
    assert client.delete(f"/api/eval/runs/{sid}").status_code == 409


def test_stale_running_runs_are_failed_on_startup(client):
    with SessionLocal() as db:
        stuck = EvalRun(name="stale", provider="mock", model="m", status="running")
        db.add(stuck)
        db.commit()
        sid = stuck.id
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()):
        pass
    with SessionLocal() as db:
        r = db.get(EvalRun, sid)
        assert r.status == "failed" and "restarted" in r.summary["error"]


def test_human_acceptance_survives_regeneration(client, demo):
    with SessionLocal() as db:
        aid = next(a.id for a in db.query(Anomaly).filter_by(dataset_id=demo).all() if (a.details or {}).get("is_primary"))
    b = client.post("/api/insights/generate", json={"anomaly_id": aid}).json()
    rid = b["recommendations"][0]["id"]
    client.patch(f"/api/ai-items/{rid}", json={"action": "approve"})
    b2 = client.post("/api/insights/generate", json={"anomaly_id": aid}).json()  # supersedes the approved item
    with SessionLocal() as db:
        assert db.get(AIItem, rid).status == "superseded"
        before = runner.execute_run(db, runner.create_run(db, demo, ["recommendation_validity"], "a").id).summary
    assert before["suites"]["recommendation_validity"]["human_decisions"] >= 1
    assert client.patch(f"/api/ai-items/{b['recommendations'][1]['id']}", json={"action": "reject"}).status_code == 409  # superseded
    assert client.patch(f"/api/ai-items/{b2['recommendations'][0]['id']}", json={"action": "reject"}).status_code == 200
    with SessionLocal() as db:
        after = runner.execute_run(db, runner.create_run(db, demo, ["recommendation_validity"], "b").id).summary
    assert after["suites"]["recommendation_validity"]["human_decisions"] == before["suites"]["recommendation_validity"]["human_decisions"] + 1
