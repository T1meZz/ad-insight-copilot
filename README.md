# AdInsight Copilot

**English** | [中文](README.zh-CN.md)

**An advertising optimization agent that diagnoses campaigns, tests one approved change at a time, and learns only from results that a controlled test supports.**

![Five optimization rounds with effects, intervals, results and decisions](docs/screenshots/v2-timeline.jpg)

**[Open the live demo](https://ad-insight-copilot.onrender.com/optimize)**. It sleeps when unused, so the first visit can take about a minute.

> **Everything runs on simulated or synthetic data.** The Mock DSP is a simulator. No advertising platform is connected, no real budget can be changed, and all brands are fictional.

## The problem

Dashboards show that ROAS fell. They do not say which driver moved it, whether last week's fix worked, or whether the team is about to repeat something that already failed. Before-and-after comparisons make this worse, because markets drift, creatives age and conversions arrive late.

AdInsight closes the loop:

```mermaid
flowchart LR
  D[Sync data] --> A[Find anomalies] --> R[Trace the driver] --> S[Propose strategies] --> P[Policy check] --> H[Human approval] --> X[Run as a test] --> E[Evaluate against control] --> K{Keep or roll back} --> L[Update beliefs] --> D
```

## Design rule

**Code computes facts. The language model interprets. Statistics evaluate. People decide.**

| Question | Answered by |
|---|---|
| What changed, and by how much? | Python, from summed volumes |
| Which driver and segment did it come from? | Metric graph, exact Shapley attribution, rate and mix decomposition |
| Why might it have happened? | Language model, as labelled hypotheses with alternatives and missing evidence |
| Did the change work? | A/B test, or difference-in-differences when users cannot be split |
| Is it allowed? | Policy engine, then a person |

The interface keeps four kinds of statement apart: observed fact, mathematical attribution, business hypothesis and causally validated effect.

## What is implemented

| Area | Status | Notes |
|---|---|---|
| Business profiles: e-commerce, apps, leads, brand, custom | **Implemented** | Versioned KPIs, funnels, formulas, guardrails, windows |
| Data mapping for CSV, XLSX and JSON | **Implemented** | Blocks lookalike fields such as all clicks for link clicks. Mapping suggestions use rules, not a model |
| Metric graph, attribution, causal chain | **Implemented** | The graph contains only what the data supports |
| Optimization rounds with state machine, snapshots, audit log | **Implemented** | Failed, interrupted and rolled-back rounds are covered by tests |
| A/B and difference-in-differences evaluation | **Implemented** | Checked against known effects: see [Results](#results) |
| English and Chinese interface | **Implemented** | Switch in the top bar, English by default. Client reports and knowledge documents stay in English |
| Policy engine, approval, execution, rollback | **Implemented** | Limits are demo values |
| Strategy memory and Bayesian beliefs | **Implemented** | Inconclusive results never change a belief |
| DSP connection, sync, execution | **Simulated** | Mock DSP only. The connector interface is ready for real platforms |
| Contextual bandit | **Experimental** | Synthetic environment only. It does not choose campaign strategies |
| Strategy text from a real language model | **Not evaluated** | Works through the existing gateway, but no API key was available. Default output is rule-based and labelled |
| Google DV360, The Trade Desk, Amazon DSP, TikTok and Meta ad managers | **Planned** | Needs accounts and authorization |

The first version's features are unchanged: dashboards, anomaly explanations, knowledge base, client reports and AI evaluation. They are the "Insights" group in the menu.

## Quick start

Requirements: Python 3.11 or 3.12, Node 18 or later. No API key.

```bash
cp .env.example .env
make install
make dev
```

Open <http://localhost:5173/optimize> and choose **E-commerce, five rounds**. The demo takes a few seconds. The operator's choices are scripted; every result comes from the simulator and the evaluation engine. A guided tour is in [DEMO_GUIDE.md](docs/DEMO_GUIDE.md).

## Architecture

```mermaid
flowchart TB
  UI[React workspace] --> API[FastAPI /api/v2]
  API --> SVC[Round service: state machine, snapshots, audit]
  SVC --> AN[Metric graph and attribution]
  SVC --> ST[Strategy step: context pack, model, validator]
  SVC --> PO[Policy engine]
  SVC --> EV[A/B and DID evaluation]
  SVC --> ME[Strategy memory and beliefs]
  SVC --> CO[Connector interface]
  CO --> SIM[Mock DSP simulator]
  SIM -. hidden true effects .-> TR[Shown to people after the decision, never to the agent]
  SVC --> DB[(SQLite)]
```

React, TypeScript, FastAPI, SQLAlchemy, pandas and SciPy. No agent framework, queue or extra database: the round state machine is 20 lines of explicit transitions. Details in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results

All numbers come from [`docs/eval/benchmark_v2.json`](docs/eval/benchmark_v2.json), produced by `make eval-benchmark` on synthetic data.

| Question | Result |
|---|---|
| Does the 95% interval contain the true effect? | A/B 227 of 240, DID 189 of 200 |
| How often is an effect reported when there is none? | A/B 10 of 160, DID 8 of 160. Target 5% |
| Is the root cause right? | 120 of 120 cases. A fixed "largest change" rule gets 24 |
| Does memory avoid wasted tests? | When the obvious fix does nothing: 0 unproductive repeats with memory, 48 without, in 160 tests each |
| Does memory raise the final KPI? | **Not proven.** +2.5%, 95% interval -0.4% to +5.5%. No difference when the diagnosis is right the first time |
| How do general-purpose agents compare? | **Not evaluated.** Task files and an import tool are included |

The perfect diagnosis score mainly shows that the test cases are easy. The simulator and the diagnosis code share an author, and each case has one clean cause. It says nothing about accuracy on real accounts. See [BENCHMARK_RESULTS.md](docs/BENCHMARK_RESULTS.md).

## Tests

```bash
make test
```

353 backend and 142 frontend tests, including API failures, timeouts after a change was applied, restarts in the middle of a step, failed rollbacks, late conversions and blocked policies. See [TEST_REPORT.md](docs/TEST_REPORT.md).

## Limitations

- No real advertising data, ad account or language model has been used with the optimization loop.
- The simulator has one campaign with four ad groups and twelve regions. Real auctions are messier.
- In the Chinese interface, free text from a real language model stays in English, because the number and causal checks are written for English.
- One local user, no authentication. Workspaces separate data but are not access control.
- One test at a time per campaign. Tests have a fixed length.
- Docker files exist but have not been run.

## Documentation

| Document | Content |
|---|---|
| [PRODUCT_REQUIREMENTS.md](docs/PRODUCT_REQUIREMENTS.md) | Users, scope, acceptance criteria |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modules, state machine, agent boundary, API |
| [DATA_SCHEMA.md](docs/DATA_SCHEMA.md) | Profiles, mapping, tables, migration |
| [EVALUATION_METHODOLOGY.md](docs/EVALUATION_METHODOLOGY.md) | Attribution and statistics |
| [SECURITY_AND_GOVERNANCE.md](docs/SECURITY_AND_GOVERNANCE.md) | Autonomy levels, policies, known gaps |
| [DSP_CONNECTOR_GUIDE.md](docs/DSP_CONNECTOR_GUIDE.md) | How to add a real platform |
| [DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | Ten-minute walkthrough |
| [PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md) | Public demo: deployment, limits, risks |
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | Setup, configuration, upgrade |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [CHANGELOG.md](CHANGELOG.md) | Plan, status, changes |
| [PLANNING.md](docs/PLANNING.md) | Original plan of the first version |
