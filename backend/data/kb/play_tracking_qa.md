---
title: Playbook — Conversion tracking QA
doc_type: strategy
tags: [tracking, conversions, zero conversions, tag, pixel, consent]
fictional: false
---
# Playbook — Conversion tracking QA

## Symptoms
- Conversions drop to zero, or close to zero, from one day to the next while clicks and spend continue.
- Revenue disappears at the same time.
- The pattern is usually campaign-wide or account-wide, not limited to one segment.

## Why it matters
Automated bidding systems optimize toward recorded conversions. A tracking outage both hides real results and can push bidding in the wrong direction. Fix it fast.

## Diagnosis steps
1. Check site and app releases, tag-manager publishes, and consent-banner changes on the start date.
2. Complete a test conversion and confirm the event fires with the expected parameters.
3. Compare with the site's own order or lead records: if orders continued, the problem is tracking, not demand.

## Actions
1. **Restore the tag or event** and verify with a test conversion.
2. **Annotate the outage** in reports. Do not present the zero days as real performance.
3. **Pause or protect automated bidding** during long outages so it does not learn from false zeros.
4. **Add monitoring**: alert when conversions are zero on a day where they would normally be expected.

## How to measure success
Conversions resume at the expected rate. Where the platform supports it, backfill or offline uploads can restore some of the missing data.
