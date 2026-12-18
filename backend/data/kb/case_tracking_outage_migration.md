---
title: "Fictional case study: conversions vanished after a site migration"
doc_type: case_study
tags: [tracking, zero conversions, migration, tag]
fictional: true
---
# Fictional case study: conversions vanished after a site migration

> **Fictional.** This case was invented for demonstration. The company and figures are not real.

## Situation
"Northpoint Tutors", an invented education company, recorded zero leads for three days on its search campaign while clicks and spend continued as normal.

## Investigation
- Clicks, CTR and CPC were normal, which made a sudden demand collapse implausible.
- The company's CRM showed leads still arriving.
- The site had moved to a new form provider. The thank-you page that fired the conversion tag no longer existed.

## Actions
1. The conversion event was re-attached to the new form's success event and verified with a test lead.
2. The three days were annotated as a tracking outage in reporting.
3. Automated bidding targets were left unchanged so the system would not learn from false zeros.
4. A daily zero-conversion alert was added.

## Outcome
Tracking resumed the same day the fix shipped. Real leads for the gap were reported separately from CRM data.

## Lessons
Zero conversions with normal clicks is almost always a measurement problem. Check tracking first.
