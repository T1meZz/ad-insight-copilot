"""Ingestion: parsing, aliases, validation and quality report."""
import io

import pandas as pd
from types import SimpleNamespace

import pytest

from app.core import ingestion as ing

GOOD = (
    "Date,Campaign,Impr,Clicks,Cost,Conv,Conversion Value,Ad Set\n"
    "2026-01-01,Alpha,1000,50,100.00,5,400,Prospecting\n"
    "2026-01-02,Alpha,2000,60,120.50,6,480,Prospecting\n"
)


def codes(issues):
    return {i["code"] for i in issues}


def test_alias_mapping():
    mapping = ing.suggest_mapping(["Date", "Campaign", "Impr", "Clicks", "Cost", "Conv", "Conversion Value", "Ad Set"])
    assert mapping["date"] == "Date"
    assert mapping["campaign_name"] == "Campaign"
    assert mapping["impressions"] == "Impr"
    assert mapping["spend"] == "Cost"
    assert mapping["conversions"] == "Conv"
    assert mapping["revenue"] == "Conversion Value"
    assert mapping["ad_group"] == "Ad Set"
    assert mapping["campaign_id"] is None


def test_header_normalization():
    assert ing.normalize_header("  Spend (USD) ") == "spend"
    assert ing.normalize_header("Amount-Spent") == "amount_spent"


def test_good_csv_loads_and_derives_campaign_id():
    r = ing.ingest(GOOD.encode(), "x.csv")
    assert len(r.frame) == 2
    assert r.frame["campaign_id"].tolist() == ["Alpha", "Alpha"]
    assert r.frame["spend"].sum() == pytest.approx(220.5)
    assert r.report["rows_dropped"] == 0
    assert "campaign_id_derived" in codes(r.report["warnings"])
    assert r.report["has_revenue"] is True
    assert r.report["dimensions"] == ["ad_group"]


def test_currency_symbols_and_thousands_separators():
    csv = 'date,campaign_id,impressions,clicks,spend,conversions,revenue\n2026-01-01,C1,"1,200",30,"$1,234.50",3,"€2,000"\n'
    r = ing.ingest(csv.encode(), "x.csv")
    row = r.frame.iloc[0]
    assert row["impressions"] == 1200 and row["spend"] == pytest.approx(1234.5) and row["revenue"] == 2000


def test_semicolon_delimiter_and_bom():
    csv = "﻿date;campaign_id;impressions;clicks;spend;conversions\n2026-01-01;C1;100;5;10;1\n"
    r = ing.ingest(csv.encode("utf-8"), "x.csv")
    assert len(r.frame) == 1 and r.mapping["date"] == "date"


def test_cp1252_encoding():
    csv = "date,campaign_name,impressions,clicks,spend,conversions\n2026-01-01,Café Promo,100,5,10,1\n"
    r = ing.ingest(csv.encode("cp1252"), "x.csv")
    assert r.frame.iloc[0]["campaign_name"] == "Café Promo"


def test_xlsx_roundtrip():
    df = pd.DataFrame({"Day": ["2026-01-01", "2026-01-02"], "Campaign ID": ["C1", "C1"], "Impressions": [100, 200],
                       "Clicks": [5, 8], "Amount Spent": [10.0, 12.0], "Results": [1, 2], "Revenue": [30, 50]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    r = ing.ingest(buf.getvalue(), "report.xlsx")
    assert len(r.frame) == 2
    assert r.mapping["spend"] == "Amount Spent" and r.mapping["conversions"] == "Results"
    assert r.frame["revenue"].sum() == 80


def test_missing_required_columns_returns_suggestion():
    csv = "date,campaign,impressions,clicks\n2026-01-01,A,100,5\n"
    with pytest.raises(ing.IngestionError) as e:
        ing.ingest(csv.encode(), "x.csv")
    assert set(e.value.payload["missing"]) == {"spend", "conversions"}
    assert e.value.payload["suggested_mapping"]["impressions"] == "impressions"


def test_explicit_mapping_overrides_auto():
    csv = "when,name,views,taps,money,wins\n2026-01-01,A,100,5,10,1\n"
    mapping = {"date": "when", "campaign_name": "name", "impressions": "views", "clicks": "taps",
               "spend": "money", "conversions": "wins"}
    r = ing.ingest(csv.encode(), "x.csv", mapping)
    assert r.frame.iloc[0]["impressions"] == 100
    assert "no_revenue_column" in codes(r.report["warnings"])
    assert r.frame["revenue"].isna().all()


def test_mapping_to_nonexistent_column():
    with pytest.raises(ing.IngestionError, match="not found"):
        ing.ingest(GOOD.encode(), "x.csv", {"date": "Nope", "campaign_name": "Campaign", "impressions": "Impr",
                                            "clicks": "Clicks", "spend": "Cost", "conversions": "Conv"})


def test_bad_rows_dropped_and_reported():
    csv = (
        "date,campaign_id,impressions,clicks,spend,conversions,revenue\n"
        "2026-01-01,C1,100,5,10,1,20\n"      # row 1 ok
        "not-a-date,C1,100,5,10,1,20\n"      # row 2 invalid date
        "2026-01-03,C1,abc,5,10,1,20\n"      # row 3 invalid number
        "2026-01-04,C1,100,5,-3,1,20\n"      # row 4 negative
        "2026-01-05,,100,5,10,1,20\n"        # row 5 missing campaign
        "2026-01-06,C1,10,50,10,60,20\n"     # row 6 clicks>impr, conv>clicks (kept)
        "2026-01-07,C1,100,5,10,1,\n"        # row 7 missing revenue (kept)
    )
    r = ing.ingest(csv.encode(), "x.csv")
    rep = r.report
    assert rep["rows_total"] == 7 and rep["rows_loaded"] == 3 and rep["rows_dropped"] == 4
    errs = {e["code"]: e for e in rep["errors"]}
    assert errs["invalid_date"]["sample_rows"] == [2]
    assert errs["invalid_number"]["sample_rows"] == [3]
    assert errs["negative_value"]["sample_rows"] == [4]
    assert errs["missing_campaign"]["sample_rows"] == [5]
    warns = {w["code"]: w for w in rep["warnings"]}
    assert warns["clicks_gt_impressions"]["sample_rows"] == [6]
    assert warns["conversions_gt_clicks"]["sample_rows"] == [6]
    assert warns["missing_revenue"]["sample_rows"] == [7]
    assert "date_gaps" in warns


def test_duplicates_warned():
    csv = "date,campaign_id,impressions,clicks,spend,conversions\n2026-01-01,C1,100,5,10,1\n2026-01-01,C1,100,5,10,1\n"
    assert "duplicate_rows" in codes(ing.ingest(csv.encode(), "x.csv").report["warnings"])


def test_fractional_volumes_rounded():
    csv = "date,campaign_id,impressions,clicks,spend,conversions\n2026-01-01,C1,100.6,5,10,1.4\n"
    r = ing.ingest(csv.encode(), "x.csv")
    assert r.frame.iloc[0]["impressions"] == 101 and r.frame.iloc[0]["conversions"] == 1
    assert "non_integer_volume" in codes(r.report["warnings"])


@pytest.mark.parametrize("content,name,msg", [
    (b"", "x.csv", "empty"),
    (b"a,b\n", "x.csv", "no data rows"),
    (b"hello", "x.json", "Unsupported"),
    (b"not an excel file", "x.xlsx", "Could not parse"),
])
def test_unreadable_files(content, name, msg):
    with pytest.raises(ing.IngestionError, match=msg):
        ing.read_table(content, name)


def test_all_rows_invalid():
    csv = "date,campaign_id,impressions,clicks,spend,conversions\nbad,C1,1,1,1,1\n"
    with pytest.raises(ing.IngestionError, match="No valid rows"):
        ing.ingest(csv.encode(), "x.csv")


def test_size_and_row_limits(monkeypatch):
    lim = SimpleNamespace(upload_max_mb=0, upload_max_rows=100, upload_excel=True)
    monkeypatch.setattr(ing, "get_settings", lambda: lim)
    with pytest.raises(ing.IngestionError, match="larger than"):
        ing.read_table(GOOD.encode(), "x.csv")
    lim.upload_max_mb, lim.upload_max_rows = 1, 1
    with pytest.raises(ing.IngestionError, match="limit"):
        ing.read_table(GOOD.encode(), "x.csv")


def test_preview():
    p = ing.preview(GOOD.encode(), "x.csv")
    assert p["row_count"] == 2 and p["missing_required"] == [] and len(p["sample"]) == 2
