# Architecture (V2)

## Principles

- **Additive.** V2 is a set of new packages, tables and routes under `/api/v2`. V1 backend code changed only where V2 plugs in: route and table registration, start-up recovery, two settings, and a direction check that accepts other metric names.
- **Pure core, thin persistence.** Simulator, graph, attribution, statistics, policy and beliefs are plain functions. The app and the benchmark run the same code.
- **No new infrastructure.** SQLite, in-process work and the existing model gateway. One local user does not need a queue, a graph framework or a second database.

## Modules

| Package | Responsibility |
|---|---|
| `app/business` | Profiles, safe formulas, metric graph, attribution, field mapping, capability assessment |
| `app/rounds` | State machine, analysis, strategy step, evaluation, service, cross-round views, reports, demos |
| `app/experiments` | A/B and DID statistics, decision rules |
| `app/dsp` | Connector interface, Mock DSP, simulator, sync, scheduler |
| `app/governance` | Policy engine and autonomy levels |
| `app/learning` | Beliefs, bandit prototype |
| `app/benchmark` | Cases, scoring, adapter for external agents |
| `app/api/v2.py`, `app/db/models_v2.py` | Routes, tables |

## Agent roles

Roles are functions with clear inputs and outputs, not separate processes. Only one of them uses a language model.

| Role | Implementation | Model |
|---|---|---|
| Data | `dsp/store.py`, `business/mapping.py` | No |
| Diagnosis | `rounds/analysis.py` | No |
| Strategy | `rounds/strategy.py` | Yes, or rules in Demo Mode |
| Governance | `governance/policy.py` | No |
| Evaluation | `rounds/evaluate.py`, `experiments/` | No |
| Report | `rounds/crossround.py` | No, it reuses validated text |

## Strategy step

1. Build the **context pack**: facts with IDs, incidents, visible settings, action catalogue, unavailable metrics, at most six relevant past results and up to three knowledge-base sections. Fictional case studies are filtered out.
2. Ask the model for JSON: summary, hypotheses, strategies.
3. Validate: schema, citations, numbers, directions, unsupported causal claims, action limits, repeats of failed strategies, unavailable metrics.
4. On failure, ask once more with the exact problems. If it fails again, nothing can be approved.
5. Rank with a fixed formula: mean success belief × share of the KPI change × 0.25 for each earlier unproven test on this campaign.

| Memory | Where |
|---|---|
| Short term | Analysis and proposal of the current round |
| Episodic | `strategy_memory`, one row per finished test |
| Semantic | Knowledge base, and beliefs computed from episodic memory |

## Round states

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> DATA_READY
  DATA_READY --> ANALYZING
  ANALYZING --> DIAGNOSED
  DIAGNOSED --> COMPLETED: observation only
  DIAGNOSED --> STRATEGY_PROPOSED
  STRATEGY_PROPOSED --> PENDING_APPROVAL
  PENDING_APPROVAL --> APPROVED
  PENDING_APPROVAL --> REJECTED
  APPROVED --> EXECUTING
  EXECUTING --> OBSERVING
  EXECUTING --> FAILED
  FAILED --> APPROVED: retry
  OBSERVING --> EVALUATING
  EVALUATING --> OBSERVING: interim look
  OBSERVING --> ROLLED_BACK: emergency stop
  EVALUATING --> COMPLETED: kept
  EVALUATING --> ROLLED_BACK
  EVALUATING --> INCONCLUSIVE
```

The full map is in `app/rounds/states.py`. On start, interrupted steps go back to the last safe state. For an interrupted execution the connector is asked first: a change that is already live is adopted, not repeated.

## Simulation boundary

`MockDSP` keeps a `world` with hidden parameters: fatigue, saturation, drift, hidden incidents. The agent sees only connector output: reported rows and visible settings. True effects are stored apart and served by `/simulation/{id}/truth` after a round is decided. A test checks that hidden names never appear in a model request.

## Languages

English is the source language. The Chinese interface looks up text when it is rendered, so pages contain plain English and need no translation calls.

- `frontend/src/i18n/jsx-runtime.ts` wraps React's JSX factory. It joins neighbouring text in an HTML element, such as `Round `, `3`, ` is closed`, and translates it as one sentence. Titles, labels and placeholders are included.
- `zh.json` maps English to Chinese. `{0}` stands for any text, `{#0}` for a number or date, `[s]` for an optional plural. A placeholder never crosses a sentence end.
- Unknown text stays in English. Names, formulas and submitted values are not changed. `translate="no"` and `<Markdown original>` turn translation off.
- Charts from Recharts are outside our JSX, so their labels call `t()`.
- `backend/app/i18n` applies the same dictionary to exported reports. Tests check that both copies and their results match.
- Stored data, model prompts and validation stay in English. The validators only understand English, so translated text is never what a person approves.

To add wording, edit both `zh.json` files. To add a language, add a dictionary and an entry in `core.ts`.

## API

All paths start with `/api/v2`. Interactive documentation is at `/docs`.

| Path | Purpose |
|---|---|
| `GET, POST /profiles` | List profiles, save a new version |
| `POST /mapping/preview`, `/mapping/import` | Suggest a mapping, import after confirmation |
| `GET, POST /campaigns`, `GET /campaigns/{id}` | List, create, read with timeline and conclusions |
| `PUT /campaigns/{id}/autonomy`, `/schedule` | Autonomy level, sync schedule |
| `GET /campaigns/{id}/compare`, `/report` | Compare rounds, reports (`json`, `md`, `html`; `lang=en` or `zh`) |
| `POST /campaigns/{id}/rounds`, `GET /rounds/{id}`, `/facts` | Start and read rounds |
| `POST /rounds/{id}/{step}` | `analyze`, `propose`, `execute`, `evaluate`, `finish`, `close`, `cancel`, `retry`, `emergency-rollback` |
| `POST /rounds/{id}/strategies/add`, `/strategies/{id}/review` | Add, approve or reject |
| `GET /dsp/platforms`, `/dsp/connections`, `POST /campaigns/{id}/sync` | Platforms, connections, sync |
| `POST /simulation/{id}/advance`, `/fail`, `GET .../truth` | Simulation only |
| `GET, PUT /governance`, `GET /audit` | Limits, audit log |
| `GET /learning`, `POST /learning/simulate` | Beliefs and memory, bandit prototype |
| `GET /benchmark`, `/benchmark/bundle`, `POST /benchmark/run`, `/import` | Benchmark |
| `POST /demo/{key}` | One-click demos |

The `X-Workspace` header separates data. It is not authentication.
