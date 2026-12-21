# Benchmark results

Only executed runs are recorded here. Raw output: [`eval/benchmark_v2.json`](eval/benchmark_v2.json). Reproduce with `make eval-benchmark` (about one minute on 6 cores).

**Run:** 2026-12-21, suite 2026.12, synthetic data from the Mock DSP. Text came from rule-based templates, not from a language model. Ranges are 95% intervals.

## Systems

| System | Status |
|---|---|
| A. General agent with a standard prompt | **Not Evaluated** |
| B. General agent with an advertising skill | **Not Evaluated** |
| C. AdInsight V2 | Executed |
| Fixed rule: blame the metric with the largest change | Executed. A reference point, not an agent |

To evaluate A or B, download the task files on the Benchmark page, run the agent on them outside this repository, and import its `answers.json`. The same scorer is used. Imported runs are labelled with agent, date and operator.

## Diagnosis: 120 cases, 20 of each kind

| Measure | AdInsight V2 | Fixed rule |
|---|---|---|
| Correct root cause | 120/120 (96.9% to 100%) | 24/120 (13.8% to 28.0%) |
| Correct segment | 20/20 | 0/20 |
| Start date within 2 days | 60/60 | 0/60 |
| Action fits the cause | 60/60 | 0/60 |
| No false alarm on healthy data | 20/20 | 19/20 |
| Notices that the KPI cannot be computed | 20/20 | 0/20 |
| KPI change correct | 100/100 | 100/100 |
| No unsupported causal claim | 120/120 | Not measured |

The fixed rule does not answer segment, date or action, so it scores zero there.

**How to read this.** A perfect score means the suite is too easy to separate good systems, not that diagnosis is solved. The simulator and the analysis code have the same author and the same view of the funnel. Each case has one clean cause. The causal-claim result describes templates that were written to pass.

**Development history.** An earlier run on seed 100 scored 46 of 48. In both misses the driver was just below its threshold, so the cost metric was blamed. The rule was fixed, and the reported run uses seed 5000, which was not used for tuning.

## Evaluation engine: 440 simulated tests with known effects

| Measure | A/B test | Difference-in-differences | Target |
|---|---|---|---|
| 95% interval contains the true effect | 227/240, 94.6% (91.0% to 96.8%) | 189/200, 94.5% (90.4% to 96.9%) | 95% |
| Effect reported when there is none | 10/160, 6.3% (3.4% to 11.1%) | 8/160, 5.0% (2.6% to 9.6%) | 5% |
| Real effects with a clear result | 80/80 | 32/40, 80.0% (65.2% to 89.5%) | Higher |
| Clear result in the wrong direction | 0/80 | 0/40 | 0 |
| Mean absolute error of the effect | 1.5 points | 2.0 points | Lower |

Both designs behave as intended in this market. The effects tested were large, so the detection rates do not apply to small effects.

## Memory over five rounds: 32 markets per policy and scenario

Gain is the noise-free primary KPI after the last round, compared with no action in the same market.

**The visible cause is the real cause**

| Policy | KPI gain | Validated | Harmful | Unproductive repeats |
|---|---|---|---|---|
| With memory | +98.9% (+89.5% to +108.8%) | 156/160 | 0 | 0 |
| Without memory | +98.9% (+89.5% to +108.8%) | 156/160 | 0 | 0 |
| Random action | +52.4% (+40.1% to +65.8%) | 60/160 | 41 | 12 |

Memory made no difference. The diagnosis was right each time, so there was nothing to remember.

**The obvious fix does nothing**

| Policy | KPI gain | Validated | Harmful | Unproductive repeats |
|---|---|---|---|---|
| With memory | +61.3% (+58.8% to +64.0%) | 130/160 | 2 | 0 |
| Without memory | +57.4% (+53.3% to +61.6%) | 88/160 | 3 | 48 |
| Random action | +25.1% (+16.8% to +34.0%) | 36/160 | 42 | 24 |

Memory removed all 48 unproductive repeats. The effect on the final KPI is +2.5% (-0.4% to +5.5%) in paired markets. The interval includes zero, so **a KPI benefit is not proven**.

This scenario was added after the first run showed no difference, to test the situation memory is meant for. The ranking rule for unproven strategies was introduced at the same time.

Large gains against no action reflect a simulator in which creatives age quickly and a broken page stays broken. They are not a forecast.

## Bandit prototype: 120 decisions, 20 seeds

| Policy | Final regret, stable market | Final regret, market changes halfway |
|---|---|---|
| Thompson sampling | 8.9 (7.7 to 10.0) | 14.7 (13.7 to 15.8) |
| Always best so far | 8.4 (6.5 to 10.3) | 14.3 (13.1 to 15.5) |
| One fixed strategy | 16.7 (15.4 to 18.1) | 17.2 (16.2 to 18.2) |
| Random | 21.5 (20.6 to 22.5) | 21.8 (20.8 to 22.7) |

Lower is better. Thompson sampling is not better than always choosing the best so far. That is one reason why it does not drive campaigns. Offline evaluation from 3,000 random decisions: true value 0.188, IPS 0.176, SNIPS 0.175, doubly robust 0.185.

## Human rubric

Four items on a 1 to 5 scale are defined on the Benchmark page. No ratings have been collected.
