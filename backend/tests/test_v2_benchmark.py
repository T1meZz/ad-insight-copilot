"""V2 phase 7: benchmark integrity. Answers must not leak and unevaluated systems must say so."""
import io
import json
import zipfile

import pytest

from app.benchmark import suite
from app.business.profiles import PRESETS
from app.learning import beliefs as bl
from app.rounds.strategy import propose


def test_cases_are_deterministic_and_ids_reveal_nothing():
    a = suite.cases(2, 1)
    assert a == suite.cases(2, 1) and [c["kind"] for c in a] != sorted((c["kind"] for c in a), key=suite.KINDS.index)
    z = zipfile.ZipFile(io.BytesIO(suite.bundle(1, 1)))
    text = " ".join(z.read(n).decode() for n in z.namelist())
    assert len([n for n in z.namelist() if n.startswith("cases/")]) == 6
    assert '"truth"' not in text and '"kind"' not in text and '"seed"' not in text and "unfixable" not in text


def test_perfect_empty_and_wrong_answers_score_as_expected():
    cs = suite.cases(1, 1)
    good = [suite.adinsight_answer(c).model_dump() for c in cs]
    s = suite.score_import(good, 1, 1)["summary"]
    assert s["answered"] == 6 and s["metrics"]["numeric_accuracy"]["value"] == 1
    s = suite.score_import([good[0]], 1, 1)["summary"]
    assert s["answered"] == 1 and s["metrics"]["root_cause"]["correct"] <= 1
    bad = [{**g, "root_cause": "vibes", "explanation": "ROAS fell because of the weather."} for g in good]
    s = suite.score_import(bad, 1, 1)["summary"]
    assert s["metrics"]["root_cause"]["correct"] == 0 and s["metrics"]["no_unsupported_causal_claim"]["correct"] == 0
    with pytest.raises(ValueError):
        suite.score_import([{"case_id": "case-999", "root_cause": "x"}], 1, 1)


def test_api_reports_not_evaluated_until_imported(client):
    b = client.get("/api/v2/benchmark").json()
    assert {s["key"]: s["status"] for s in b["systems"]}["A"] == "not_evaluated"
    r = client.post("/api/v2/benchmark/run", json={}).json()
    assert r["source"] == "executed" and r["config"]["llm_is_mock"] is True
    body = {"system": "A", "agent": "Test fixture", "run_date": "2026-12-21", "operator": "pytest", "answers": [{"case_id": "case-001", "root_cause": "none"}]}
    assert client.post("/api/v2/benchmark/import", json={**body, "answers": [{"x": 1}]}).status_code == 422
    assert client.post("/api/v2/benchmark/import", json=body).json()["source"] == "imported"
    assert client.get("/api/v2/benchmark/bundle").content[:2] == b"PK"


def _hist(outcome, rnd=0):
    return {"round_number": rnd, "action_type": "landing_page_fix", "target_entity": "mobile", "params": {}, "param_bucket": "default", "trigger_metric": "install_rate", "outcome": outcome, "lift": 0.01, "ci_low": -.1, "ci_high": .1,
            "primary_kpi": "cost_per_activation", "method": "ab_test", "evidence_quality": "medium", "decision": "rollback", "evaluation_id": 1}


def test_history_changes_the_next_proposal():
    c = {"id": "x", "business_type": "app_acquisition", "seed": 3, "kind": "conversion_drop", "issues": [{"day": 14, "field": "installs", "device": "mobile", "mult": .55}]}
    p = PRESETS["app_acquisition"]
    df = suite.case_frame(c)
    a = suite.analyze(df, p, *suite.WINDOWS)
    st = [{"name": g, "device": d, "audience": u, "daily_budget": 1.0, "bid": 1.0, "status": "active"} for g, d, u in df[["ad_group", "device", "audience"]].drop_duplicates().itertuples(index=False)]
    first = lambda h: [s["action_type"] for s in propose(None, p, a, st, h, bl.build([{**x, "business_type": p.business_type} for x in h]), 1, use_kb=False)["strategies"]]  # noqa: E731
    assert first([])[0] == "landing_page_fix"
    assert "landing_page_fix" not in first([_hist("VALIDATED_NEGATIVE", 0)])        # round number 0 must count too
    again = first([_hist("INCONCLUSIVE")])
    assert again[0] != "landing_page_fix" and "landing_page_fix" in again           # still allowed, but no longer first


def test_near_threshold_driver_is_still_the_root():
    """The install rate falls just under its own threshold while CPI crosses it: the driver, not the cost, is the root."""
    c = {"id": "x", "business_type": "app_acquisition", "seed": 8, "kind": "k", "issues": [{"day": 14, "field": "installs", "device": "desktop", "mult": .68}]}
    a = suite.analyze(suite.case_frame(c), PRESETS["app_acquisition"], *suite.WINDOWS)
    ch = {m["metric_id"]: m for m in a["metrics"]}
    assert not ch["install_rate"]["anomalous"] and ch["cpi"]["anomalous"]
    assert a["incidents"][0]["root_metric"] == "install_rate"


@pytest.mark.parametrize("policy", ["with_memory", "random", "do_nothing"])
def test_multi_round_runs(policy):
    r = suite.multi_round_case(policy, 1, "ecommerce", rounds=2)
    assert r["true_kpi"] > 0 and r["tests"] == (0 if policy == "do_nothing" else 2)
