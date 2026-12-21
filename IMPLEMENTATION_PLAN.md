# AdInsight Copilot V2 — Implementation Plan

Branch `feature/adinsight-v2`. Status is updated at the end of each phase and describes what exists in code.

## Phase 0 — Repository audit (2026-12-21)

**Baseline before any change:** clean work tree at `8296684`; backend 194 tests passed (96% coverage); frontend 74 passed; build passes.

| V1 module | State | V2 decision |
|---|---|---|
| Ingestion, KPI engine (`app/core`) | Works; one fixed e-commerce schema | Kept. V2 adds configurable mapping and a formula-driven metric engine beside it |
| Anomaly detection | Works on long series, no notion of a round | Kept for V1. V2 compares explicit baseline / observation windows per round |
| Fact pack, placeholders, validator | Works; ecommerce metric names hard-coded in the direction check | Numeric guard reused as is; V2 adds round-scoped fact IDs and causal-claim checks |
| LLM gateway (Mock / Anthropic / OpenAI-compatible) | Works; never run against a real model | Reused unchanged |
| RAG | 18 documents, 4 types | Reused; the strategy step filters by document type and leaves out fictional cases |
| Reports, review log | One dataset, one period | Kept. V2 adds multi-round reports |
| Rounds, strategies, execution, experiments, learning, DSP | Missing | New |

**Technical debt noted:** `create_all()` plus an additive column helper instead of a migration tool; single user, no authentication; Docker files never run; no CI.

## Architecture decisions

1. **Additive.** New packages and tables; V1 routes, tables and tests are untouched. New API under `/api/v2`.
2. **Pure core, thin persistence.** Simulator, metric graph, attribution, statistics, policy and learning are plain functions, so the benchmark runs the same code as the app.
3. **No new infrastructure.** SQLite, in-process jobs and the existing gateway. LangGraph, Celery, Redis and PostgreSQL are not added: one user on one machine does not need them. The round state machine is explicit code.
4. **The simulator's true parameters never reach the agent.** Agents see only what the connector reports.
5. **Statistics decide, LLM explains.** The LLM can propose candidates from an allowed action catalogue. Code validates, limits, executes and evaluates them.

## Phases

| Phase | Scope | Acceptance | Status |
|---|---|---|---|
| 1 Foundation | Business profiles, safe formulas, metric graph, mapping, capability assessment | 4 presets + custom; graph differs by data; unsafe formulas rejected | **Done** |
| 2 Rounds | Campaigns, rounds, state machine, immutable snapshots, attribution, causal chain, cross-round view | Illegal transitions refused; history never overwritten | **Done** |
| 3 Evaluation | A/B (delta method, SRM, power, peeking), DID (pre-trend, cluster inference, staggered), decision logic | Known-answer tests; type-I error and coverage checked by simulation | **Done** |
| 4 Mock DSP | Connector interface, simulator, sync, policy engine, execution, audit | Reproducible by seed; blocked actions never reach the connector | **Done** |
| 5 Learning | Evidence-gated memory, Beta-Bernoulli, contextual Thompson sampling, offline evaluation | Inconclusive results never update beliefs; no double counting | **Done** |
| 6 Product | V2 pages, five-round demo, multi-round report | Full loop usable from the browser without keys | **Done** |
| 7 Benchmark, docs | Benchmark framework, real runs, documentation | Only executed results recorded | **Done** |
| 8 Real DSP | Adapters for real platforms | Needs account access and authorization | Not started (P2) |

## Differences from the plan

- Phase 3 and most of Phase 4 were built before Phase 2, because rounds depend on them.
- The bandit is a prototype in a synthetic environment and does not rank campaign strategies.
- Mapping suggestions use rules. Model-assisted mapping is planned.
- Knowledge-base documents have no business-type metadata yet. They are filtered by document type.
- Tests have a fixed length. Early stopping for success is not offered.
- General agents A and B are not evaluated. The export, import and scorer are ready.

## Next

1. Evaluate the strategy step with a real language model.
2. Run agents A and B on the exported tasks.
3. Add harder benchmark cases: two causes at once, gradual change, noisy data written by someone else.
4. Read-only connector for one real platform, then sign-in and roles.

## Risks

| Risk | Mitigation |
|---|---|
| Simulator and engine share an author, so results look better than reality | Hidden parameters, null-effect calibration, several seeds, stated plainly in the docs |
| Early "success" from peeking or immature conversions | Planned duration, alpha spending, data-maturity gate |
| Scope larger than one iteration | P0 loop first; anything unfinished is listed as Planned |
