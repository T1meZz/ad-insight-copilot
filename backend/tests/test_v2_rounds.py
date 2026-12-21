"""V2 phases 2, 4, 5: rounds, governance, execution, sync, learning, API. Includes failure scenarios."""
import json
import uuid

import pytest
from sqlalchemy import select

from app.ai.llm.base import LLMResponse
from app.business.profiles import PRESETS
from app.db.models_v2 import CampaignSnapshot, ExecutionRecord, PerfRow, StrategyMemory, StrategyRow
from app.db.session import SessionLocal
from app.dsp import store
from app.governance.policy import PolicyConfig, PolicyContext, check
from app.learning import bandit, beliefs as bl
from app.rounds import service as sv
from app.rounds import states
from app.rounds.strategy import Cand

ISSUE = [{"day": 14, "field": "add_to_cart", "device": "mobile", "mult": 0.6}]


@pytest.fixture()
def db(client):  # the client fixture creates tables and presets
    with SessionLocal() as s:
        yield s


@pytest.fixture()
def ws():
    return "t" + uuid.uuid4().hex[:8]


@pytest.fixture()
def camp(db, ws):
    sv.ensure_presets(db, ws)
    return sv.create_simulated(db, ws, "Test", "ecommerce", 7, 28, ISSUE, fatigue_scale=0.3)


def proposed(db, c):
    r = sv.create_round(db, c)
    sv.analyze_round(db, c, r)
    return sv.propose_round(db, c, r)


def strategies(db, r, status="proposed"):
    return list(db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status == status)))


def approved(db, c, action="landing_page_fix"):
    r = proposed(db, c)
    sv.review(db, c, r, next(s for s in strategies(db, r) if s.action_type == action), True, "me")
    return r


def fail_next(db, c, *kinds):
    conn = store.connection(db, c.id)
    d = store.open_mock(conn)
    d.s["fail_next"] += kinds
    store.save_mock(conn, d)
    db.commit()


# ------------------------------------------------------------------ state machine
def test_transition_map_is_closed_and_terminal_states_are_final():
    assert all(t in states.TRANSITIONS for v in states.TRANSITIONS.values() for t in v)
    assert states.TERMINAL == {"COMPLETED", "REJECTED", "CANCELLED", "INCONCLUSIVE", "ROLLED_BACK"}
    for a, b in [("CREATED", "EXECUTING"), ("PENDING_APPROVAL", "EXECUTING"), ("REJECTED", "APPROVED"), ("COMPLETED", "ANALYZING")]:
        with pytest.raises(states.IllegalTransition):
            states.check(a, b)


def test_full_loop(db, camp):
    r = proposed(db, camp)
    assert r.state == "PENDING_APPROVAL" and [i["root_metric"] for i in r.analysis["incidents"]] == ["atc_rate"]
    inc = r.analysis["incidents"][0]
    assert inc["segment"] == {"dimension": "device", "value": "mobile"} and inc["onset"] == "2026-03-16" and inc["path"] == ["atc_rate", "cvr", "roas"]
    with pytest.raises(sv.FlowError):
        sv.execute(db, camp, r)                                  # not approved yet
    s = next(s for s in strategies(db, r) if s.action_type == "landing_page_fix")
    sv.review(db, camp, r, s, True, "me")
    first = sv.execute(db, camp, r)
    assert sv.execute(db, camp, r).id == first.id                # repeated click: same execution
    sv.advance(db, camp, 8)
    e = sv.evaluate_round(db, camp, r)
    assert not e.is_final and e.outcome == "INCONCLUSIVE" and r.state == "OBSERVING"
    with pytest.raises(sv.FlowError):
        sv.finish(db, camp, r, True, "me")
    sv.advance(db, camp, 9)
    e = sv.evaluate_round(db, camp, r)
    assert e.is_final and e.outcome == "VALIDATED_POSITIVE" and e.result["srm"]["mismatch"] is False
    truth = store.open_mock(store.connection(db, camp.id)).s["truth"][first.idempotency_key]
    assert e.result["primary"]["ci_low"] < truth < e.result["primary"]["ci_high"]
    sv.finish(db, camp, r, True, "me")
    assert r.state == "COMPLETED" and db.scalars(select(StrategyMemory).where(StrategyMemory.campaign_id == camp.id)).one().counted
    b = next(b for b in sv.beliefs(db, camp.workspace_id) if b["action_type"] == "landing_page_fix")
    assert (b["successes"], b["failures"]) == (1, 0)
    with pytest.raises(sv.FlowError, match="complete days"):
        sv.create_round(db, camp)                                # too early for a new round


def test_snapshots_are_versioned_not_overwritten(db, camp):
    r = sv.create_round(db, camp)
    sv.analyze_round(db, camp, r)
    first = db.scalars(select(CampaignSnapshot).where(CampaignSnapshot.round_id == r.id)).one()
    sha = first.sha256
    sv.advance(db, camp, 1)            # late data
    sv.analyze_round(db, camp, r)
    snaps = list(db.scalars(select(CampaignSnapshot).where(CampaignSnapshot.round_id == r.id).order_by(CampaignSnapshot.version)))
    assert [s.version for s in snaps] == [1, 2] and snaps[0].sha256 == sha
    assert len(store.unpack(snaps[0].payload)) == snaps[0].row_count


def test_failed_strategy_is_not_proposed_again_and_is_blocked(db, camp):
    r = approved(db, camp)
    sv.execute(db, camp, r); sv.advance(db, camp, 17); sv.evaluate_round(db, camp, r); sv.finish(db, camp, r, True, "me"); sv.advance(db, camp, 14)
    r = approved(db, camp, "audience_expand")
    sv.execute(db, camp, r); sv.advance(db, camp, 17)
    e = sv.evaluate_round(db, camp, r)
    assert e.outcome in bl.FAILURE
    with pytest.raises(sv.FlowError, match="cannot be kept"):
        sv.finish(db, camp, r, True, "me")
    sv.finish(db, camp, r, False, "me")
    assert r.state == "ROLLED_BACK"
    sv.advance(db, camp, 14)
    r = proposed(db, camp)
    assert "audience_expand" not in {s.action_type for s in strategies(db, r)}
    assert any("audience_expand" in f["label"] for f in r.proposal["facts"])      # history is in the context
    s = sv.add_strategy(db, camp, r, Cand(action_type="audience_expand", target="Prospecting Mobile", pct=0.25, incident="none", rationale="Try again", evidence=[], expected_effect="?"))
    with pytest.raises(sv.FlowError, match="Repeat of a failed strategy"):
        sv.review(db, camp, r, s, True, "me")
    assert s.approval_status == "blocked" and r.state == "PENDING_APPROVAL"


def test_reject_closes_round_only_when_nothing_is_left(db, camp):
    r = proposed(db, camp)
    ss = strategies(db, r)
    for s in ss:
        assert r.state == "PENDING_APPROVAL"
        sv.review(db, camp, r, s, False, "me", "no")
    assert r.state == "REJECTED"


# ------------------------------------------------------------------ failures
def test_timeout_after_commit_does_not_execute_twice(db, camp):
    r = approved(db, camp)
    fail_next(db, camp, "timeout_after_commit")
    rec = sv.execute(db, camp, r)
    d = store.open_mock(store.connection(db, camp.id))
    assert rec.status == "running" and r.state == "OBSERVING" and len(d.s["executions"]) == 1


def test_execution_failure_then_retry(db, camp):
    r = approved(db, camp)
    fail_next(db, camp, *["unavailable"] * 4)
    with pytest.raises(sv.FlowError) as e:
        sv.execute(db, camp, r)
    assert e.value.status == 502 and r.state == "FAILED"
    sv.retry(db, camp, r)
    sv.execute(db, camp, r)
    assert r.state == "OBSERVING" and db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).one().attempts == 5


def test_rollback_failure_keeps_round_open(db, camp):
    r = approved(db, camp)
    sv.execute(db, camp, r); sv.advance(db, camp, 17); sv.evaluate_round(db, camp, r)
    fail_next(db, camp, *["rollback_failure"] * 4)
    with pytest.raises(sv.FlowError, match="still live"):
        sv.finish(db, camp, r, False, "me")
    assert r.state == "EVALUATING" and not db.scalars(select(StrategyMemory).where(StrategyMemory.campaign_id == camp.id)).all()
    sv.finish(db, camp, r, False, "me")
    assert r.state == "ROLLED_BACK"


def test_emergency_rollback_learns_nothing(db, camp):
    r = approved(db, camp)
    sv.execute(db, camp, r); sv.advance(db, camp, 2)
    sv.emergency_rollback(db, camp, r, "me", "site down")
    assert r.state == "ROLLED_BACK" and r.outcome is None and sv.beliefs(db, camp.workspace_id) == []


def test_recovery_after_restart(db, camp):
    r = sv.create_round(db, camp)
    r.state = "ANALYZING"; db.commit()
    sv.recover(db); assert r.state == "DATA_READY"
    sv.analyze_round(db, camp, r); sv.propose_round(db, camp, r)
    sv.review(db, camp, r, next(s for s in strategies(db, r) if s.action_type == "landing_page_fix"), True, "me")
    r.state = "EXECUTING"; db.commit()
    sv.recover(db); assert r.state == "APPROVED"            # nothing had reached the platform
    s = sv.approved_strategy(db, r)
    conn = store.connection(db, camp.id); d = store.open_mock(conn)
    key = f"r{r.id}-s{s.id}"
    d.execute_action("", {**sv.action_of(s), "design": "ab"}, key); store.save_mock(conn, d)
    db.add(ExecutionRecord(round_id=r.id, strategy_id=s.id, idempotency_key=key, environment="simulation", status="pending"))
    r.state = "EXECUTING"; db.commit()
    sv.recover(db); assert r.state == "OBSERVING"           # the change was live: adopt it, do not repeat it
    sv.advance(db, camp, 17); assert sv.evaluate_round(db, camp, r).is_final


# ------------------------------------------------------------------ sync
def test_sync_is_idempotent_and_revises_late_conversions(db, camp):
    f = PRESETS["ecommerce"].fields
    n = db.query(PerfRow).filter_by(campaign_id=camp.id).count()
    j = store.sync(db, camp, f)
    assert j.result == {"inserted": 0, "updated": 0, "unchanged": j.result["unchanged"]} and db.query(PerfRow).filter_by(campaign_id=camp.id).count() == n
    sv.advance(db, camp, 2, sync=False)
    j = store.sync(db, camp, f)
    assert j.result["inserted"] > 0 and j.result["updated"] > 0
    sv.advance(db, camp, 9, sync=False)
    assert store.sync(db, camp, f, "reconcile").result["matched"] is False
    store.sync(db, camp, f, "backfill")
    assert store.sync(db, camp, f, "reconcile").result["matched"] is True


def test_sync_failure_is_recorded_and_blocks_evaluation(db, camp):
    r = approved(db, camp)
    sv.execute(db, camp, r); sv.advance(db, camp, 17)
    fail_next(db, camp, *["rate_limit"] * 4)
    with pytest.raises(sv.FlowError, match="sync failed"):
        sv.evaluate_round(db, camp, r)
    conn = store.connection(db, camp.id)
    assert r.state == "OBSERVING" and conn.status == "degraded"
    fail_next(db, camp, "rate_limit")
    assert sv.evaluate_round(db, camp, r).is_final and conn.status == "connected"


def test_scheduler_runs_only_due_syncs(db, camp):
    from app.dsp import scheduler
    conn = store.connection(db, camp.id)
    conn.sync_interval_minutes, conn.next_sync_at = 60, scheduler.next_run(60); db.commit()
    before = conn.last_sync_at
    scheduler.run_due(); db.refresh(conn); assert conn.last_sync_at == before
    from datetime import datetime, timedelta, timezone
    conn.next_sync_at = datetime.now(timezone.utc) - timedelta(minutes=1); db.commit()
    assert scheduler.run_due() >= 1
    db.refresh(conn); assert conn.last_sync_at != before


# ------------------------------------------------------------------ agent boundary and validation


class Spy:
    name, model = "spy", "spy-1"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, req):
        self.seen.append(req)
        return LLMResponse(text=json.dumps(self.replies[min(len(self.seen), len(self.replies)) - 1]), provider="spy", model="spy-1")


def good(ctx_fact="F3"):
    return {"summary": "The KPI moved.", "hypotheses": [{"incident": "I1", "title": "Page issue", "explanation": f"It may be the page: {{{{{ctx_fact}}}}}.", "evidence": [ctx_fact], "alternative_explanations": ["Tracking"], "missing_evidence": ["Logs"], "confidence": "low"}],
            "strategies": [{"incident": "I1", "action_type": "landing_page_fix", "target": "mobile", "pct": None, "from_group": None, "to_group": None, "rationale": "Check the page first.", "evidence": [ctx_fact], "expected_effect": "Should help if the hypothesis holds."}]}


def test_hidden_simulator_state_never_reaches_the_model(db, camp):
    r = sv.create_round(db, camp); sv.analyze_round(db, camp, r)
    spy = Spy(good())
    sv.propose_round(db, camp, r, provider=spy)
    assert r.state == "PENDING_APPROVAL"
    blob = spy.seen[0].system + spy.seen[0].user + json.dumps(spy.seen[0].context, default=str)
    keys = {k for g in spy.seen[0].context["settings"] for k in g}
    assert keys == {"name", "device", "audience", "daily_budget", "bid", "status", "creative_age_days"}
    for w in ("dilution", "true_lift", "creative_q", "aud_size", "fatigue_scale", "learning_until", '"issues"'):
        assert w not in blob


@pytest.mark.parametrize("edit,check_name", [
    (lambda o: o["hypotheses"][0].update(explanation="ROAS fell because of a broken page."), "causal_claims"),
    (lambda o: o["hypotheses"][0].update(explanation="ROAS may have dropped by 87.3%."), "numbers"),
    (lambda o: o["hypotheses"][0].update(explanation="Add-to-cart rate increased, which may matter."), "directions"),
    (lambda o: o["strategies"][0].update(action_type="buy_followers"), "unsupported_actions"),
    (lambda o: o["strategies"][0].update(action_type="budget_change", target="campaign", pct=2.0), "unsupported_actions"),
    (lambda o: o["strategies"][0].update(evidence=["F999"]), "references"),
    (lambda o: o["hypotheses"][0].update(alternative_explanations=[]), "schema"),
])
def test_invalid_output_is_regenerated_once_then_blocked(db, camp, edit, check_name):
    r = sv.create_round(db, camp); sv.analyze_round(db, camp, r)
    bad = good(); edit(bad)
    spy = Spy(bad)
    sv.propose_round(db, camp, r, provider=spy)
    assert len(spy.seen) == 2 and "failed validation" in spy.seen[1].user
    assert r.state == "DIAGNOSED" and r.proposal["validation"]["checks"][check_name] and not strategies(db, r) and r.error
    sv.propose_round(db, camp, r, provider=Spy(bad, good()))       # a corrected second answer is accepted
    assert r.state == "PENDING_APPROVAL"


# ------------------------------------------------------------------ policy
def ctx(**kw):
    return PolicyContext(**{**dict(environment="simulation", can_write=True, can_rollback=True, observed_days=14, budgets={"a": 10000, "b": 8000}, groups=[{"name": "a"}, {"name": "b"}], bids={"a": 1.0}), **kw})


@pytest.mark.parametrize("action,over,cfg,rule", [
    ({"action_type": "budget_change", "target": "campaign", "params": {"pct": .25}}, {}, {}, "Daily budget"),
    ({"action_type": "budget_change", "target": "a", "params": {"pct": .4}}, {}, {"max_daily_budget": 99999}, "Change per action"),
    ({"action_type": "budget_change", "target": "a", "params": {"pct": .1}}, {"past_budget_changes": [.3, .2]}, {}, "Cumulative budget change"),
    ({"action_type": "bid_adjust", "target": "campaign", "params": {"pct": -.3}}, {"bids": {"a": .6}}, {}, "Bid limits"),
    ({"action_type": "audience_expand", "target": "a", "params": {"pct": .6}}, {}, {}, "Audience expansion"),
    ({"action_type": "creative_refresh", "target": "a"}, {}, {"emergency_stop": True}, "Emergency stop"),
    ({"action_type": "creative_refresh", "target": "a"}, {"environment": "live"}, {}, "Write permission"),
    ({"action_type": "creative_refresh", "target": "a"}, {"autonomy": "L1"}, {}, "Autonomy level"),
    ({"action_type": "creative_refresh", "target": "a"}, {"consecutive_failures": 2}, {}, "Circuit breaker"),
    ({"action_type": "creative_refresh", "target": "a"}, {"can_rollback": False}, {}, "Rollback available"),
    ({"action_type": "creative_refresh", "target": "a"}, {"experiment_running": True}, {}, "One change at a time"),
    ({"action_type": "creative_refresh", "target": "a"}, {"observed_days": 3}, {}, "Minimum observation window"),
    ({"action_type": "creative_refresh", "target": "a"}, {"days_since_last_change": 1}, {}, "Cooldown and learning period"),
    ({"action_type": "creative_refresh", "target": "a"}, {"actions_today": 1}, {}, "Actions per day"),
    ({"action_type": "creative_refresh", "target": "a"}, {"duplicate": True}, {}, "Duplicate action"),
    ({"action_type": "creative_refresh", "target": "a"}, {"failed_before": True}, {}, "Repeat of a failed strategy"),
])
def test_each_policy_rule_blocks(action, over, cfg, rule):
    assert check(action, ctx(**over), PolicyConfig(**cfg))["failed"] == [rule]


def test_policy_auto_approval_only_for_low_risk_l3_simulation():
    a = {"action_type": "creative_refresh", "target": "a"}
    assert check(a, ctx(autonomy="L3"), PolicyConfig())["auto_approvable"]
    assert not check(a, ctx(autonomy="L2"), PolicyConfig())["auto_approvable"]
    assert not check({"action_type": "budget_change", "target": "a", "params": {"pct": .1}}, ctx(autonomy="L3"), PolicyConfig())["auto_approvable"]


def test_policy_change_after_approval_blocks_execution(db, camp):
    r = approved(db, camp)
    sv.set_governance(db, camp.workspace_id, PolicyConfig(emergency_stop=True), "me")
    with pytest.raises(sv.FlowError, match="Emergency stop"):
        sv.execute(db, camp, r)
    assert r.state == "APPROVED" and not store.open_mock(store.connection(db, camp.id)).s["executions"]


# ------------------------------------------------------------------ learning
def mem(i, outcome, action="creative_refresh", bucket="default"):
    return {"evaluation_id": i, "business_type": "ecommerce", "action_type": action, "trigger_metric": "ctr", "param_bucket": bucket, "outcome": outcome}


def test_beliefs_are_evidence_gated_and_count_once():
    rows = [mem(1, "VALIDATED_POSITIVE"), mem(1, "VALIDATED_POSITIVE"), mem(2, "INCONCLUSIVE"), mem(3, "OBSERVATIONAL_ONLY"), mem(4, "GUARDRAIL_VIOLATION"), mem(5, "VALIDATED_NEGATIVE", bucket="large")]
    a, b = bl.build(rows)
    assert (a["successes"], a["failures"], a["not_counted"], a["mean"]) == (1, 1, 2, 0.5) and (b["param_bucket"], b["failures"]) == ("large", 1)
    assert bl.param_bucket("budget_change", {"pct": .2}) != bl.param_bucket("budget_change", {"pct": -.2})


def test_bandit_beats_random_and_offline_estimates_are_close():
    r = {p["policy"]: p["final_regret"] for p in bandit.simulate(rounds=80, seeds=10)["policies"]}
    assert r["thompson"] < r["random"]
    o = bandit.offline_evaluation()
    assert all(abs(e["error"]) < 0.04 for e in o["estimates"])


# ------------------------------------------------------------------ API
def test_api_demo_isolation_reports_and_truth(client, ws):
    h = {"X-Workspace": ws}
    c = client.post("/api/v2/demo/ecommerce", headers=h).json()
    d = client.get(f"/api/v2/campaigns/{c['id']}", headers=h).json()
    ts = d["timeline"]
    assert [t["round_number"] for t in ts] == [0, 1, 2, 3, 4, 5]
    assert [t["strategy"] and t["strategy"]["action_type"] for t in ts] == [None, "landing_page_fix", "audience_expand", "budget_reallocate", "creative_refresh", None]
    assert ts[1]["outcome"] == "VALIDATED_POSITIVE" and ts[2]["effect"]["lift"] < 0 and ts[2]["decision"] == "rollback"
    assert client.get(f"/api/v2/campaigns/{c['id']}").status_code == 404 and client.get("/api/v2/campaigns").json() != client.get("/api/v2/campaigns", headers=h).json()
    assert len(client.get(f"/api/v2/simulation/{c['id']}/truth", headers=h).json()["effects"]) == 4
    cmp = client.get(f"/api/v2/campaigns/{c['id']}/compare?a=1&b=2", headers=h).json()
    assert cmp["resolved"] == ["Add-to-cart rate"]
    for kind in ("lifecycle", "strategies", "executive", "round"):
        t = client.get(f"/api/v2/campaigns/{c['id']}/report?kind={kind}&round_number=1", headers=h).json()["markdown"]
        assert "SIMULATION" in t
    html = client.get(f"/api/v2/campaigns/{c['id']}/report?format=html", headers=h).text
    assert "<table>" in html and "<blockquote>" in html
    learn = client.get("/api/v2/learning", headers=h).json()
    assert len(learn["memory"]) == 4 and len(learn["versions"]) == sum(m["counted"] for m in learn["memory"])


def test_api_manual_loop_and_errors(client, ws):
    h = {"X-Workspace": ws}
    c = client.post("/api/v2/campaigns", json={"name": "x", "profile_key": "lead_generation", "seed": 3}, headers=h).json()
    assert client.put(f"/api/v2/campaigns/{c['id']}/autonomy", json={"autonomy": "L3"}, headers=h).status_code == 200
    r = client.post(f"/api/v2/campaigns/{c['id']}/rounds", json={}, headers=h).json()
    assert client.post(f"/api/v2/campaigns/{c['id']}/rounds", json={}, headers=h).status_code == 409
    assert client.post(f"/api/v2/rounds/{r['id']}/execute", headers=h).status_code == 409
    client.post(f"/api/v2/rounds/{r['id']}/analyze", headers=h)
    r = client.post(f"/api/v2/rounds/{r['id']}/propose", headers=h).json()
    assert r["state"] == "APPROVED" and any(s["approvals"] and s["approvals"][0]["reviewer"].startswith("policy-engine") for s in r["strategies"])
    assert client.get(f"/api/v2/rounds/{r['id']}/facts", headers=h).json()[0]["fact_id"].startswith("R0-F")
    assert client.post(f"/api/v2/rounds/{r['id']}/nonsense", headers=h).status_code == 404
    assert client.get("/api/v2/campaigns", headers={"X-Workspace": "../x"}).status_code == 422
    assert all(not p["write"] for p in client.get("/api/v2/dsp/platforms").json() if p["platform"] != "mock_dsp")


def upload(client, h, rows, **form):
    data = {"profile_key": "ecommerce", "name": "File", "mapping": json.dumps({k: k for k in rows[0]}), "confirmed": "true", **form}
    return client.post("/api/v2/mapping/import", files={"file": ("d.json", json.dumps(rows).encode(), "application/json")}, data=data, headers=h)


def file_rows(days, start=1, arm=None, lift=1.0):
    import random
    rnd, out = random.Random(start), []
    for d in range(start, start + days):
        for dev in ("mobile", "desktop"):
            for a in (["control", "treatment"] if arm else [None]):
                n = 1000 + rnd.randint(-50, 50)
                k = int(n * .05 * (lift if a != "control" else 1)) + rnd.randint(-4, 4)
                out.append({"date": f"2026-{1 + (d - 1) // 28:02d}-{1 + (d - 1) % 28:02d}", "device": dev, "impressions": n * 50, "clicks": n, "conversions": k, "spend": n * .5, "revenue": k * 60.0, **({"arm": a} if a else {})})
    return out


def test_uploaded_data_is_never_executed_and_only_observational(client, ws):
    h = {"X-Workspace": ws}
    client.get("/api/v2/profiles", headers=h)
    rows = file_rows(14) + file_rows(20, 15, lift=.6)
    assert upload(client, h, rows, confirmed="false").status_code == 422
    c = upload(client, h, rows).json()["campaign_id"]
    r = client.post(f"/api/v2/campaigns/{c}/rounds", json={}, headers=h).json()
    client.post(f"/api/v2/rounds/{r['id']}/analyze", headers=h)
    r = client.post(f"/api/v2/rounds/{r['id']}/propose", headers=h).json()
    s = next(s for s in r["strategies"] if s["action_type"] == "landing_page_fix")
    assert s["evaluation_plan"]["design"] == "observational"
    assert client.post(f"/api/v2/strategies/{s['id']}/review", json={"approve": True}, headers=h).status_code == 200
    assert client.post(f"/api/v2/rounds/{r['id']}/execute", headers=h).status_code == 422
    x = client.post(f"/api/v2/rounds/{r['id']}/execute", json={"start_date": "2026-02-07"}, headers=h).json()
    assert x["state"] == "OBSERVING" and x["execution"]["environment"] == "manual"
    assert upload(client, h, file_rows(20, 35), campaign_id=str(c)).status_code == 201
    x = client.post(f"/api/v2/rounds/{r['id']}/evaluate", headers=h).json()
    assert x["outcome"] == "OBSERVATIONAL_ONLY"
    assert client.post(f"/api/v2/rounds/{r['id']}/finish", json={"keep": True}, headers=h).status_code == 422       # needs a reason
    assert client.post(f"/api/v2/rounds/{r['id']}/finish", json={"keep": True, "reason": "Low risk"}, headers=h).json()["state"] == "INCONCLUSIVE"
    assert client.get("/api/v2/learning", headers=h).json()["beliefs"][0]["not_counted"] == 1


def test_profile_versions(client, ws):
    h = {"X-Workspace": ws}
    p = PRESETS["ecommerce"].model_dump()
    p["windows"]["baseline_days"] = 10
    assert client.post("/api/v2/profiles", json=p, headers=h).json()["version"] == 2
    p["primary_kpi"] = "nope"
    assert client.post("/api/v2/profiles", json=p, headers=h).status_code == 422
    assert next(x for x in client.get("/api/v2/profiles", headers=h).json() if x["profile_key"] == "ecommerce")["version"] == 2




@pytest.mark.parametrize("key,action", [("app_acquisition", "landing_page_fix"), ("lead_generation", "landing_page_fix"), ("brand_awareness", "creative_refresh")])
def test_other_business_demos_complete(client, ws, key, action):
    h = {"X-Workspace": ws}
    c = client.post(f"/api/v2/demo/{key}", headers=h).json()
    ts = client.get(f"/api/v2/campaigns/{c['id']}", headers=h).json()["timeline"]
    assert [t["round_number"] for t in ts] == [0, 1, 2] and ts[1]["strategy"]["action_type"] == action and ts[1]["effect"]["is_final"]
    truth = client.get(f"/api/v2/simulation/{c['id']}/truth", headers=h).json()["effects"][0]
    assert (truth["estimate"] < 0) == (truth["true_lift"] < 0) and c["last_outcome"] == ts[1]["outcome"]


def test_integration_endpoints(client, ws):
    h = {"X-Workspace": ws}
    c = client.post("/api/v2/campaigns", json={"name": "x", "profile_key": "ecommerce", "scenario": "healthy"}, headers=h).json()["id"]
    assert client.post(f"/api/v2/simulation/{c}/fail", json={"kind": "rate_limit", "times": 2}, headers=h).json()["queued"] == ["rate_limit"] * 2
    j = client.post(f"/api/v2/campaigns/{c}/sync", json={"mode": "incremental"}, headers=h).json()
    assert j["status"] == "succeeded" and j["attempts"] == 3
    s = client.put(f"/api/v2/campaigns/{c}/schedule", json={"interval_minutes": 60}, headers=h).json()
    assert s["next_sync_at"] and s["scheduler_enabled"] is False
    client.post(f"/api/v2/simulation/{c}/advance", json={"days": 2}, headers=h)
    conn = client.get("/api/v2/dsp/connections", headers=h).json()[0]
    assert "sim_store" not in conn and conn["jobs"][0]["result"]["inserted"] > 0
    cfg = client.get("/api/v2/governance", headers=h).json()["config"]
    assert client.put("/api/v2/governance", json={"config": {**cfg, "emergency_stop": True}}, headers=h).json()["version"] == 1
    assert client.get("/api/v2/audit", headers=h).json()[0]["event"] == "policy.changed"
    assert client.post("/api/v2/simulation/999999/advance", json={"days": 1}, headers=h).status_code == 404
