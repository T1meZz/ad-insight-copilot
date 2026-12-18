# Synthetic Demo Dataset

**SYNTHETIC DEMO DATA.** AdInsight Copilot generated this data. It does not come from TikTok, Meta, Google or any real advertising platform. All brands, campaigns and figures are fictional. Channel names (`Search`, `Social Feed`, `Video`, `Display`) are generic placement types.

| File | Content |
|---|---|
| `synthetic_demo_campaigns.csv` | 90 days (2026-01-01 → 2026-03-31) × 12 campaigns × 3 ad groups × 3 devices = 9,720 rows |
| `injected_anomalies.json` | Ground truth: 5 anomalies deliberately injected by the generator. Used to evaluate anomaly detection |

Regenerate it deterministically (seed `20260101`):

```bash
cd backend && python -m scripts.generate_demo_data
```

## Injected anomalies

| ID | Campaign | What was simulated | Window |
|---|---|---|---|
| INJ-1 | C03 | Mobile CVR × 0.45 (landing-page issue) → CPA up | 2026-03-12 → 03-31 |
| INJ-2 | C07 | CTR decays to 0.55× over 5 days (creative fatigue) → CPC up | 2026-02-25 → 03-31 |
| INJ-3 | C10 | Delivery and spend × 2.6 (budget-cap misconfiguration) | 2026-03-22 → 03-24 |
| INJ-4 | C05 | Conversions recorded as 0 (tracking outage) | 2026-03-04 → 03-06 |
| INJ-5 | C12 | CPM × 1.55 (auction competition) | 2026-03-17 → 03-31 |

## `sample_upload_messy.csv`

A tiny **synthetic** file (fictional bakery brand) for demonstrating upload. Its column names are non-standard (`Day`, `Impr`, `Amount Spent (USD)`, `Results`, `Conversion Value`) and are auto-mapped. It contains deliberate problems that show up in the data-quality report:

| Row | Problem | Outcome |
|---|---|---|
| 7 | US-style date `04/04/2026` | Parsed (month-first) |
| 8 | Negative clicks | Dropped |
| 9 | Unparseable date | Dropped |
| 10 | Blank revenue | Kept; revenue unknown |
| 11 | Clicks > impressions | Kept; warning |
