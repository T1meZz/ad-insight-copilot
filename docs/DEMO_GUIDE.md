# Demo guide

Ten minutes, no API key. Start with `make dev`, open <http://localhost:5173/optimize> and choose **E-commerce, five rounds**.

Say first: *"This is a simulator with hidden true effects. The operator's choices are scripted, the results are not."*

## Walkthrough

| Time | Show | Say |
|---|---|---|
| 0:00 | Timeline | "ROAS is 27% below the reference. Each row is one tested change with its own control group." |
| 1:00 | Round 1, Causal analysis | "Add-to-cart rate explains 85% of the drop, on mobile. Solid lines are arithmetic. The dashed line is a hypothesis." |
| 2:30 | Causal chain | "The test proves that repairing the page works. It does not prove why the page broke." |
| 3:30 | Round 1, Experiments | "+65%, interval 56% to 75%. The simulator's true effect is 67%. The agent never saw that number." |
| 4:30 | Round 2 | "A broader audience broke the cost guardrail, so it was rolled back. It is not proposed again." |
| 5:30 | Round 3, Experiments | "Budgets are shared, so regions are randomized instead of users. The result is inconclusive, and we say so. The true effect was under 3%." |
| 6:30 | Round 4 and 5 | "New creatives help by 43%. ROAS is still below the reference, because creatives kept ageing for five months." |
| 7:30 | Learning Center | "Round 3 is stored but not counted. One success moves the belief to 67%, not to certainty." |
| 8:30 | Benchmark Center | "Intervals are calibrated. Memory removes repeated tests, but a KPI gain is not proven. Two systems are not evaluated, so there is no score." |

## Run the loop yourself

1. **New simulated campaign**, choose a business type and a hidden market event.
2. **Start round**, **Analyze**, **Propose strategies**, approve one, **Run test**.
3. Advance 7 days and evaluate: the app refuses to conclude early. Advance 14 more and evaluate again.
4. Keep the change or roll it back.

## Show that it fails safely

| Try | Result |
|---|---|
| DSP Integration: fail the next call with "Timeout after the change was applied", then run a test | One execution, not two |
| "Rollback fails" four times, then roll back | The round stays open and says that the test is still live |
| Stop all execution, then approve a strategy | Blocked, with the rule named |
| Add a 45% budget change by hand | Refused, above the 30% limit |
| Business Setup: map "Clicks (all)" to clicks | Import blocked, with the reason |

## Other demos

| Demo | Point |
|---|---|
| Game installs | Lower is better: cost per activation. The page fix works, then creatives start to age |
| Lead generation | The problem is on desktop. After the fix, no anomaly is left |
| Brand awareness | Fast creative ageing. The refresh works and wears off, so one round is not enough |

The markets behind the demos were chosen to show these situations. See `app/rounds/demo.py`.

## Questions to expect

- **Why not let the model decide?** It cannot know whether a change worked. That needs a control group.
- **Why no agent framework?** One model call per round. The rest is code that can be tested.
- **Is 120 of 120 believable?** It shows that the suite is easy. The calibration of the evaluation engine is the more useful result.
- **What is missing for production?** Sign-in and roles, a real connector, longer tests on real data, and an evaluation with a real model.
