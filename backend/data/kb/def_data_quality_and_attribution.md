---
title: Data quality, attribution and statistical noise
doc_type: metric_definition
tags: [attribution, data quality, noise, significance, sample size]
fictional: false
---
# Data quality, attribution and statistical noise

## Ratio of sums, not average of ratios
Rates such as CTR, CVR and CPA must be computed from totals: total clicks ÷ total impressions. Averaging daily rates gives low-volume days the same weight as high-volume days and produces wrong numbers.

## Noise and sample size
Daily rates on small volumes swing a lot. With 30 conversions a day, the day-to-day CPA can move ±20% with no real change. Before acting:
- Prefer sustained changes over several days to one-day spikes.
- Compare a window against a longer baseline.
- Use a significance test, and when many campaigns and metrics are monitored at once, use a stricter threshold.

## Attribution delays
Many conversions are recorded days after the click. The most recent days often under-report conversions and revenue. Treat the last one to three days with caution, especially for considered purchases.

## Mix effects
A segment can explain more of a change than its traffic share because it had a higher baseline rate, not because it got worse faster. Compare each segment's own change before concluding that one segment is the cause.
