# Product requirements (V2)

## Users and jobs

| User | Job | Today |
|---|---|---|
| Ad operations | Find what broke and fix it before the budget is gone | Rebuild metrics in spreadsheets, compare before and after |
| Account manager | Explain to a client what was tried and what worked | Collect screenshots, rely on memory |
| Team lead | Let software act without losing control | All or nothing: manual work or a black box |

## Goal

Turn single analyses into a loop that remembers. Each round answers: what changed, where it came from, what to test, whether it worked, and what to do next.

## Principles

1. Computed numbers only. The model cites facts by ID and never types a business number.
2. Attribution is not causation. Labels keep the two apart everywhere.
3. No success before the planned end of a test. A guardrail violation may stop it early.
4. Unproven stays unproven. Inconclusive and observational results never raise or lower a belief.
5. People approve. Automatic approval exists only in the simulation.
6. History is not edited. Corrections are new versions.

## Scope

| Priority | Included |
|---|---|
| P0 | Business profiles, metric graph, mapping, rounds, approval, Mock DSP, A/B and DID, strategy memory, five-round demo |
| P1 | Policy engine, sync and reconciliation, reports, benchmark, belief updates |
| P2 | Bandit prototype (experimental), real platforms (planned), sign-in and roles (planned), model-assisted mapping (planned) |

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | V1 keeps working | Met | All 194 V1 backend and 74 V1 frontend tests pass. Upgrade checked on a copy of a V1 database: tables and row counts unchanged |
| 2 | Four business types plus custom | Met | `test_v2_business.py`, Business Setup page |
| 3 | Metric graph adapts to available fields | Met | `test_graph_adapts_to_the_data` |
| 4 | Unsafe formulas and circular definitions rejected | Met | `test_unsafe_or_invalid_formulas_are_rejected`, `test_custom_profile_validation` |
| 5 | Different meanings cannot be mapped to one field | Met | `test_mapping_blocks_semantic_mismatches` |
| 6 | Related anomalies become one incident with a path | Met | `test_full_loop` |
| 7 | Facts, attribution, hypotheses and validated effects are distinguished | Met | Causal analysis page and its tests |
| 8 | Illegal state changes refused, interrupted rounds recover | Met | `test_transition_map...`, `test_recovery_after_restart` |
| 9 | History is versioned | Met | `test_snapshots_are_versioned_not_overwritten` |
| 10 | Ratio metrics evaluated with a suitable variance | Met | `test_jackknife_equals_delta_method`, false-positive and coverage simulations |
| 11 | DID checks trends before the test | Met | `test_did_flags_diverging_pretrends_and_few_units` |
| 12 | Failed strategies are not repeated | Met | `test_failed_strategy_is_not_proposed_again_and_is_blocked` |
| 13 | Inconclusive results do not change beliefs, no double counting | Met | `test_beliefs_are_evidence_gated_and_count_once` |
| 14 | Blocked actions never reach the connector | Met | `test_each_policy_rule_blocks`, `test_policy_change_after_approval_blocks_execution` |
| 15 | Repeated clicks and timeouts do not execute twice | Met | `test_timeout_after_commit_does_not_execute_twice` |
| 16 | Simulator truth never reaches the agent | Met | `test_hidden_simulator_state_never_reaches_the_model` |
| 17 | Five e-commerce rounds and four business demos | Met | `test_api_demo_isolation_reports_and_truth` |
| 18 | Multi-round reports in HTML, Markdown and PDF | Met, PDF through the browser's print dialog | Report tab |
| 19 | Benchmark shows only executed results | Met | `test_api_reports_not_evaluated_until_imported` |
| 20 | Comparison with general agents | **Not evaluated** | Export and import exist. Nobody has run the agents |

Not measured: usefulness for real account managers, quality of text from a real model, behavior on real account data.
