"""V2 phase 4: simulator and Mock DSP connector."""
import copy
from datetime import date, timedelta

import pandas as pd
import pytest

from app.business.metric_graph import MetricGraph, compute, totals
from app.business.profiles import PRESETS
from app.dsp import simulator as sim
from app.dsp.connectors import ApiTimeout, ApiUnavailable, ConnectorError, MockDSP, RateLimited

S = date(2026, 1, 5)
FIX = {"action_type": "landing_page_fix", "target": "mobile", "params": {}}


def dsp(bt="ecommerce", seed=1, days=0, **kw):
    d = MockDSP(MockDSP.new_store(sim.new_world(bt, seed, S, **kw), "c", "c1"))
    d.advance(days)
    return d


def frame(d, a=0, b=999):
    return pd.DataFrame(d.get_performance_metrics("c1", S + timedelta(a), S + timedelta(b)))


@pytest.mark.parametrize("bt", list(sim.BUSINESS))
def test_reproducible_and_consistent_with_profile(bt):
    a, b, c = dsp(bt, 3, 10), dsp(bt, 3, 10), dsp(bt, 4, 10)
    assert a.s["rows"] == b.s["rows"] != c.s["rows"]
    p, df = PRESETS[bt], frame(a)
    v = compute(p, totals(df, p.fields))
    assert v[p.primary_kpi] and MetricGraph(p, [f for f in p.fields if f in df]).identity_errors(v) == []


def test_advance_in_steps_equals_advance_at_once():
    a, b = dsp(days=9), dsp(days=4)
    b.advance(5)
    assert a.s["rows"] == b.s["rows"]


def test_conversions_arrive_late_and_are_revised():
    d = dsp(days=5)
    last = (S + timedelta(4)).isoformat()
    first = frame(d).query("date == @last")["conversions"].sum()
    d.advance(5)
    later = frame(d).query("date == @last")["conversions"].sum()
    assert first < later and 0.5 < first / later < 0.75


def test_issue_fatigue_and_diminishing_returns():
    d = dsp(days=28, issues=[{"day": 14, "field": "add_to_cart", "device": "mobile", "mult": 0.6}])
    m = frame(d).query("device == 'mobile'").assign(post=lambda x: x["date"] >= (S + timedelta(14)).isoformat()).groupby("post")[["add_to_cart", "clicks", "impressions"]].sum()
    r = m["add_to_cart"] / m["clicks"]
    assert r[True] / r[False] == pytest.approx(0.6, abs=0.05)
    assert m["clicks"][True] / m["impressions"][True] < m["clicks"][False] / m["impressions"][False]
    w = sim.new_world("ecommerce", 1, S)
    big = copy.deepcopy(w)
    for g in big["groups"]:
        g["budget"] *= 2
    imp = lambda x: sum(r["impressions"] for r in sim.step(x, True))  # noqa: E731
    assert imp(big) < 1.9 * imp(w)


def test_true_lift_signs():
    w = dsp(days=28, issues=[{"day": 14, "field": "add_to_cart", "device": "mobile", "mult": 0.6}]).world
    roas = PRESETS["ecommerce"].metric("roas").formula
    assert sim.true_lift(w, FIX, "ab", 14, roas) == pytest.approx(1 / 0.6 - 1, abs=0.08)
    assert sim.true_lift(w, {"action_type": "audience_expand", "target": "Prospecting Mobile", "params": {"pct": .4}}, "ab", 14, roas) < -0.1
    assert sim.true_lift(w, {"action_type": "budget_change", "target": "campaign", "params": {"pct": .3}}, "geo", 14, roas) < 0


def test_execution_is_idempotent_and_reversible():
    d = dsp(days=10)
    before = copy.deepcopy(d.world["groups"])
    a = d.execute_action("c1", {**FIX, "design": "ab"}, "k1")
    assert d.execute_action("c1", {**FIX, "design": "ab"}, "k1")["duplicate"] and len(d.s["executions"]) == 1
    assert d.validate_action("c1", FIX) and a["status"] == "running"
    d.advance(3)
    assert set(frame(d, 10)["arm"]) == {"control", "treatment", "all"}
    d.rollback_action("c1", "k1")
    assert d.get_execution_status("c1", "k1")["status"] == "rolled_back"
    assert [g["landing"] for g in d.world["groups"]] == [g["landing"] for g in before] and not any(g.get("landing_fixed") for g in d.world["groups"])


def test_injected_failures():
    d = dsp(days=2)
    d.s["fail_next"] = ["rate_limit", "timeout", "unavailable"]
    for e in (RateLimited, ApiTimeout, ApiUnavailable):
        with pytest.raises(e):
            d.get_campaigns()
    d.s["fail_next"] = ["timeout_after_commit"]
    with pytest.raises(ApiTimeout):
        d.execute_action("c1", {**FIX, "design": "ab"}, "k")
    assert d.get_execution_status("c1", "k")["status"] == "running"  # applied although the call failed
    d.s["fail_next"] = ["rollback_failure"]
    with pytest.raises(ApiUnavailable):
        d.rollback_action("c1", "k")
    assert d.world["experiment"]


@pytest.mark.parametrize("a", [{"action_type": "delete_account", "target": "campaign"}, {"action_type": "budget_change", "target": "campaign", "params": {"pct": 9}},
                               {"action_type": "creative_refresh", "target": "nope"}, {"action_type": "budget_reallocate", "target": "campaign", "params": {"from": "x", "to": "x", "pct": .1}}])
def test_invalid_actions(a):
    with pytest.raises(ConnectorError):
        dsp(days=1).execute_action("c1", a, "k")
