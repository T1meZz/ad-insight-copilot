"""Metrics engine: hand-computed expectations, zero-division, aggregation semantics."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.core import metrics as m


def frame(rows):
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    for c in ("ad_group", "channel", "objective", "region", "device"):
        if c not in df.columns:
            df[c] = None
    if "campaign_name" not in df.columns:
        df["campaign_name"] = df["campaign_id"]
    return df


ROWS = [
    # date, campaign, impressions, clicks, conversions, spend, revenue
    dict(date="2026-01-01", campaign_id="C1", impressions=1000, clicks=50, conversions=5, spend=100.0, revenue=400.0, device="mobile"),
    dict(date="2026-01-02", campaign_id="C1", impressions=3000, clicks=30, conversions=0, spend=60.0, revenue=0.0, device="desktop"),
    dict(date="2026-01-01", campaign_id="C2", impressions=0, clicks=0, conversions=0, spend=0.0, revenue=np.nan, device="mobile"),
]


def test_hand_computed_kpis():
    k = m.compute_kpis(frame(ROWS))
    assert k["impressions"] == 4000
    assert k["clicks"] == 80
    assert k["conversions"] == 5
    assert k["spend"] == 160.0
    assert k["revenue"] == 400.0
    assert k["ctr"] == pytest.approx(80 / 4000, abs=1e-12)  # 0.02
    assert k["cpc"] == pytest.approx(2.0, abs=1e-12)
    assert k["cpm"] == pytest.approx(40.0, abs=1e-12)
    assert k["cvr"] == pytest.approx(0.0625, abs=1e-12)
    assert k["cpa"] == pytest.approx(32.0, abs=1e-12)
    assert k["roas"] == pytest.approx(2.5, abs=1e-12)


def test_ratio_of_sums_not_average_of_ratios():
    df = frame(ROWS[:2])
    daily_mean_ctr = np.mean([50 / 1000, 30 / 3000])  # 0.03 — the WRONG answer
    assert m.compute_kpis(df)["ctr"] == pytest.approx(0.02)
    assert m.compute_kpis(df)["ctr"] != pytest.approx(daily_mean_ctr)


def test_zero_denominators_yield_none():
    k = m.compute_kpis(frame([ROWS[2]]))
    for key in ("ctr", "cpc", "cpm", "cvr", "cpa", "roas"):
        assert k[key] is None, key
    assert k["revenue"] is None  # all revenue unknown -> unknown, not 0
    assert k["spend"] == 0.0


def test_zero_conversions_cpa_none_but_cvr_zero():
    k = m.compute_kpis(frame([ROWS[1]]))
    assert k["cpa"] is None
    assert k["cvr"] == 0.0


def test_empty_frame():
    k = m.compute_kpis(frame(ROWS).iloc[0:0])
    assert k["spend"] == 0.0 and k["ctr"] is None and k["revenue"] is None


@pytest.mark.parametrize("n,d,mult,expected", [
    (1, 2, 1, 0.5), (1, 0, 1, None), (None, 2, 1, None), (1, None, 1, None),
    (float("nan"), 2, 1, None), (3, 1000, 1000, 3.0), ("x", 1, 1, None),
])
def test_safe_div(n, d, mult, expected):
    assert m.safe_div(n, d, mult) == expected


@pytest.mark.parametrize("cur,prev,expected", [
    (125, 100, 0.25), (75, 100, -0.25), (5, 0, None), (None, 1, None), (1, None, None), (-50, -100, 0.5),
])
def test_change_pct(cur, prev, expected):
    assert m.change_pct(cur, prev) == expected


def test_period_previous():
    p = m.Period(date(2026, 3, 1), date(2026, 3, 7))
    assert p.days == 7
    assert p.previous() == m.Period(date(2026, 2, 22), date(2026, 2, 28))


def test_overview_change():
    df = frame(ROWS)
    cur = m.Period(date(2026, 1, 2), date(2026, 1, 2))
    out = m.overview(df, cur, cur.previous())
    assert out["metrics"]["spend"]["value"] == 60.0
    assert out["metrics"]["spend"]["previous"] == 100.0
    assert out["metrics"]["spend"]["change_pct"] == pytest.approx(-0.4)
    assert out["metrics"]["cpa"]["value"] is None and out["metrics"]["cpa"]["change_pct"] is None


def test_timeseries_daily_and_weekly():
    rows = [dict(date=f"2026-01-{d:02d}", campaign_id="C1", impressions=100 * d, clicks=d, conversions=1,
                 spend=10.0, revenue=20.0) for d in range(1, 15)]  # Thu 1 Jan .. Wed 14 Jan 2026
    df = frame(rows)
    daily = m.timeseries(df, "day")
    assert len(daily) == 14
    assert daily[0]["date"] == "2026-01-01" and daily[0]["ctr"] == pytest.approx(0.01)
    weekly = m.timeseries(df, "week")
    assert [w["date"] for w in weekly] == ["2025-12-29", "2026-01-05", "2026-01-12"]  # Monday buckets
    assert weekly[0]["spend"] == 40.0  # Jan 1-4
    assert weekly[1]["spend"] == 70.0
    assert sum(w["spend"] for w in weekly) == 140.0
    assert weekly[1]["ctr"] == pytest.approx(sum(range(5, 12)) / (100 * sum(range(5, 12))))


def test_breakdown_shares_and_sort():
    rows = m.breakdown(frame(ROWS), "campaign_id")
    assert [r["key"] for r in rows] == ["C1", "C2"]
    assert sum(r["spend_share"] or 0 for r in rows) == pytest.approx(1.0)
    by_dev = {r["key"]: r for r in m.breakdown(frame(ROWS), "device")}
    assert by_dev["mobile"]["impressions"] == 1000 and by_dev["desktop"]["clicks"] == 30


def test_breakdown_not_set_and_bad_dimension():
    df = frame(ROWS)
    df["region"] = None
    assert m.breakdown(df, "region")[0]["key"] == "(not set)"
    with pytest.raises(ValueError):
        m.breakdown(df, "spend")


def test_definitions_cover_all_metrics():
    keys = {d["key"] for d in m.definitions()}
    assert {"ctr", "cpc", "cpm", "cvr", "cpa", "roas"} <= keys
