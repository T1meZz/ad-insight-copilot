"""V2 phase 1: formulas, profiles, metric graph, attribution, mapping, capability."""
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from app.business import capability, formula as fx, mapping as mp
from app.business.metric_graph import MetricGraph, compute, mix_rate, sequential_contributions, shapley, totals
from app.business.profiles import PRESETS, BusinessProfile
from app.core.ingestion import IngestionError

ECOM = PRESETS["ecommerce"]


@pytest.mark.parametrize("bad", ["__import__('os').system('x')", "a.b", "a[0]", "f(a)", "a ** 9999", "a if b else c", "lambda: 1", "'x'", "a and b", "", "a +", "x" * 400, "True"])
def test_unsafe_or_invalid_formulas_are_rejected(bad):
    with pytest.raises(fx.FormulaError):
        fx.parse(bad)


def test_formula_values_and_zero_division():
    assert fx.evaluate("1000 * a / (b - 1)", {"a": 3, "b": 4}) == 1000
    assert fx.evaluate("a / b", {"a": 3, "b": 0}) is None
    assert fx.evaluate("a / b", {"a": 3}) is None


SUMS = {
    "ecommerce": dict(impressions=1e6, clicks=2e4, add_to_cart=4e3, orders=1e3, conversions=800, spend=1e4, revenue=4e4),
    "app_acquisition": dict(impressions=1e6, clicks=2e4, installs=4e3, activations=2e3, retained_d1=1500, retained_d7=700, retained_d30=300, payers=100, spend=1e4, revenue=9e3),
    "lead_generation": dict(impressions=1e6, clicks=2e4, leads=1e3, qualified_leads=400, contracts=40, spend=1e4),
    "brand_awareness": dict(impressions=1e6, reach=4e5, video_views=3e5, engagements=2e4, spend=1e4, lift_exposed_yes=300, lift_exposed_n=1000, lift_control_yes=250, lift_control_n=1000),
}


@pytest.mark.parametrize("key", list(PRESETS))
def test_every_decomposition_equals_its_direct_formula(key):
    p = PRESETS[key]
    v = compute(p, SUMS[key])
    assert all(x is not None for x in v.values())
    assert MetricGraph(p, p.fields).identity_errors(v) == []


def test_known_formulas():
    e, g, l = (compute(PRESETS[k], SUMS[k]) for k in ("ecommerce", "app_acquisition", "lead_generation"))
    assert e["roas"] == pytest.approx(1000 * e["ctr"] * e["cvr"] * e["aov"] / e["cpm"]) == 4
    assert g["cpi"] == pytest.approx(g["cpm"] / (1000 * g["ctr"] * g["install_rate"])) == 2.5
    assert l["cac"] == pytest.approx(l["cpl"] / (l["qualified_rate"] * l["close_rate"])) == 250


def _custom(**over):
    d = ECOM.model_dump()
    d.update(over)
    return BusinessProfile.model_validate(d)


def test_custom_profile_validation():
    ok = _custom(profile_key="subscriptions", name="Subscriptions", business_type="custom")
    assert ok.profile_key == "subscriptions"
    ms = ECOM.model_dump()["metrics"]
    cyc = [dict(m, decomposition="roas / 2") if m["metric_id"] == "ctr" else m for m in ms]
    with pytest.raises(ValidationError, match="Circular"):
        _custom(metrics=cyc)
    with pytest.raises(ValidationError, match="unknown fields"):
        _custom(metrics=[dict(m, formula="clicks / nope") if m["metric_id"] == "ctr" else m for m in ms])
    with pytest.raises(ValidationError):
        _custom(metrics=[dict(m, formula="open('x')") if m["metric_id"] == "ctr" else m for m in ms])
    with pytest.raises(ValidationError, match="primary_kpi"):
        _custom(primary_kpi="vibes")


def test_graph_adapts_to_the_data():
    basic = MetricGraph(ECOM, ["impressions", "clicks", "spend"])
    assert set(basic.metrics) == {"cpm", "ctr", "cpc"} and basic.missing["roas"] == ["revenue"]
    mid = MetricGraph(ECOM, ["impressions", "clicks", "spend", "conversions", "revenue"])
    assert mid.leaves("roas") == ["aov", "cpm", "ctr", "cvr"]          # no funnel detail: CVR is a leaf
    full = MetricGraph(ECOM, ECOM.fields)
    assert {"atc_rate", "order_rate", "payment_rate"} <= set(full.leaves("roas"))
    assert full.path("atc_rate", "roas") == ["atc_rate", "cvr", "roas"]
    assert {"cvr", "cpa", "roas"} == set(full.downstream("atc_rate"))


def test_shapley_is_exact_and_order_free():
    g = MetricGraph(ECOM, ["impressions", "clicks", "spend", "conversions", "revenue"])
    b = compute(ECOM, dict(impressions=1e6, clicks=2e4, conversions=800, spend=1e4, revenue=4e4))
    c = compute(ECOM, dict(impressions=1e6, clicks=1.6e4, conversions=480, spend=1.2e4, revenue=2.4e4))
    s = shapley(g, "roas", b, c)
    assert sum(d["contribution"] for d in s["drivers"]) == pytest.approx(c["roas"] - b["roas"])
    assert next(d for d in s["drivers"] if d["metric_id"] == "aov")["contribution"] == pytest.approx(0, abs=1e-9)
    orders = sequential_contributions(g, "roas", b, c)
    cv = [o["cvr"] for o in orders.values()]
    assert max(cv) - min(cv) > 0.1                                     # a single order would be arbitrary
    d = next(d for d in s["drivers"] if d["metric_id"] == "cvr")
    assert d["contribution"] == pytest.approx(np.mean(cv)) and d["min_marginal"] <= d["contribution"] <= d["max_marginal"]


def test_mix_shift_is_not_called_a_performance_drop():
    mk = lambda m, d: pd.DataFrame({"device": ["mobile", "desktop"], "clicks": [m, d], "conversions": [m * 0.02, d * 0.06]})  # noqa: E731
    r = mix_rate(mk(500, 500), mk(900, 100), "device", "conversions", "clicks")
    assert r["rate_effect"] == pytest.approx(0) and r["mix_effect"] == pytest.approx(r["total_change"]) and r["total_change"] < 0


def test_volumes_are_compared_per_day():
    from datetime import date
    from app.rounds.analysis import analyze
    rows = [dict(date=date(2026, 1, 1 + d), impressions=1000 + d % 3, clicks=20, add_to_cart=5, orders=3, conversions=2, spend=10.0, revenue=100.0) for d in range(25)]
    a = analyze(pd.DataFrame(rows), ECOM, (date(2026, 1, 1), date(2026, 1, 14)), (date(2026, 1, 15), date(2026, 1, 25)))
    assert next(m for m in a["metrics"] if m["metric_id"] == "gmv")["change"] == pytest.approx(0)


def test_identity_check_catches_inconsistent_denominators():
    v = compute(ECOM, SUMS["ecommerce"])
    v["cvr"] *= 1.2  # as if CVR came from another attribution window
    assert {"cvr", "roas", "cpa"} <= {e["metric_id"] for e in MetricGraph(ECOM, ECOM.fields).identity_errors(v)}


def test_capability_reduces_scope_when_data_is_missing():
    df = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=30), "impressions": 100, "clicks": 5, "spend": 1.0})
    a = capability.assess(df, ECOM)
    caps = {c["key"]: c["supported"] for c in a["capabilities"]}
    assert a["scope"] == "reduced" and set(a["available_metrics"]) == {"cpm", "ctr", "cpc"}
    assert caps["anomaly"] and not caps["primary_kpi"] and not caps["ab_test"] and not caps["did"] and not caps["drilldown"]
    assert "revenue" in a["missing_fields"] and any("roas" in s for s in a["suggestions"])


RAW = pd.DataFrame({"Day": ["2026-01-01", "2026-01-02", "bad"], "Impr": ["1,000", "2000", "10"], "Link Clicks": ["10", "20", "1"], "Cost": ["$5", "$6", "1"], "Clicks (all)": [1, 2, 3], "Reach": [5, 6, 7]})


def test_mapping_suggest_validate_apply():
    s = mp.suggest(list(RAW.columns), ECOM)
    assert (s["date"], s["impressions"], s["clicks"], s["spend"], s["revenue"]) == ("Day", "Impr", "Link Clicks", "Cost", None)
    df, rep = mp.apply(RAW, s, ECOM, mp.MappingMeta())
    assert len(df) == 2 and df["impressions"].sum() == 3000 and rep["issues"][0]["code"] == "invalid_date"


@pytest.mark.parametrize("change,meta,needle", [
    ({"clicks": "All Clicks"}, {}, "cannot be used as clicks"), ({"impressions": "Reach"}, {}, "counts people"),
    ({"clicks": "Impr"}, {}, "already mapped"), ({"spend": None}, {}, "required"), ({}, {"currency": "EUR"}, "exchange rate"),
    ({}, {"attribution_window": "1d_view"}, "Attribution window"), ({}, {"timezone": "Asia/Shanghai"}, "cannot be converted"), ({}, {"click_type": "all"}, "link clicks"),
])
def test_mapping_blocks_semantic_mismatches(change, meta, needle):
    raw = RAW.rename(columns={"Clicks (all)": "All Clicks"})
    m = {**mp.suggest(list(raw.columns), ECOM), **change}
    errs = mp.validate(m, list(raw.columns), ECOM, mp.MappingMeta(**meta))
    assert any(needle in e["message"] for e in errs), errs
    with pytest.raises(IngestionError):
        mp.apply(raw, m, ECOM, mp.MappingMeta(**meta))


def test_mapping_json_and_fx():
    df = mp.read_any(b'{"data": [{"date": "2026-01-01", "impressions": 100, "cost": 10}]}', "api.json")
    out, _ = mp.apply(df, mp.suggest(list(df.columns), ECOM), ECOM, mp.MappingMeta(currency="EUR", fx_rate_to_profile=1.1))
    assert out["spend"].iloc[0] == pytest.approx(11)
    with pytest.raises(IngestionError):
        mp.read_any(b"[]", "x.json")
