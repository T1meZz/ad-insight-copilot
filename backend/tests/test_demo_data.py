"""Synthetic generator: deterministic, labelled, anomalies actually injected."""
import hashlib
import json

import pandas as pd
import pytest

from app.core import demo_data as dd

REAL_PLATFORM_NAMES = ["tiktok", "douyin", "meta", "facebook", "instagram", "google", "youtube", "amazon",
                       "snapchat", "pinterest", "linkedin", "twitter", "bing", "baidu", "wechat"]


@pytest.fixture(scope="module")
def demo():
    df, truth = dd.generate()
    df["date"] = pd.to_datetime(df["date"])
    return df, truth


def _sum(df):
    s = df[["impressions", "clicks", "spend", "conversions"]].sum()
    return s


def test_deterministic():
    a, _ = dd.generate()
    b, _ = dd.generate()
    h = lambda d: hashlib.sha256(d.to_csv(index=False).encode()).hexdigest()  # noqa: E731
    assert h(a) == h(b)
    c, _ = dd.generate(seed=1)
    assert h(a) != h(c)


def test_shape(demo):
    df, _ = demo
    assert len(df) == 90 * 12 * 3 * 3
    assert df["date"].min() == pd.Timestamp("2026-01-01") and df["date"].max() == pd.Timestamp("2026-03-31")
    assert (df[["impressions", "clicks", "spend", "conversions", "revenue"]] >= 0).all().all()
    assert (df["clicks"] <= df["impressions"]).all()
    assert (df["conversions"] <= df["clicks"]).all()


def test_no_real_platform_names(demo):
    df, truth = demo
    text = " ".join(df["campaign_name"].unique().tolist() + df["channel"].unique().tolist()).lower()
    for name in REAL_PLATFORM_NAMES:
        assert name not in text.split() and f"{name} " not in text, name


def test_disclaimer_in_truth_file():
    truth = dd.load_truth()
    assert "SYNTHETIC" in truth["disclaimer"] and "Not from TikTok" in truth["disclaimer"]
    assert len(truth["anomalies"]) == 5
    on_disk = json.loads(dd.DEMO_TRUTH.read_text())
    assert on_disk["seed"] == dd.SEED


def window(df, cid, start, end, **dims):
    d = df[(df.campaign_id == cid) & (df.date >= start) & (df.date <= end)]
    for k, v in dims.items():
        d = d[d[k] == v]
    return _sum(d)


def test_inj1_mobile_cvr_drop(demo):
    df, _ = demo
    b = window(df, "C03", "2026-02-20", "2026-03-11", device="mobile")
    a = window(df, "C03", "2026-03-12", "2026-03-31", device="mobile")
    assert (a.conversions / a.clicks) / (b.conversions / b.clicks) < 0.6
    bd = window(df, "C03", "2026-02-20", "2026-03-11", device="desktop")
    ad = window(df, "C03", "2026-03-12", "2026-03-31", device="desktop")
    assert 0.85 < (ad.conversions / ad.clicks) / (bd.conversions / bd.clicks) < 1.15  # desktop unaffected


def test_inj2_ctr_drop(demo):
    df, _ = demo
    b = window(df, "C07", "2026-02-01", "2026-02-24")
    a = window(df, "C07", "2026-03-02", "2026-03-31")
    assert (a.clicks / a.impressions) / (b.clicks / b.impressions) < 0.65


def test_inj3_overpacing(demo):
    df, _ = demo
    b = window(df, "C10", "2026-03-08", "2026-03-21").spend / 14
    a = window(df, "C10", "2026-03-22", "2026-03-24").spend / 3
    assert a / b > 2.0


def test_inj4_zero_conversions(demo):
    df, _ = demo
    a = window(df, "C05", "2026-03-04", "2026-03-06")
    assert a.conversions == 0 and a.clicks > 0


def test_inj5_cpm_rise(demo):
    df, _ = demo
    b = window(df, "C12", "2026-02-15", "2026-03-16")
    a = window(df, "C12", "2026-03-17", "2026-03-31")
    assert (a.spend / a.impressions) / (b.spend / b.impressions) > 1.4


def test_committed_csv_matches_generator():
    df, _ = dd.generate()
    assert dd.DEMO_CSV.read_text() == df.to_csv(index=False)
