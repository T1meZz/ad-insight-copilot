---
title: Delivery metrics — Impressions, Spend and CPM
doc_type: metric_definition
tags: [impressions, spend, cpm, delivery, auction]
fictional: false
---
# Delivery metrics — Impressions, Spend and CPM

## Definitions
- **Impressions**: the number of times an ad was served. One person can produce many impressions.
- **Spend**: media cost charged in the reporting period, in the account currency.
- **CPM (cost per mille)**: `Σ spend ÷ Σ impressions × 1000`. The price of one thousand impressions.

## How to read CPM
CPM is the clearest signal of what the auction charges for attention. It rises when more advertisers compete for the same audience (seasonal peaks, competitor launches), when targeting narrows to a small or premium audience, when ad quality or relevance signals fall and the auction charges a premium, or when bid caps or bid strategies are raised.

A CPM increase with stable CTR and CVR moves straight through to CPC and CPA. If CTR and CVR are unchanged but CPA rose, check CPM first.

## Calculation conventions
Always compute CPM from summed spend and summed impressions over the period. Averaging daily CPMs overweights low-volume days. When impressions are zero, CPM is undefined and should be shown as "—", not 0.
