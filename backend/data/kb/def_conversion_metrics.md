---
title: Conversion metrics — Conversions, CVR and CPA
doc_type: metric_definition
tags: [cvr, cpa, conversions, landing page, funnel]
fictional: false
---
# Conversion metrics — Conversions, CVR and CPA

## Definitions
- **Conversions**: tracked outcome events (purchase, lead, sign-up) attributed to ads.
- **CVR (conversion rate)**: `Σ conversions ÷ Σ clicks`. Measures what happens after the click.
- **CPA (cost per acquisition)**: `Σ spend ÷ Σ conversions`. Undefined when there are no conversions.

## Decomposing CPA
`CPA = CPC ÷ CVR = CPM ÷ (1000 × CTR × CVR)`. A CPA increase therefore comes from one or more of three places:
1. Paying more for attention (CPM up).
2. Fewer people clicking (CTR down).
3. Fewer clickers converting (CVR down).

Identify which component moved before deciding what to fix. A CVR drop points at the landing page, the offer, the checkout, or tracking. A CTR drop points at the creative or targeting. A CPM rise points at the auction.

## Zero conversions
A sudden run of zero conversions while clicks continue is rarely a real behaviour change. Rule out tracking failures first: a removed or broken tag, a changed thank-you page URL, consent-banner changes, or a broken checkout.
