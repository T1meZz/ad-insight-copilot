# Evaluation methodology

## Finding anomalies

Each round compares an observation window with a fixed reference window. The newest three days are left out, because their conversions are incomplete. A metric is anomalous when it got worse, by at least its threshold (15% by default), and a Welch t-test on daily values gives p < 0.01.

An incident starts at the most upstream anomalous metric. If a cost or return metric crosses its threshold while the driver behind it stays just below, the incident moves to that driver when it explains at least half of the change and is statistically clear itself.

## Attribution

| Question | Method |
|---|---|
| Which driver moved the KPI? | Exact Shapley values over the leaf drivers. They add up to the total change. The range over all orders is shown |
| Which segment? | Midpoint decomposition into change within segments and change in traffic mix. The parts add up exactly |

Both are arithmetic. They locate a change and do not explain it.

## Choosing a test

| Change | Design | Reason |
|---|---|---|
| Page, creative, audience, bid, pause | A/B test, users split 50/50 | Strongest evidence |
| Budget | Regions randomized, difference-in-differences | A shared budget lets the arms affect each other |
| Uploaded data without a control group | Before and after | Can only be observational |

The plan is fixed before launch: metric, 3 learning days, 14 measured days, guardrails and detectable effect.

## A/B test

- KPIs are ratios of totals, so row-level t-tests are wrong. Uncertainty comes from a jackknife over region-day blocks that contain both arms. It keeps the covariance between numerator and denominator and matches the delta method within 3%.
- A chi-square test at 0.001 checks the traffic split. A mismatch makes the result inconclusive.
- Guardrails use one-sided tests with Holm correction. A violation means harm above the limit that is also statistically clear.
- Interim looks never declare success. The O'Brien-Fleming alpha is shown for information. Only a guardrail violation can end a test early, and that check is not adjusted for repeated looks, so it stops slightly too often rather than too rarely.

## Difference-in-differences

- Each region becomes one value before and one after, on a log scale. Treating daily rows as independent would overstate precision.
- Two tests must agree: a Welch t-test across regions and a permutation test.
- Slopes before the test are compared. A clear difference, or too little data to check, makes the result inconclusive. Passing the check does not prove parallel trends.
- At least three regions per group are needed.
- For staggered starts, `did.staggered` compares each cohort with regions not yet treated and avoids two-way fixed effects. It is tested but not used in the interface, because the app runs one test at a time.

## Decision

The first matching rule decides:

1. No control group: **observational only**.
2. Not estimable, traffic split mismatch or failed trend check: **inconclusive**.
3. Fewer than 95% of conversions reported: **inconclusive**.
4. Guardrail violated: **guardrail violation**.
5. Planned end not reached: **inconclusive**.
6. Not significant, or the two DID tests disagree: **inconclusive**.
7. Otherwise **validated positive** or **validated negative**.

Business significance is reported separately. An effect can be proven and still too small to matter.

## Learning

Beliefs are Beta distributions that start at Beta(1, 1), one for each business type, strategy, trigger metric and size of change. A validated positive result adds a success. A validated negative result or guardrail violation adds a failure. Anything else is stored and not counted. Beliefs are recomputed from the evidence, so one evaluation counts once.

An unproven strategy moves down the ranking on the same campaign. That is a scheduling rule and does not change the belief.

## Not covered

- Interference between users, and novelty effects longer than the learning period.
- Correlation between days within a region beyond the block structure.
- Effects after the test ends. Results of different rounds are never added up.
