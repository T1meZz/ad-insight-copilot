"""V2 phase 3: known answers, plus simulated false-positive rate and interval coverage."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.business.profiles import PRESETS
from app.experiments import ab, did
from app.experiments.decision import DecisionInput, decide

E = PRESETS["ecommerce"]
CVR, ROAS = E.metric("cvr"), E.metric("roas")
D0 = date(2026, 1, 1)


def ab_frame(rng, lift=0.0, days=12, geos=8, base=0.04, clicks=600):
    rows = []
    for d in range(days):
        for g in range(geos):
            shock = rng.lognormal(0, 0.15)                 # shared by both arms
            for arm in ("control", "treatment"):
                n = int(rng.poisson(clicks))
                p = min(base * (1 + 0.3 * (g % 3 - 1)) * shock * (1 + (lift if arm == "treatment" else 0)), 1)
                k = int(rng.binomial(n, p))
                rows.append((D0 + timedelta(d), f"g{g}", arm, n * 2, n, k, n * 1.0, k * 50 * rng.lognormal(0, 0.1)))
    return pd.DataFrame(rows, columns=["date", "geo", "arm", "users", "clicks", "conversions", "spend", "revenue"])


def did_frame(rng, lift=0.0, trend=0.0, geos=12, days=28, common=0.0):
    rows = []
    for g in range(geos):
        lvl, t = rng.lognormal(0, 0.2), g < geos // 2
        for d in range(days):
            f = lvl * (1 + (common if d >= days // 2 else 0)) * (1 + (lift if t and d >= days // 2 else 0)) * np.exp(trend * d if t else 0)
            n = int(rng.poisson(2000))
            rows.append((D0 + timedelta(d), f"g{g}", n, int(rng.binomial(n, min(0.05 * f, 1)))))
    return pd.DataFrame(rows, columns=["date", "geo", "clicks", "conversions"]), [f"g{g}" for g in range(geos // 2)], D0 + timedelta(days // 2)


def test_sample_size_matches_published_value():
    assert ab.sample_size_proportion(0.10, 0.20) == pytest.approx(3841, abs=2)  # 10% vs 12%, 80% power
    with pytest.raises(ValueError):
        ab.sample_size_proportion(0.9, 0.5)


def test_srm_holm_and_alpha_spending():
    assert not ab.srm(10000, 10050)["mismatch"] and ab.srm(10000, 11000)["mismatch"]
    assert ab.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert ab.obrien_fleming_alpha(1) == pytest.approx(0.05) and ab.obrien_fleming_alpha(0.5) == pytest.approx(0.0056, abs=2e-4)
    assert ab.power_from_se(0.0, 1) == pytest.approx(0.05) and ab.power_from_se(2.8016, 1) == pytest.approx(0.8, abs=0.001)


def test_jackknife_equals_delta_method():
    df = ab_frame(np.random.default_rng(1), 0.1)
    r = ab.compare(df, CVR)
    p = df.pivot_table(index=["geo", "date"], columns="arm", values=["clicks", "conversions"], aggfunc="sum")
    z = {}
    for a in ("control", "treatment"):
        n, k = p["clicks"][a], p["conversions"][a]
        z[a] = (k - k.sum() / n.sum() * n) / k.sum()
    se = np.sqrt(((z["treatment"] - z["control"]) ** 2).sum())
    assert r["se_log"] == pytest.approx(se, rel=0.03)


def test_ab_false_positive_rate_and_coverage():
    rng = np.random.default_rng(7)
    null = [ab.compare(ab_frame(rng), ROAS)["p_value"] < 0.05 for _ in range(200)]
    assert 0.01 <= np.mean(null) <= 0.10
    hit = [(lambda r: r["ci_low"] <= 0.15 <= r["ci_high"])(ab.compare(ab_frame(rng, 0.15), CVR)) for _ in range(150)]
    assert np.mean(hit) >= 0.90


def test_did_recovers_effect_despite_common_shock():
    df, t, s = did_frame(np.random.default_rng(3), 0.2, common=-0.3)
    r = did.estimate(df, CVR, t, s)
    assert r["ci_low"] < 0.2 < r["ci_high"] and r["p_value"] < 0.01 and r["p_permutation"] < 0.01 and r["pretrend"]["passed"]
    assert r["treatment_post"] < r["treatment_pre"]  # a before/after comparison would have called this a failure
    assert {e["period"] for e in r["event_study"]} == {"pre", "post"}


def test_did_false_positive_rate():
    rng = np.random.default_rng(11)
    ps = []
    for _ in range(150):
        df, t, s = did_frame(rng, days=14)
        ps.append(did.estimate(df, CVR, t, s)["p_value"])
    assert 0.01 <= np.mean(np.array(ps) < 0.05) <= 0.10


def test_did_flags_diverging_pretrends_and_few_units():
    df, t, s = did_frame(np.random.default_rng(5), trend=0.03)
    assert did.estimate(df, CVR, t, s)["pretrend"]["passed"] is False
    df, t, s = did_frame(np.random.default_rng(5), geos=4)
    assert did.estimate(df, CVR, t, s)["lift"] is None


def test_staggered_adoption():
    rng, rows = np.random.default_rng(2), []
    adopt = {f"g{i}": (D0 + timedelta(8) if i < 4 else D0 + timedelta(16) if i < 8 else None) for i in range(14)}
    for g, a in adopt.items():
        for d in range(24):
            day = D0 + timedelta(d)
            n = 5000
            rows.append((day, g, n, int(rng.binomial(n, 0.05 * (1.25 if a and day >= a else 1) * (1 + 0.01 * d)))))
    r = did.staggered(pd.DataFrame(rows, columns=["date", "geo", "clicks", "conversions"]), CVR, adopt)
    assert r["cohorts"] == 2 and r["ci_low"] < 0.25 < r["ci_high"] and r["ci_low"] > 0


BASE = dict(method="ab_test", lift=0.1, p_value=0.001, planned_days=14, observed_days=14)


@pytest.mark.parametrize("over,want", [
    ({}, "VALIDATED_POSITIVE"), ({"lift": -0.1}, "VALIDATED_NEGATIVE"), ({"direction": "lower"}, "VALIDATED_NEGATIVE"), ({"direction": "lower", "lift": -0.1}, "VALIDATED_POSITIVE"),
    ({"p_value": 0.2}, "INCONCLUSIVE"), ({"observed_days": 7}, "INCONCLUSIVE"), ({"maturity": 0.8}, "INCONCLUSIVE"), ({"srm_mismatch": True}, "INCONCLUSIVE"),
    ({"method": "did", "pretrend_passed": False}, "INCONCLUSIVE"), ({"method": "did", "permutation_p": 0.2}, "INCONCLUSIVE"), ({"method": "did", "permutation_p": 0.01}, "VALIDATED_POSITIVE"),
    ({"method": "observational"}, "OBSERVATIONAL_ONLY"), ({"lift": None}, "INCONCLUSIVE"),
    ({"guardrails": [{"metric_name": "CPA", "status": "violated"}]}, "GUARDRAIL_VIOLATION"),
    ({"guardrails": [{"metric_name": "CPA", "status": "violated"}], "observed_days": 7}, "GUARDRAIL_VIOLATION"),
    ({"guardrails": [{"metric_name": "CPA", "status": "violated"}], "srm_mismatch": True}, "INCONCLUSIVE"),
])
def test_decisions(over, want):
    r = decide(DecisionInput(**{**BASE, **over}))
    assert r["outcome"] == want and r["reasons"]


def test_small_effect_is_not_business_significant():
    assert decide(DecisionInput(**{**BASE, "lift": 0.01}))["business_significant"] is False


def test_guardrails():
    df = ab_frame(np.random.default_rng(4), -0.3, clicks=1500)
    r = [ab.compare(df, E.metric(m)) for m in ("cvr", "cpc")]
    g = ab.guardrail_status(r, {"cvr": 0.1, "cpc": 0.1}, {"cvr": "higher", "cpc": "lower"})
    assert g[0]["status"] == "violated" and g[1]["status"] in ("ok", "unknown")
