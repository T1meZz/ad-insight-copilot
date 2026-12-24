"""Writes frontend/public/sample-campaign.csv: one synthetic campaign for trying the import. Deterministic."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.dsp import simulator as sim  # noqa: E402
from app.dsp.connectors import MockDSP  # noqa: E402

start = date(2026, 9, 1)
world = sim.new_world("ecommerce", 21, start, [{"day": 28, "field": "add_to_cart", "device": "mobile", "mult": 0.55}], fatigue_scale=0.1)
d = MockDSP(MockDSP.new_store(world, "sample", "sample"))
d.advance(45)
df = pd.DataFrame(d.get_performance_metrics("", start, start + timedelta(44)))
cols = ["impressions", "clicks", "add_to_cart", "orders", "conversions", "spend", "revenue"]
df = df.groupby(["date", "ad_group", "device", "audience"], as_index=False)[cols].sum().round(2)
df.insert(1, "campaign_name", "Synthetic sample - Garden Tools")
df.insert(1, "campaign_id", "SAMPLE-1")
out = ROOT / "frontend" / "public" / "sample-campaign.csv"
df.to_csv(out, index=False)
print(out.name, len(df), "rows", out.stat().st_size // 1024, "KB")
