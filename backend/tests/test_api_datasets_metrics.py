"""Datasets + metrics API, including independent recomputation from the raw CSV (AC-03)."""
import io
import json

import pandas as pd
import pytest

from app.core import demo_data as dd


@pytest.fixture()
def demo_id(client):
    r = client.post("/api/datasets/demo")
    assert r.status_code == 200
    return r.json()["dataset"]["id"]


def independent_kpis(df: pd.DataFrame) -> dict:
    """Deliberately separate from app.core.metrics: plain arithmetic on raw sums."""
    imp, clk, conv = int(df.impressions.sum()), int(df.clicks.sum()), int(df.conversions.sum())
    spend, rev = float(df.spend.sum()), float(df.revenue.sum())
    return {
        "impressions": imp, "clicks": clk, "conversions": conv, "spend": spend, "revenue": rev,
        "ctr": clk / imp if imp else None, "cpc": spend / clk if clk else None,
        "cpm": spend / imp * 1000 if imp else None, "cvr": conv / clk if clk else None,
        "cpa": spend / conv if conv else None, "roas": rev / spend if spend else None,
    }


def assert_close(api_metrics: dict, expected: dict):
    for k, v in expected.items():
        got = api_metrics[k]["value"] if isinstance(api_metrics[k], dict) else api_metrics[k]
        if v is None:
            assert got is None, k
        else:
            assert got == pytest.approx(v, rel=1e-9, abs=1e-9), k


def test_demo_load_is_synthetic_and_idempotent(client, demo_id):
    ds = client.get(f"/api/datasets/{demo_id}").json()
    assert ds["is_synthetic"] is True and ds["source_type"] == "synthetic"
    assert ds["row_count"] == 9720
    assert "SYNTHETIC" in ds["quality_report"]["disclaimer"]
    assert client.post("/api/datasets/demo").json()["created"] is False


@pytest.mark.parametrize("params,query", [
    ({"start": "2026-01-01", "end": "2026-03-31"}, None),
    ({"start": "2026-03-01", "end": "2026-03-31", "campaign_id": "C03"}, "campaign_id == 'C03'"),
    ({"start": "2026-03-12", "end": "2026-03-31", "campaign_id": "C03", "device": "mobile"},
     "campaign_id == 'C03' and device == 'mobile'"),
    ({"start": "2026-03-04", "end": "2026-03-06", "campaign_id": "C05"}, "campaign_id == 'C05'"),
])
def test_overview_matches_independent_computation(client, demo_id, params, query):
    raw = pd.read_csv(dd.DEMO_CSV, parse_dates=["date"])
    sub = raw[(raw.date >= params["start"]) & (raw.date <= params["end"])]
    if query:
        sub = sub.query(query)
    r = client.get("/api/metrics/overview", params={"dataset_id": demo_id, **params})
    assert r.status_code == 200
    assert_close(r.json()["metrics"], independent_kpis(sub))


def test_zero_conversion_window_has_null_cpa(client, demo_id):
    r = client.get("/api/metrics/overview", params={"dataset_id": demo_id, "start": "2026-03-04",
                                                    "end": "2026-03-06", "campaign_id": "C05"}).json()
    assert r["metrics"]["conversions"]["value"] == 0
    assert r["metrics"]["cpa"]["value"] is None
    assert r["metrics"]["cvr"]["value"] == 0


def test_overview_defaults_and_compare(client, demo_id):
    r = client.get("/api/metrics/overview", params={"dataset_id": demo_id}).json()
    assert r["period"] == {"start": "2026-03-04", "end": "2026-03-31"}  # last 28 days
    assert r["compare_period"] == {"start": "2026-02-04", "end": "2026-03-03"}
    assert r["compare_fully_covered"] is True
    m = r["metrics"]["spend"]
    assert m["change_pct"] == pytest.approx((m["value"] - m["previous"]) / m["previous"])
    early = client.get("/api/metrics/overview", params={"dataset_id": demo_id, "start": "2026-01-01", "end": "2026-01-10"}).json()
    assert early["compare_fully_covered"] is False
    assert early["compare_period"] is None  # entirely before the data -> no comparison, not zeros
    assert early["metrics"]["spend"]["previous"] is None and early["metrics"]["spend"]["change_pct"] is None
    partial = client.get("/api/metrics/overview", params={"dataset_id": demo_id, "start": "2026-01-08", "end": "2026-01-21"}).json()
    assert partial["compare_period"] == {"start": "2025-12-25", "end": "2026-01-07"}
    assert partial["compare_fully_covered"] is False
    none = client.get("/api/metrics/overview", params={"dataset_id": demo_id, "compare": "none"}).json()
    assert none["compare_period"] is None and none["metrics"]["spend"]["change_pct"] is None


def test_timeseries_sums_to_overview(client, demo_id):
    p = {"dataset_id": demo_id, "start": "2026-02-01", "end": "2026-02-28", "channel": "Video"}
    ts = client.get("/api/metrics/timeseries", params=p).json()["points"]
    ov = client.get("/api/metrics/overview", params=p).json()["metrics"]
    assert len(ts) == 28
    assert sum(pt["spend"] for pt in ts) == pytest.approx(ov["spend"]["value"])
    wk = client.get("/api/metrics/timeseries", params={**p, "granularity": "week"}).json()["points"]
    assert sum(pt["clicks"] for pt in wk) == ov["clicks"]["value"]


def test_breakdown(client, demo_id):
    r = client.get("/api/metrics/breakdown", params={"dataset_id": demo_id, "by": "campaign_id"}).json()
    assert len(r["rows"]) == 12
    assert sum(row["spend_share"] for row in r["rows"]) == pytest.approx(1.0)
    c03 = next(row for row in r["rows"] if row["key"] == "C03")
    assert c03["label"].startswith("Lumelle Skincare")
    assert "cpa" in c03["change_pct"]
    dev = client.get("/api/metrics/breakdown", params={"dataset_id": demo_id, "by": "device"}).json()
    assert {row["key"] for row in dev["rows"]} == {"mobile", "desktop", "tablet"}
    assert client.get("/api/metrics/breakdown", params={"dataset_id": demo_id, "by": "spend"}).status_code == 422


def test_filters_endpoint(client, demo_id):
    f = client.get("/api/metrics/filters", params={"dataset_id": demo_id}).json()
    assert f["channel"] == ["Display", "Search", "Social Feed", "Video"]
    assert len(f["campaigns"]) == 12 and f["campaigns"][0]["id"] == "C01"


def test_definitions_endpoint(client):
    keys = [d["key"] for d in client.get("/api/metrics/definitions").json()]
    assert "roas" in keys


@pytest.mark.parametrize("params,status", [
    ({"start": "2026-03-10", "end": "2026-03-01"}, 422),
    ({"compare_start": "2026-01-01"}, 422),
])
def test_invalid_scope(client, demo_id, params, status):
    assert client.get("/api/metrics/overview", params={"dataset_id": demo_id, **params}).status_code == status


def test_unknown_dataset(client):
    assert client.get("/api/metrics/overview", params={"dataset_id": 99999}).status_code == 404
    assert client.get("/api/datasets/99999").status_code == 404


def test_upload_list_delete(client):
    csv = "Date,Campaign,Impr,Clicks,Cost,Conv\n2026-01-01,A,1000,50,100,5\n2026-01-02,A,1000,40,90,4\n"
    r = client.post("/api/datasets/upload", files={"file": ("mine.csv", csv, "text/csv")})
    assert r.status_code == 201, r.text
    ds = r.json()
    assert ds["is_synthetic"] is False and ds["row_count"] == 2 and ds["name"] == "mine"
    ov = client.get("/api/metrics/overview", params={"dataset_id": ds["id"], "start": "2026-01-01", "end": "2026-01-02"}).json()
    assert ov["metrics"]["ctr"]["value"] == pytest.approx(90 / 2000)
    assert ov["metrics"]["roas"]["value"] is None  # no revenue column -> unknown
    assert ov["metrics"]["revenue"]["value"] is None
    assert any(d["id"] == ds["id"] for d in client.get("/api/datasets").json())
    assert client.delete(f"/api/datasets/{ds['id']}").status_code == 204
    assert client.get(f"/api/datasets/{ds['id']}").status_code == 404


def test_upload_with_explicit_mapping_and_xlsx(client):
    df = pd.DataFrame({"when": ["2026-01-01"], "name": ["A"], "views": [100], "taps": [5], "money": [10.0], "wins": [1]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    mapping = {"date": "when", "campaign_name": "name", "impressions": "views", "clicks": "taps",
               "spend": "money", "conversions": "wins"}
    r = client.post("/api/datasets/upload", files={"file": ("x.xlsx", buf.getvalue())},
                    data={"mapping": json.dumps(mapping), "name": "Excel test"})
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "Excel test"


def test_upload_missing_columns_returns_422_with_suggestion(client):
    r = client.post("/api/datasets/upload", files={"file": ("x.csv", "date,campaign,impressions\n2026-01-01,A,1\n")})
    assert r.status_code == 422
    d = r.json()["detail"]
    assert "spend" in d["missing"] and d["suggested_mapping"]["date"] == "date"


def test_upload_bad_mapping_json(client):
    r = client.post("/api/datasets/upload", files={"file": ("x.csv", "a\n1\n")}, data={"mapping": "[1,2]"})
    assert r.status_code == 422


def test_preview_endpoint(client):
    r = client.post("/api/datasets/preview", files={"file": ("x.csv", "Date,Cost\n2026-01-01,5\n")})
    assert r.status_code == 200
    assert "clicks" in r.json()["missing_required"]
    assert client.post("/api/datasets/preview", files={"file": ("x.txt", "hi")}).status_code == 422
