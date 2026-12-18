"""Anomaly detection: handcrafted series with known answers, demo ground truth, API."""
from dataclasses import asdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.core import anomaly as an
from app.core import demo_data as dd
from app.eval.anomaly_eval import evaluate

START = date(2026, 1, 1)


def series(days=60, impressions=100_000, ctr=0.02, cvr=0.05, cpc=1.0, aov=50.0, seed=0, campaign="X1",
           device_split=None, mutate=None):
    """Daily rows for one campaign with mild noise. mutate(day, row_dict) can alter a day."""
    rng = np.random.default_rng(seed)
    rows = []
    for t in range(days):
        segs = device_split or {"all": 1.0}
        for dev, share in segs.items():
            imp = int(impressions * share * rng.lognormal(0, 0.03))
            r = {"day": t, "device": dev, "ctr": ctr * rng.lognormal(0, 0.03), "cvr": cvr * rng.lognormal(0, 0.03),
                 "cpc": cpc * rng.lognormal(0, 0.03), "impressions": imp}
            if mutate:
                mutate(t, r)
            clicks = int(r["impressions"] * r["ctr"])
            conv = int(round(clicks * r["cvr"]))
            spend = clicks * r["cpc"]
            rows.append({"date": START + timedelta(days=t), "campaign_id": campaign, "campaign_name": f"{campaign} name",
                         "device": dev, "ad_group": None, "region": None, "channel": None, "objective": None,
                         "impressions": r["impressions"], "clicks": clicks, "conversions": r.get("conv_override", conv),
                         "spend": spend, "revenue": r.get("conv_override", conv) * aov})
    return pd.DataFrame(rows)


def by_metric(found):
    return {(a.metric, a.anomaly_type): a for a in found}


# ---------------------------------------------------------------- handcrafted
def test_flat_series_has_no_anomalies():
    assert an.detect(series()) == []


def test_level_shift_cvr_drop_is_found_with_correct_window_and_change():
    df = series(mutate=lambda t, r: r.update(cvr=r["cvr"] * 0.6) if t >= 40 else None)
    found = by_metric(an.detect(df))
    a = found[("cvr", "level_shift")]
    assert a.direction == "down"
    assert abs((a.window_start - (START + timedelta(days=40))).days) <= 2
    assert a.window_end == START + timedelta(days=59)
    assert a.change_pct == pytest.approx(-0.4, abs=0.05)
    assert a.p_value < 0.001
    assert a.severity == "high"
    assert ("cpa", "level_shift") in found  # CPA rises as a consequence
    assert found[("cvr", "level_shift")].is_primary  # CVR is upstream of CPA


def test_small_drift_below_threshold_ignored():
    df = series(mutate=lambda t, r: r.update(cvr=r["cvr"] * 0.9) if t >= 40 else None)  # -10% < 20% threshold
    assert ("cvr", "level_shift") not in by_metric(an.detect(df))


def test_improvements_are_not_reported():
    df = series(mutate=lambda t, r: r.update(cvr=r["cvr"] * 1.6) if t >= 40 else None)
    assert an.detect(df) == []


def test_overpacing_spike():
    df = series(mutate=lambda t, r: r.update(impressions=r["impressions"] * 3) if t in (45, 46) else None)
    a = by_metric(an.detect(df))[("spend", "overpacing")]
    assert (a.window_start, a.window_end) == (START + timedelta(days=45), START + timedelta(days=46))
    assert a.change_pct == pytest.approx(2.0, abs=0.2)
    assert a.est_impact["excess_spend"] > 0
    assert a.severity == "high"


def test_zero_conversion_rule_and_poisson_p():
    df = series(mutate=lambda t, r: r.update(conv_override=0) if t in (30, 31, 32) else None)
    a = by_metric(an.detect(df))[("conversions", "zero_conversion")]
    assert (a.window_start, a.window_end) == (START + timedelta(days=30), START + timedelta(days=32))
    # expected ≈ 3 days × 100k × 2% × 5% = 300 conversions
    assert a.est_impact["lost_conversions"] == pytest.approx(300, rel=0.1)
    assert a.p_value < 1e-100
    assert a.severity == "high" and a.is_primary


def test_zero_conversions_on_tiny_volume_not_flagged():
    df = series(impressions=2000, mutate=lambda t, r: r.update(conv_override=0) if t == 30 else None)  # λ ≈ 2 < 5
    assert ("conversions", "zero_conversion") not in by_metric(an.detect(df))


def test_volume_gate_skips_low_traffic():
    df = series(impressions=1000, mutate=lambda t, r: r.update(ctr=r["ctr"] * 0.3) if t >= 40 else None)
    assert ("ctr", "level_shift") not in by_metric(an.detect(df))  # < 2000 impressions/day


def test_roas_skipped_without_revenue():
    df = series(mutate=lambda t, r: r.update(cvr=r["cvr"] * 0.5) if t >= 40 else None)
    df["revenue"] = np.nan
    assert all(a.metric != "roas" for a in an.detect(df))


def test_impact_hand_computed():
    d = pd.DataFrame({
        "campaign_id": "X", "campaign_name": "X",
        "date": [START + timedelta(days=i) for i in range(4)],
        "impressions": [1000] * 4, "clicks": [100] * 4, "conversions": [10, 10, 5, 5],
        "spend": [100.0] * 4, "revenue": [500.0, 500.0, 250.0, 250.0],
    })
    a = an.DetectedAnomaly("X", "X", "cpa", "up", "level_shift", START + timedelta(days=2), START + timedelta(days=3),
                           START, START + timedelta(days=1), 10.0, 20.0, 1.0, None, None, "test")
    imp = an.estimate_impact(a, d)
    assert imp["window_spend"] == 200.0
    assert imp["excess_spend"] == 100.0  # 200 spend − 10 conv × $10 baseline CPA
    a.metric = "cvr"
    assert an.estimate_impact(a, d)["lost_conversions"] == 10.0  # 200 clicks × 10% − 10
    a.metric = "roas"
    assert an.estimate_impact(a, d)["lost_revenue"] == 500.0  # 200 × 5.0 − 500


def test_attribution_concentrated_vs_proportional():
    split = {"mobile": 0.6, "desktop": 0.4}
    conc = series(device_split=split, mutate=lambda t, r: r.update(cvr=r["cvr"] * 0.4) if t >= 40 and r["device"] == "mobile" else None)
    a = by_metric(an.detect(conc))[("cvr", "level_shift")]
    dev = a.contributions["device"]
    assert dev["top_segment"] == "mobile" and dev["concentrated"] is True
    mob = next(s for s in dev["segments"] if s["segment"] == "mobile")
    assert mob["contribution_share"] > 0.9

    prop = series(device_split=split, mutate=lambda t, r: r.update(cvr=r["cvr"] * 0.5) if t >= 40 else None)
    b = by_metric(an.detect(prop))[("cvr", "level_shift")]
    assert b.contributions["device"]["concentrated"] is False  # everyone dropped equally


def test_incident_grouping_one_primary_per_incident():
    df = series(mutate=lambda t, r: r.update(ctr=r["ctr"] * 0.5) if t >= 40 else None)
    found = an.detect(df)
    keys = {a.incident_key for a in found}
    assert len(keys) == 1
    prim = [a for a in found if a.is_primary]
    assert len(prim) == 1 and prim[0].metric == "ctr"


# ---------------------------------------------------------------- demo ground truth
@pytest.fixture(scope="module")
def demo_found():
    df, truth = dd.generate()
    return an.detect(df), [asdict(t) for t in truth]


def test_demo_all_injected_anomalies_detected(demo_found):
    found, truth = demo_found
    r = evaluate(found, truth)
    assert r["recall"] == 1.0
    assert r["false_positive_incidents"] == 0  # on the tuning seed; see held-out script for the honest number


def test_demo_primary_metrics(demo_found):
    found, _ = demo_found
    prim = {a.campaign_id: (a.metric, a.anomaly_type) for a in found if a.is_primary}
    assert prim["C03"][0] == "cvr"
    assert prim["C07"][0] == "ctr"
    assert prim["C10"] == ("spend", "overpacing")
    assert prim["C05"] == ("conversions", "zero_conversion")
    assert prim["C12"][0] == "cpm"


def test_demo_root_cause_only_where_injected(demo_found):
    found, _ = demo_found
    for a in found:
        conc = a.contributions.get("device", {}).get("concentrated")
        if a.campaign_id == "C03":
            assert conc is True and a.contributions["device"]["top_segment"] == "mobile"
        else:
            assert not conc, (a.campaign_id, a.metric)


def test_eval_counts_false_positives():
    fake = an.DetectedAnomaly("C99", "n", "cpa", "up", "level_shift", date(2026, 2, 1), date(2026, 2, 5),
                              date(2026, 1, 1), date(2026, 1, 31), 1, 2, 1, None, None, "t", incident_key="C99:x")
    r = evaluate([fake], [asdict(t) for t in dd.INJECTED])
    assert r["recall"] == 0 and r["precision"] == 0 and r["false_positive_incidents"] == 1


# ---------------------------------------------------------------- API
@pytest.fixture()
def demo_id(client):
    return client.post("/api/datasets/demo").json()["dataset"]["id"]


def test_api_lists_anomalies_after_demo_load(client, demo_id):
    r = client.get("/api/anomalies", params={"dataset_id": demo_id}).json()
    assert r["run"]["anomaly_count"] == len(r["anomalies"]) > 0
    first = r["anomalies"][0]
    assert first["severity"] == "high" and first["fact_id"].startswith("F-A-")
    assert {"baseline_start", "contributions", "related_ids", "method"} <= set(first)
    prim = client.get("/api/anomalies", params={"dataset_id": demo_id, "primary_only": True}).json()["anomalies"]
    assert sorted(a["campaign_id"] for a in prim) == ["C03", "C05", "C07", "C10", "C12"]


def test_api_filters(client, demo_id):
    p = {"dataset_id": demo_id}
    only = client.get("/api/anomalies", params={**p, "campaign_id": "C03"}).json()["anomalies"]
    assert only and all(a["campaign_id"] == "C03" for a in only)
    early = client.get("/api/anomalies", params={**p, "start": "2026-01-01", "end": "2026-02-15"}).json()["anomalies"]
    assert early == []
    win = client.get("/api/anomalies", params={**p, "start": "2026-03-04", "end": "2026-03-06"}).json()["anomalies"]
    assert any(a["anomaly_type"] == "zero_conversion" for a in win)


def test_api_get_one_with_related(client, demo_id):
    lst = client.get("/api/anomalies", params={"dataset_id": demo_id, "campaign_id": "C03", "primary_only": True}).json()["anomalies"]
    one = client.get(f"/api/anomalies/{lst[0]['id']}").json()
    assert one["metric"] == "cvr" and len(one["related_ids"]) >= 1
    assert client.get("/api/anomalies/999999").status_code == 404


def test_api_evaluation_endpoint(client, demo_id):
    r = client.get("/api/anomalies/evaluation", params={"dataset_id": demo_id}).json()
    assert r["recall"] == 1.0 and r["detected_truth"] == 5
    assert "optimistic" in r["note"]


def test_api_evaluation_rejects_uploaded(client):
    csv = "date,campaign_id,impressions,clicks,spend,conversions\n2026-01-01,C1,100,5,10,1\n"
    ds = client.post("/api/datasets/upload", files={"file": ("x.csv", csv)}).json()
    assert client.get("/api/anomalies/evaluation", params={"dataset_id": ds["id"]}).status_code == 400
    r = client.get("/api/anomalies", params={"dataset_id": ds["id"]}).json()
    assert r["run"] is not None and r["anomalies"] == []  # ran, found nothing (1 day of data)


def test_api_rerun_replaces(client, demo_id):
    before = client.get("/api/anomalies", params={"dataset_id": demo_id}).json()
    run = client.post("/api/anomalies/detect", params={"dataset_id": demo_id}).json()
    after = client.get("/api/anomalies", params={"dataset_id": demo_id}).json()
    assert run["run_id"] != before["run"]["run_id"] and after["run"]["run_id"] == run["run_id"]
    assert len(after["anomalies"]) == len(before["anomalies"])
