# Test Report

This report records only commands that were actually run and their real output. The summary and acceptance checklist come first; the phase-by-phase log follows.

**Environment:** macOS (Darwin 25.6), Python 3.12.16, Node 20.20.2 (conda env `adinsight`), Chrome headless for screenshots. No Docker, no LLM API key.

## 0.3.0 status (2026-12-21)

```
Backend   330 passed        (3 new)
Frontend  137 passed        (36 new)
Build     passes
```

- Eleven V2 page states are rendered in Chinese and searched for English sentences that were left over.
- Chinese and English reports contain exactly the same numbers.
- Both translators use the same dictionary and give the same results for a shared list of examples.
- Values submitted from translated lists stay unchanged.
- In a browser with real V1 data, all pages were scanned for missing translations and the gaps were filled.

**Found by the browser check:** the development server loaded a second copy of the translation code, so switching changed dates but not text. Unit tests had passed. The configuration is fixed and has its own test.

## V2 status (2026-12-21)

```
Backend   327 passed, coverage 95%     (194 from V1, 133 new)
Frontend  101 passed in 9 files        (74 from V1, 5 new route checks, 22 for V2)
Build     tsc and vite build pass
```

The backend suite was run in four parallel processes and the coverage data combined. `make test` runs the same tests in one process.

| Area | What is checked |
|---|---|
| Statistics | Published sample size, delta method agreement, false-positive rate and interval coverage by simulation, known effects for DID and staggered starts, all decision rules |
| Attribution | Contributions add up exactly, no dependence on order, traffic mix is not called a performance drop, inconsistent definitions are caught |
| Failures | Rate limit, timeout, timeout after the change was applied, outage, failed rollback, failed sync, restart during three different steps |
| Governance | 16 rule violations, a limit that changes after approval, automatic approval only at L3 in the simulation |
| Agent boundary | Hidden simulator values absent from the model request, seven kinds of invalid output regenerated once and then blocked |
| Learning | Only validated results count, one result counts once |
| Interface | Tests use responses exported from the real API (`make ui-fixtures`) |

**Browser check** on a copy of a real V1 database: upgrade kept all 13 V1 tables and row counts, V1 pages showed the earlier data, all V2 pages loaded, and a campaign was run by hand from creation to a kept change. The only console error was the expected refusal to start the next round too early.

**Found and fixed during testing**

| Problem | Effect |
|---|---|
| "Clicks (all)" was shortened to "clicks" | All clicks could be imported as link clicks |
| Newest days were compared before their conversions had arrived | A false 4% drop in the payment rate |
| Windows of different length were compared by total | GMV looked 43% lower instead of 27% |
| A failure in round 0 was read as "no failure" | The failed strategy could be proposed again |
| Cost metric blamed when its driver was just below the threshold | Wrong root cause in 2 of 48 development cases |
| Unproven strategies kept their rank | The same test was repeated every round |
| Bandit prior did not match the noise level | Too much exploration, higher regret |

**Correction:** a V1 test, "generation errors are shown", failed occasionally. An earlier version of this report blamed machine load. The real cause was a race in the report form: a client name typed just as the campaign list finished loading could be cleared. It is fixed in 0.3.0.

**Not tested:** a real language model in the strategy step, any real advertising platform, Docker, a clean machine, several users at once.

---

## V1 final status (Phase 8, 2026-12-18)

```
Backend   cd backend && python -m pytest --cov=app   194 passed, coverage 96%
Frontend  cd frontend && npm test                    Test Files 8 passed, Tests 74 passed
Build     cd frontend && npm run build               passes
```

Fresh-start walkthrough after `make reset`, in the in-app browser:
- An empty app showed "No data yet". **Load Demo Dataset** took **0.83 s** from click to KPIs (ingestion + anomaly detection + first metrics query).
- In-app navigation through all six pages gave **0 console errors**.
- `tests/test_e2e_demo_flow.py` runs the whole demo path through the API: load → insight → review → KB search → report → finalize → export → evaluation.

## Acceptance criteria (from docs/PLANNING.md §8)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| AC-01 | Demo dataset loads, KPIs within 5 s, SYNTHETIC label always visible | **Met** | 0.83 s in browser; e2e test asserts < 5 s; banner on every data page (tests check presence for synthetic data, absence for uploads) |
| AC-02 | CSV/XLSX upload, alias mapping, clear errors, quality report | **Met** | `test_ingestion.py` (20), upload dialog tests, browser upload of `sample_upload_messy.csv` |
| AC-03 | KPIs equal an independent calculation (< 1e-9); zero denominators show "—" | **Met** | `test_overview_matches_independent_computation` (4 scopes), `test_metrics.py`, report table test |
| AC-04 | Injected anomalies all detected; false positives recorded | **Met** | Demo seed 5/5, 0 FP. 20 held-out seeds 100/100, 5 FP incidents (precision 95.2%). No-injection data 0.55 false incidents per run |
| AC-05 | Every insight cites ≥ 1 valid fact; sources viewable | **Met** | Validator requires a fact on every hypothesis; evidence chips show the value or link the KB document |
| AC-06 | Numeric guard blocks invented numbers (100%) | **Met, with stated limits** | 240/240 (insights) + 16/16 (report) injected numbers caught; approval blocked; human edits re-checked. Not caught: numbers written as words; bare integers ≤ 31 without units are exempt |
| AC-07 | Every recommendation has a priority score, list sorted, formula visible | **Met** | Priority = Impact × (Confidence ÷ 3) ÷ Effort, Impact from Python; rescore re-ranks (browser + tests) |
| AC-08 | KB search shows source; fictional cases labelled | **Met** | KB page tests; 5 case studies carry "Fictional" badge and notice |
| AC-09 | Report has the required sections; numbers equal the snapshot; appendix disclaimer | **Met** | 8 sections (6 required + campaign table + appendix); `test_key_metrics_match_independent_computation`, `test_export_contains_all_sections_and_disclaimer` |
| AC-10 | Only DRAFT export until all sections approved; Final after | **Met** | `test_finalize_requires_all_sections_approved_and_export_watermark`; browser check of both states |
| AC-11 | Every review action logged with before/after | **Met** | `review_logs`; history endpoint and UI; tests on edit/approve/reject/reopen/rescore/regenerate |
| AC-12 | One-click evaluation, results stored, empty state without runs | **Met** | 6 suites (5 planned + retrieval); empty state test asserts no scores; runs stored and compared |
| AC-13 | Full flow works without an API key, Mock output labelled everywhere | **Met** | e2e test; "Mock LLM" badges on top bar, insights, report sections, appendix, evaluation caveat |
| NF-01 | New machine running within 10 minutes | **Not verified** | Never tested on a clean machine. Docker setup written but not run (no Docker here) |
| NF-02 | Core modules ≥ 80% test coverage | **Met** | metrics 97%, ingestion 99%, anomaly 95%, validator 98%, insights 99%, report 97%, eval runner 93% |
| NF-03 | API keys never reach the frontend, DB or repo | **Met** | `test_llm_settings_never_exposes_key`, call log has no key fields, `.env` git-ignored |
| NF-04 | 100k-row overview < 3 s | **Met** | 0.33–0.53 s per endpoint (Phase 1 benchmark) |
| NF-05 | Loading, empty and error states on every page | **Met** | Implemented per page; empty / error states covered by frontend tests |
| NF-06 | Nothing claims data comes from a real platform | **Met** | `grep` finds platform names only inside "Not from TikTok, Meta, Google…" disclaimers; KB test asserts none appear in documents |

### Not done / not measured

- **No real LLM was called or evaluated.** All AI text came from the Mock templates, so the quality and latency of real-model explanations are unmeasured.
- Docker images were never built.
- No LLM-as-judge; human acceptance rests on very few decisions.
- Detection ground truth is 5 synthetic scenarios; retrieval questions were written by the KB author.

---

## Phase 0 — Scaffolding (2026-12-18)

### Backend — `cd backend && python -m pytest --cov=app`

```
6 passed in 0.17s
TOTAL    266 stmts   0 miss   100% coverage
```

| Test | Verifies |
|---|---|
| `test_health` | `GET /api/health` returns 200 and the DB answers |
| `test_all_tables_created` | All 12 tables from PLANNING §4 are created on startup |
| `test_llm_settings_never_exposes_key` | With `LLM_API_KEY` set, the key never appears in the `/api/settings/llm` response |
| `test_default_llm_is_mock` | Default provider is `mock` |
| `test_dataset_cascade_delete` | Deleting a dataset deletes its `ad_records` |
| `test_openapi_available` | OpenAPI schema is served |

Key library versions installed: chromadb 1.5.9, pandas 2.3.3, scipy 1.18.1, fastapi 0.168.3, SQLAlchemy 2.0.59.

### Frontend — `cd frontend && npm test` / `npm run build`

```
Test Files  1 passed (1)
     Tests  9 passed (9)

dist/assets/index-*.css   11.68 kB │ gzip:  2.99 kB
dist/assets/index-*.js   219.05 kB │ gzip: 70.17 kB
✓ built in 1.24s
```

| Test | Verifies |
|---|---|
| renders all six navigation entries | Sidebar has Overview, Campaign Analytics, AI Insights, Knowledge Base, Report Generator, AI Evaluation |
| route `<path>` renders a page heading (×6) | Every route renders its page |
| shows Mock LLM badge | Top bar reads the LLM mode from the backend |
| not-found page | Unknown routes are handled |

Issue found and fixed during the phase: the first `npm run build` failed with `TS2591: Cannot find name 'process'` in `vite.config.ts`. Fixed by adding `@types/node`.

### Manual check (in-app browser)

- Backend on :8000 and Vite dev server on :5173 started together; the `/api` proxy works.
- The top bar shows `API 0.1.0` and `Mock LLM`, both loaded live from the backend.
- Sidebar navigation to AI Insights works and the active state highlights.
- Browser console: no errors.

### Not covered in Phase 0

- Docker images were **not** built or run: Docker is not installed on this machine. `docker-compose.yml` and both Dockerfiles are written but untested.

---

## Phase 1 — Data & Metrics Engine (2026-12-18)

### Backend — `cd backend && python -m pytest --cov=app --cov-report=term-missing`

```
79 passed in 2.39s
app/api/datasets.py      100%
app/api/metrics.py        99%
app/core/datasets.py     100%
app/core/demo_data.py     93%   (uncovered: file-writing branch of ensure_demo_files)
app/core/ingestion.py     99%
app/core/metrics.py       97%
TOTAL                     99%
```

| Test file | Tests | Verifies |
|---|---|---|
| `test_metrics.py` | 24 | Hand-computed CTR/CPC/CPM/CVR/CPA/ROAS. Ratio-of-sums (not mean of daily ratios). Zero denominators → `None`. All-unknown revenue → `None`. `change_pct` edge cases. Previous-period math. Daily/weekly (Monday) buckets. Breakdown shares sum to 1 |
| `test_ingestion.py` | 20 | Alias mapping (`Cost`, `Conv`, `Ad Set`, `Amount Spent`, `Results`…). `$`/`€`/thousands separators. `;` delimiter + BOM. cp1252. XLSX. Missing required → error with suggested mapping. Explicit mapping. Each bad-row type dropped and reported with the right row number. Warnings for clicks>impressions, duplicates, date gaps, missing revenue. Size/row limits |
| `test_demo_data.py` | 10 | Same seed → identical output. 9,720 rows. No real platform names. Disclaimer present. Each of the 5 injected anomalies is measurably present. Committed CSV equals generator output |
| `test_api_datasets_metrics.py` | 19 | **AC-03:** for 4 scopes (full period; C03; C03 × mobile; C05 zero-conversion window), every API KPI matches a separate plain-arithmetic recomputation from the raw CSV within 1e-9. Timeseries sums equal the overview. Upload / list / delete. XLSX + explicit mapping. 422 and 404 handling |

Plus 6 Phase 0 smoke tests (24+20+10+19+6 = 79).

Issue found during the phase: the first run had 9 failures, all caused by a bug in the test helper (`DataFrame.setdefault` does not exist). Fixed the helper; engine code unchanged.

### Performance (NF-04) — `scratch perf script, 100,000-row CSV (12.8 MB), temporary SQLite DB`

```
upload+validate+insert: 2.14s
overview (28d vs prev 28d): median 325 ms, max 339 ms (n=5)
overview (full 90d):        median 489 ms, max 518 ms (n=5)
timeseries day (90d):       median 494 ms, max 499 ms (n=5)
breakdown campaign (90d):   median 525 ms, max 531 ms (n=5)
```

Target < 3 s: met on this machine.

### Live API check (uvicorn on :8000)

`POST /api/datasets/demo` created dataset 1 (9,720 rows, `is_synthetic=true`). The default overview (2026-03-04 → 03-31 vs 02-04 → 03-03) returned all 11 metrics with changes. The campaign breakdown already shows the injected anomalies in period-over-period terms: C07 CPA +69% / CTR −40%, C03 CPA +30%, C12 CPA +19%. These are raw changes, not detection results; detection is Phase 3.

### Not covered in Phase 1

- No UI for upload or the dashboards yet (Phase 2).
- Date parsing uses month-first for ambiguous formats like `03/04/2026`. Day-first files would be misread. Recorded as a known limitation.

---

## Phase 2 — Dashboard UI (2026-12-18)

### Frontend — `cd frontend && npm test`

```
Test Files  4 passed (4)
     Tests  45 passed (45)
```

| Test file | Tests | Verifies |
|---|---|---|
| `src/lib/lib.test.ts` | 20 | Number formatting (`$606.3K`, `$29.47`, `1.03%`, `3.00x`, unknown → `—`). Change sign formatting. Good/bad polarity per metric (Spend neutral). Health rule bands. Date presets anchored to the end of the data and clamped to its start |
| `src/App.test.tsx` | 10 | Navigation. All 6 routes render. Mock LLM badge. Backend-unreachable state. 404 page |
| `src/components/data/UploadDialog.test.tsx` | 3 | Required-field check. Full flow: file → preview → Import disabled until Date is mapped → upload sends the user's mapping JSON → quality report shown. Backend validation error surfaced |
| `src/pages/pages.test.tsx` | 12 | Synthetic banner shown for synthetic data only. KPI values render exactly what the API returns. Default 28-day window request. Preset change re-queries. At-risk list. "No prior data" instead of zeros. Trend table view with aligned previous-period dates. Empty state → Load Demo. Campaign table sort / health filter / search. Dimension filter sent to API. Campaign detail scoped to the campaign. Unknown campaign error |

`npm run build`: passes. After splitting vendor/chart chunks: app 63 kB, vendor 206 kB, charts 420 kB (gzip 18 / 66 / 112 kB).

### Backend — `python -m pytest`

79 passed. `test_overview_defaults_and_compare` was extended for the comparison fix below.

### Browser walkthrough (in-app browser, Vite :5173 + uvicorn :8000)

| Step | Result |
|---|---|
| Overview with demo dataset | Banner, 11 KPI cards, trend chart with crosshair tooltip (current + aligned previous date), attention list, channel table |
| Attention list | Shows C07 and C03 as At risk and C12 as Watch, all three injected anomalies. C05 (3-day) and C10 (3-day) are diluted in a 28-day comparison, as expected before Phase 3 detection |
| Campaign Analytics | Sort by Health puts At risk first. Channel = Video leaves 2 campaigns |
| Campaign detail C03 | CVR trend drops from Mar 12. Device breakdown: mobile CVR −43.5%, CPA +76.6%; desktop roughly flat. Matches injected anomaly INJ-1 |
| Upload `sample_upload_messy.csv` via the dialog | All non-standard headers auto-mapped. Quality report: 11 rows, 9 loaded, 2 dropped (row 9 date, row 8 negative), 3 warnings (rows 10, 11, derived campaign id), exactly as documented in the file's README |
| Fresh page loads of `/`, `/campaigns`, `/campaigns/C07` | 0 console errors |

### Bugs found during the walkthrough and fixed

1. KPI change chips overflowed cards at narrower widths → moved under the value.
2. Chart legend listed "Selected period" twice (Recharts counted the area wash) and used series color for text → replaced with an HTML legend in text colors.
3. Spend increases were colored red as "bad" → Spend is now direction-neutral.
4. Health sort showed Healthy first → first click now shows At risk first.
5. Pinned campaign column drew over the top bar → z-index layering fixed.
6. **For a dataset with no earlier history, KPIs showed "vs $0", implying the previous period had zero spend.** The backend now returns `compare_period: null` when the comparison window is entirely before the data, and the UI says "No prior data to compare".
7. Missing React `key` on sortable table headers.
8. Minor: header alignment, input padding, inconsistent compact currency (`$4,793` next to `$13K`), `-0.0%`.

Also added: a route-level error boundary, so one broken page shows a message instead of a blank app.

### Not covered in Phase 2

- Dark mode is not implemented. The UI is light-only.
- Only checked at the in-app browser's width (~1200 px). Not tested at mobile widths.
- Docker still not tested (Docker not installed).

---

## Phase 3 — Anomaly Detection (2026-12-18)

### Method (deterministic, `app/core/anomaly.py`)

| Detector | Rule |
|---|---|
| Sustained shift (CPM, CTR, CVR, CPC, CPA, ROAS) | 7-day window vs preceding 21-day baseline. Flag if the metric worsened by ≥ 20% **and** a one-sided Mann-Whitney U test on daily values gives p < 0.001. Then: locate the change point, freeze the baseline, extend while the 3-day rolling value stays ≥ 10% worse |
| Overpacing (spend) | Daily spend ≥ 60% above the trailing 14-day median **and** robust z ≥ 3.5 (median/MAD) |
| Zero conversions | 0 conversions on a day where the trailing CVR implies λ ≥ 5 expected (Poisson P(0) = e^−λ) |

Only deteriorations are reported. Anomalies on one campaign with overlapping windows form one incident. The primary metric is picked by severity first, then the most upstream driver (CPM → CTR → CVR → CPC/CPA/ROAS). Root cause uses a counterfactual per segment and is labeled "concentrated" only if one segment explains ≥ 70% of the change **and** ≥ 15 points more than its traffic share.

### Detection quality — `cd backend && python -m scripts.evaluate_detection --seeds 20`

Raw output: [`docs/eval/anomaly_detection_eval.json`](eval/anomaly_detection_eval.json).

| Evaluation set | Injected anomalies found | Incidents (TP / FP) | Incident precision | Root cause correct | Spurious "concentrated" | Start-date error (median / max) |
|---|---|---|---|---|---|---|
| Tuning seed 20260101 (thresholds chosen while looking at this; optimistic) | 5/5 | 5 / 0 | 100% | 1/1 | 0 | 0 / 2 days |
| **Held-out seeds 1–20 (not looked at while tuning)** | **100/100** | **100 / 5** | **95.2%** | **20/20** | **0** | **0 / 3 days** |
| No-injection data, seeds 1–20 (pure noise) | n/a | 11 false incidents in 20 runs (0.55/run). 11 of 20 runs had zero alerts. By severity: 1 high, 1 medium, 9 low | — | — | — | — |

What these numbers do and don't show:
- The held-out seeds reuse the **same 5 injected scenarios** (same campaigns, dates, magnitudes) with different random noise. They measure robustness to noise, not detection of new anomaly types or smaller effects. Recall on unseen kinds of anomalies is **not measured**.
- All 5 held-out false positives were low or medium severity CPA/CVR drifts of 20–30%. Most were on C08, the campaign with the fewest conversions (~19/day).
- Changes made after the first run on the tuning seed (3 FP → 0): disabled one-day ratio spikes (mostly noise), α 0.01 → 0.001 (thousands of windows are tested), primary metric ranked by severity before funnel order, added the concentration rule. The held-out seeds were evaluated only after these were fixed.
- Detection time: median ~350 ms per 9,720-row dataset.

### Backend — `python -m pytest`

```
101 passed
app/core/anomaly.py          94%
app/core/anomaly_service.py 100%
app/eval/anomaly_eval.py    100%
app/api/anomalies.py         97%
TOTAL                        97%
```

`tests/test_anomaly.py` (22 tests):
- **Handcrafted series:** a flat series gives no anomalies. A CVR −40% shift is found with the right window, change and severity, with CVR as primary and CPA as related. A −10% drift is ignored. Improvements are ignored. Overpacing ×3. Zero conversions with λ ≈ 300 is flagged, λ ≈ 2 is not. Low-traffic volume gate. ROAS skipped without revenue. Hand-computed excess spend, lost conversions and lost revenue. Concentrated vs proportional attribution. One primary per incident.
- **Demo data:** 5/5, correct primary metric per incident, concentration only on C03.
- **Evaluation:** the scorer counts a false positive.
- **API:** auto-detection on dataset load, filters, related ids, evaluation endpoint, 400 for uploaded data, re-run replaces the previous run.

### Frontend — `npm test`

```
Test Files  4 passed (4)
     Tests  52 passed (52)
```

New or changed tests:
- Anomaly-based health.
- Anomaly headline built only from computed fields.
- Overview Top anomalies: primary only, in period, deep link.
- Campaign health column.
- Insights: incident list, detail facts, attribution copy, AI button disabled, all-metrics view, severity filter, related chips, deep link, re-run, empty state.
- Campaign detail anomaly list.

`npm run build`: passes (app 80 kB, vendor 207 kB, charts 420 kB).

### Browser walkthrough

| Check | Result |
|---|---|
| AI Insights | 5 incidents / 12 metric anomalies. Incidents: C07 CTR −43.3%, C03 CVR −34.7%, C12 CPM +54.2%, C10 spend +168%, C05 zero conversions (≈256 expected). Related metrics shown per incident |
| C03 detail | Baseline 3.22% → 2.10%, p < 1e-6, excess spend $10,397, lost conversions 399. Device: "Concentrated in mobile: 84% of the change with 63% of traffic" |
| C07 campaign chart | CTR band from Feb 27. The visible decay starts Feb 25 (5-day ramp), the 2-day start error in the table above |
| Campaign table Health | Exactly C03, C05, C07, C10, C12 At risk. The old period-over-period rule missed C05 and C10 |
| Client-side navigation through all 12 anomaly views + Campaigns + detail | 0 console errors |

Bugs found and fixed: the detail panel overflowed its grid column; stat labels were truncated. The ad-group attribution sentence ("Broad-based — no single ad group explains the change beyond its traffic share") was **false** when one segment explained 57% with 27% of traffic. It now states exactly what the rule tests: no segment explains ≥ 70%. Legend label without a comparison period.

### Not covered in Phase 3

- Positive anomalies (sudden improvements) are not detected.
- Account-level anomalies (summed across campaigns) are not detected, only campaign-level ones.
- Datasets shorter than ~4 weeks cannot be tested for sustained shifts (needs 7 + 21 days); only overpacing and zero-conversion rules apply.

---

## Phase 4 — LLM Gateway & Knowledge Base (2026-12-18)

### What was built

| Part | Details |
|---|---|
| LLM gateway (`app/ai/gateway.py`) | One entry point: provider selection, JSON parsing (bare or fenced), one retry on invalid or incomplete JSON, no retry on provider errors (the SDKs already retry transient failures). Every call is logged to `llm_calls` (provider, model, prompt version, tokens, latency, status). Prompt text and keys are never logged |
| Providers | `mock` (deterministic templates registered per prompt, labelled "Mock LLM"). `anthropic`: official SDK, default `claude-opus-5-5`, structured output via `output_config.format`, explicit `effort`, no sampling params, server-side refusal fallback (`fallbacks: "default"`), `refusal` / `max_tokens` stop reasons handled. `openai_compat`: openai SDK Chat Completions with `response_format=json_object` and the schema in the system prompt |
| Knowledge base | 18 original documents in `backend/data/kb/`: 5 metric definitions, 8 playbooks, 5 **fictional** case studies (each carries a "Fictional." notice and `fictional: true`). Chunked by `##` section into 76 sections |
| RAG (`app/ai/rag.py`) | ChromaDB persistent store. Embeddings computed by the app and passed explicitly. `local` = all-MiniLM-L6-v2 (ONNX, on this machine); `hash` = offline fallback. Startup sync adds, re-indexes and removes documents by content hash, and rebuilds if the vector store is empty. Retrieval with per-type quotas and one chunk per document. Anomaly queries built only from computed fields |
| API | `/api/kb/{status,documents,documents/{id},search}`, upload `.md`/`.txt`, delete uploads only (built-ins return 403). `/api/llm/test`, `/api/llm/calls` |
| UI | Knowledge Base page: grouped document list, semantic search with type filters and similarity scores, Markdown viewer, Fictional / Built-in badges, upload dialog, delete for uploads |

### Retrieval quality — `python -m scripts.evaluate_retrieval --embedding local|hash`

Raw output: [`eval/retrieval_eval_local.json`](eval/retrieval_eval_local.json), [`eval/retrieval_eval_hash.json`](eval/retrieval_eval_hash.json).

| Query set | Metric | MiniLM (default) | Hash fallback |
|---|---|---|---|
| A. 5 queries generated from the detected demo anomalies | Expected playbook, among playbooks: recall@1 / recall@3 / MRR | 0.80 / 1.00 / 0.90 | 0.80 / 1.00 / 0.90 |
| | Expected case study, among case studies: recall@1 / recall@3 | 1.00 / 1.00 | 1.00 / 1.00 |
| | Expected playbook inside the quota-based top 5 actually used for prompts | 5/5 | 4/5 |
| B. 22 hand-written questions, one expected document each, among all 18 docs | recall@1 / recall@3 / MRR | **0.545 / 0.955 / 0.729** | 0.364 / 0.727 / 0.563 |
| | Misses where the #1 result was a case study on the same topic | 6 of 10 | 5 of 14 |
| | Median search latency | 109 ms | 2 ms |
| Indexing 18 docs | Time | 3.7 s | 0.4 s |

How to read this:
- **The same author (me) wrote the documents and both query sets**, so these scores are optimistic. They show the pipeline works; they don't predict results on real users' wording.
- In set B, 6 of MiniLM's 10 rank-1 misses returned the matching fictional case study first (for example, a creative-fatigue question returned the creative-fatigue case before the playbook). That is arguably relevant but counted as a miss. One miss was genuinely wrong: "Blended conversion rate fell after we moved budget to prospecting" returned the tracking-outage case first. The expected audience playbook came 3rd.
- Phase 5 retrieves with type quotas, so the "playbook among playbooks" metric (A) is the one that matters for insights.

### Backend — `python -m pytest`

```
129 passed in 10.08s
app/ai/gateway.py            98%
app/ai/rag.py                94%
app/ai/llm/anthropic_provider.py  91%
app/ai/llm/openai_compat.py  68%   (error-mapping branches not exercised)
app/api/kb.py                89%
TOTAL                        96%
```

New tests: `test_llm.py` (16), `test_rag.py` (12). The SDK clients are replaced by fakes; **no real LLM API was called**.
- **Gateway:** parsing variants, success logged with request hash, retry after bad JSON, validation_failed after repeated bad JSON, provider error not retried, mock handler registry.
- **Anthropic provider:** exact request shape (`model`, `betas`, `fallbacks: "default"`, `output_config` with effort and json_schema, no `temperature` / `thinking`), plain endpoint for models without fallback support, refusal and max_tokens handling, mapping of 429 / 401 / connection errors.
- **OpenAI-compatible provider:** request shape, truncation.
- **Factory and API:** provider factory and config errors; `/api/llm/test` and the call log contain no key material.
- **RAG:** front matter, chunking with prefixes and overlap, labelling of built-ins (case studies fictional, **no real platform names in any document**), idempotent sync, add/update/remove/rebuild, search ordering and type filter, quotas and per-document dedup, anomaly query text, upload → search → delete, validation (403/422), additive DB migration keeps existing rows.

### Frontend — `npm test`

```
Test Files  5 passed (5)
     Tests  57 passed (57)
```

`KnowledgeBasePage.test.tsx` (5 tests):
- Status and grouped list.
- Search request body, including the type filter.
- Result opens the rendered document; built-in documents have no Delete.
- Uploaded documents can be deleted.
- Upload sends file, type and fictional flag.
- Unavailable-search state.

Build: app 95 kB, markdown 168 kB, vendor 207 kB, charts 420 kB (markdown split into its own chunk).

### Live checks (uvicorn :8000 + Vite :5173)

- First start with `EMBEDDING_PROVIDER=local` downloaded the model (cached in `~/.cache/chroma/onnx_models`) and indexed 18 documents / 76 sections.
- Search "conversions dropped to zero but clicks are normal": #1 was the fictional tracking-outage case, #2 the "Zero conversions" section of the conversion-metrics definition.
- Uploaded a test note through the dialog. Searched "should we spend less on Saturdays?" and the note ranked #1. Deleted it; the index went back to 18 / 76.
- `POST /api/llm/test` (mock): `ok: true`, logged in `/api/llm/calls`.

### Issues found and fixed

1. **Chroma 1.5.9 fails with `tokenizers` 1.0** (`'Tokenizer' object has no attribute 'enable_truncation'`). Pinned `tokenizers>=0.20,<1.0` in `requirements.txt`. A fresh install would have hit this.
2. **Re-indexing a changed document raised `UNIQUE constraint failed: kb_chunks.chroma_id`.** Old chunks were read through a stale relationship collection. Now they are deleted by `document_id`. Caught by `test_sync_add_update_remove_and_rebuild`.
3. UI: truncated result titles and wrapped badges; opened document appeared below the results; duplicate "Uploaded Uploaded" badge; lowercase shortened titles.
4. Tightened `anthropic>=2.20,<3` (the code needs `output_config` and `fallbacks`).

### Not covered in Phase 4

- **No real LLM provider was called.** No API key is configured on this machine. The Anthropic and OpenAI-compatible request shapes are verified against fakes and the installed SDKs' method signatures only.
- PDF upload to the knowledge base is not supported (`.md` / `.txt` only).
- Retrieval was not evaluated on queries written by anyone other than the document author.

---

## Phase 5 — AI Insights, Recommendations & Human Review (2026-12-18)

**All AI output in this phase comes from the Mock LLM.** Mock outputs are fixed templates that write placeholders from the fact pack. They test the pipeline, validation and review workflow. They say nothing about how well a real model explains anomalies. No real model was called.

### Pipeline (`app/ai/insights.py`)

1. **Fact pack** (`facts.py`): 40–50 facts per incident, all computed in Python with IDs `F1…`. They cover the 6 funnel metrics (baseline, window, change), volumes, impact, detection significance and segment attribution. The baseline and window are the same as the detection's (a test asserts that the CVR baseline and window equal the detector's values).
2. **Retrieval**: quota-based top 5 from the knowledge base (`K1…`). If the KB is unavailable, generation continues and the panel says so.
3. **Prompt** `anomaly_insight.v1.yaml`. Rules: numbers only as `{{F#}}` / `{{F#|abs}}` placeholders, every hypothesis and recommendation must cite evidence, case studies are fictional, no real platforms.
4. **Validation** (`validator.py`):
   - Pydantic schema.
   - Every cited ID and placeholder must exist.
   - Numeric guard: a bare number must match a fact of a compatible unit (`$` → currency, `%` → percentages, `x` → multiples), within display rounding.
   - Direction check per clause ("CPA rose" vs the sign of the CPA change).
5. **One corrective retry** with the validator's feedback. If it still fails, the output is stored, flagged, and approval is blocked.
6. **Priority** = Impact × (Confidence ÷ 3) ÷ Effort. Impact comes from Python (estimated excess spend); Confidence and Effort come from the model and can be changed by the reviewer.
7. **Review state machine** (`review.py`): approve (only if the current text passes validation), reject, edit (re-validated against the same facts), reopen, rescore. Every action goes into `review_logs` with before/after text. Regenerating or re-running detection supersedes old items but keeps their history.

### AC-06 — injected hallucinations (`test_injected_hallucinated_numbers_are_always_caught`)

| Setup | Result |
|---|---|
| 5 incidents × 6 text fields (summary, hypothesis title / explanation, recommendation action / rationale / expected effect) × 8 wrong-number forms (`61%`, `$12,345`, `3.7x`, `$48.2K`, `1.93%`, `4,812`, `1.6M`, `$7.77`) | **240 / 240 caught** |
| Every fact written out as digits in its displayed format | 0 false positives |

**Bug found by this test.** The first run caught **234 / 240**. `"ROAS is now 3.7x"` passed on C10 because the matcher also tried compact scaling (×1000) on numbers that had no K/M suffix, and 3,700 fell within tolerance of a currency fact. Fixed in two ways: scaling now applies only when the suffix is present (tolerance comes from the displayed digits), and units must be compatible, so a CVR of 3.22 written as `3.22x` or `$3.22` is now flagged.

Also fixed: a false-positive contradiction ("CVR fell 40% and CPA rose" was read as "CVR … rose"). The check is now clause-aware and assigns each verb to the nearest metric before it.

Known limits of the numeric guard:
- Bare integers ≤ 31 with no unit are exempt (counts and durations such as "7 days").
- A wrong number written as words ("about twelve thousand") is not detected.

### Mock output on the 5 demo incidents (live API, MiniLM retrieval)

| Incident | Validation | Placeholders | Evidence refs | KB sections cited |
|---|---|---|---|---|
| C07 CTR drop | passed, 1st attempt | 8 | 10 | Engagement metrics, Creative-fatigue playbook |
| C03 CVR drop (mobile) | passed | 11 | 12 | Conversion metrics, Landing page / mobile playbook |
| C12 CPM rise | passed | 7 | 14 | Delivery metrics, Auction playbook, fictional holiday-CPM case |
| C10 overpacing | passed | 6 | 12 | Budget-pacing playbook, fictional budget-cap case |
| C05 zero conversions | passed | 5 | 12 | Fictional tracking case, Conversion metrics, Tracking-QA playbook |

`POST /api/insights/generate` took 0.108–0.119 s per incident. Nearly all of that is retrieval; mock "LLM" latency is about 0 ms. **This is not representative of a real model.**

### Backend — `python -m pytest`

```
163 passed in 6.31s
app/ai/facts.py           98%
app/ai/validator.py       98%
app/ai/insights.py        99%
app/ai/review.py          95%
app/ai/mock_templates.py  93%
app/api/insights.py       95%
TOTAL                     96%
```

`tests/test_insights.py` (34 tests):
- **Fact pack and formatting:** fact pack consistent with detection; formatting of every unit; placeholder rendering.
- **Validation:** all 5 mock outputs pass; AC-06 injection; correct digits accepted; unknown and uncited references; contradiction; 5 schema-error cases.
- **Pipeline:** end to end with priority formula and sorting; retry with feedback (2 calls logged); persistent violation stored, flagged and approval blocked; a wrong-number human edit stays blocked; a correct edit can be approved; unusable output raises; regenerate supersedes and keeps history; KB unavailable; re-detection supersedes.
- **API:** generating from a related anomaly maps to the primary; full review transition matrix incl. invalid transitions (409/422); rescore; history; status; recommendations sorted.

### Frontend — `npm test`

```
Test Files  6 passed (6)
     Tests  63 passed (63)
```

`InsightPanel.test.tsx` (6 tests):
- Generate request.
- Mock label, verified badge, evidence resolution with unknown IDs flagged.
- Ranking; Approve disabled for invalid items; approve request.
- Edit request; rescore request.
- Model inputs and review history.
- Generation error message.

Also updated: the Phase 3 insights test (the AI button is now enabled).

### Browser walkthrough (C03)

1. **Generate:** Mock label, "All numbers verified against facts", hypotheses, 3 ranked recommendations, evidence chips resolving to values (`F41 84%`) and KB links.
2. **Edit with a wrong number:** recommendation 1 edited to "…save about $15,000 per week". It showed "Validation failed — approval blocked. Numbers not found in the facts: '$15,000'", and Approve was disabled.
3. **Edit with the computed figure:** re-edited to use "$10,397", the computed excess spend. Approve was enabled, then approved.
4. **Rescore:** recommendation 2 effort changed from Medium to High. Priority went from $5.2K to $3.5K (10,397 × 3/3 ÷ 3) and the list re-ranked.
5. **History:** `/api/ai-items/7/history` shows edit, edit, approve with before/after text. Item 6 shows the rescore with old and new priority.

Bug found: hypothesis 2 was rendered inside the last bullet of hypothesis 1 (no blank line after the list). The Markdown renderer was fixed.

### Not covered in Phase 5

- **No real LLM.** Explanation quality, hallucination rate and latency of a real model are unmeasured. The Phase 7 evaluation will report Mock results as Mock.
- One reviewer identity ("local-user" by default); no authentication.
- The numeric guard does not catch numbers written as words.

---

## Phase 6 — Report Generator (2026-12-18)

All narrative text in this phase is from the **Mock LLM** (fixed rules over the report facts). The report appendix says so. No real model was called.

### What was built (`app/ai/report.py`, `app/api/reports.py`, Report Generator page)

| Section | Source | Review |
|---|---|---|
| Executive Summary | AI narrative (`report_narrative.v1`) | Required |
| Key Metrics | Python table: 11 KPIs, this period vs previous | Not needed (computed) |
| Performance Highlights | AI narrative | Required |
| Issues & Root-Cause Analysis | AI narrative; cites detected anomalies (A#). Calls a cause "reviewed" only if the insight was approved | Required |
| Campaign Breakdown | Python table | Not needed |
| Recommendations | **Only approved recommendation items**, verbatim | Already reviewed in AI Insights |
| Next Steps | AI narrative; must cite approved recommendations (R#) | Required |
| Appendix | Template: data source, synthetic-data disclaimer, calculation rules, detection method, how AI was used (says "Mock LLM" when applicable) | — |

- Narrative validation reuses the Phase 5 checks per section: placeholders only, unknown-reference check, numeric guard. The direction check runs on the executive summary only, because other sections describe individual campaigns whose direction can legitimately differ from the total.
- There is one corrective retry with feedback.
- **Finalize** is refused (409) unless all 4 AI sections are approved. Exports of a non-final report start with a DRAFT banner (Markdown) or carry a DRAFT watermark (HTML). Reopening or editing a section of a final report returns it to draft. Regenerating supersedes the old sections (history kept) and bumps the version.
- Export: Markdown download, and self-contained printable HTML (browser Print → PDF).

### AC-09 / AC-10 — `tests/test_reports.py` (13 tests)

| Test | Verifies |
|---|---|
| `test_key_metrics_match_independent_computation` | Spend, Conversions, CPA, ROAS and CTR in the report table equal a plain-pandas recomputation from the raw CSV for C03+C04, Mar 4–31 |
| `test_narrative_numbers_all_come_from_facts` | Every number in the 4 narrative sections is a rendered fact value; no `{{` left |
| `test_campaign_table_and_snapshot_consistent` | Only the selected campaigns appear; spend shares sum to 100% (±1 rounding) |
| `test_only_approved_recommendations_and_reviewed_causes_appear` | An unapproved recommendation is excluded. Before the insight is approved, the issue says "being investigated"; after approval and regeneration, it names the reviewed cause; version becomes 2 |
| `test_no_recommendations_message` | Campaign without anomalies: "No issues were detected" plus a no-approved-recommendations note |
| `test_finalize_requires_all_sections_approved_and_export_watermark` | **AC-10:** finalize refused at 0/4 and 3/4, allowed at 4/4. Exports are draft-labelled (filename `-draft.md`, banner, HTML watermark) until final. Final exports have no DRAFT. Reopening returns to draft |
| `test_export_contains_all_sections_and_disclaimer` | All 8 section headings, the synthetic-data disclaimer, and "Mock LLM" disclosure |
| `test_section_edit_is_validated_against_report_facts` | Editing in "$250,000" blocks approval; editing in the real spend figure passes |
| `test_injected_numbers_in_narrative_are_caught` | 4 wrong numbers × 4 sections: **16 / 16 caught** |
| `test_unknown_reference_and_contradiction` | Unknown `R99` and "CPA decreased" (CPA rose) both fail their section |
| `test_retry_then_success_and_unusable_output` | Validator feedback triggers one retry; schema garbage twice raises |
| `test_regenerate_supersedes_sections` | Old sections are superseded and can no longer be approved |
| `test_api_validation_and_listing` | 404 / 422 cases, default period (last 28 days), detailed tone, list, delete |

### Backend — `python -m pytest`

```
176 passed in 14.92s
app/ai/report.py      97%
app/api/reports.py    98%
TOTAL                 96%
```

### Frontend — `npm test`

```
Test Files  7 passed (7)
     Tests  69 passed (69)
```

`ReportsPage.test.tsx` (6 tests):
- Brand helper.
- Brand selection fills campaigns and the client name; exact POST body.
- Finalize locked at 3/4; draft-labelled export links.
- Finalize at 4/4 switches to the final download.
- Data vs AI section rendering; approving a section updates readiness.
- Generation error shown.

Build passes.

### Browser walkthrough

1. Report Generator → ticked the brand "Lumelle Skincare". Both campaigns were selected and the client name filled in. Generated with Mar 4–31.
2. Report showed "0/4 AI-written sections approved", Finalize locked, "Download draft .md". The amber note said no recommendations were approved. That was correct: the Phase 5 timing run had regenerated the C03 insight, which superseded the recommendation approved earlier.
3. Approved the 4 sections → "4/4", Finalize enabled → **Final**. The button became "Download .md".
4. Opened Printable HTML: clean layout, synthetic-data notice, tables right-aligned, **no watermark**.
5. Reopened one section via the API → status `draft`, 3/4, and the HTML export contained the DRAFT watermark again.

Fixes during the phase: the report now scrolls into view after generation (at this window width it sits below the form). The review hook was generalized so the same controls work for insights and report sections.

### Not covered in Phase 6

- No native PDF file. PDF is via the browser's print dialog from the HTML export.
- English only. No scheduled or emailed reports.
- Narrative quality from a real model is untested (Mock only).

---

## Phase 7 — AI Evaluation (2026-12-18)

### What was built

- `app/eval/runner.py` executes the **production pipelines** (`run_pipeline()` for insights, `dry_run_narrative()` for the report narrative) and scores them. These dry-run paths persist nothing except the LLM call log, so evaluation never adds items to the review queue (tested).
- Runs are stored in `eval_runs` / `eval_results` with provider, model, prompt versions and embedding model, for comparison over time. `POST /api/eval/runs` runs in the background; the page polls. A run left `running` by a crashed server is marked failed on the next start.
- **AI Evaluation page:**
  - Empty state until a run exists. **No sample or placeholder scores are ever shown.**
  - Six scorecards, a prominent Mock caveat, case-level results with a "failed only" filter, and a run-history table for comparison.

| Suite | Metrics |
|---|---|
| Numeric accuracy | Share of numbers in AI output that match computed facts (insights for every incident + the report narrative); numbers via placeholders vs typed; first-attempt / final validation pass rate |
| Anomaly detection | Recall, precision, F1 and root cause on the demo seed (tuning set). Recall and precision on held-out seeds 1–5. Synthetic data only; otherwise skipped with a reason |
| Factual consistency | Citation validity, share of hypotheses citing ≥1 fact, direction-contradiction rate. **No LLM-as-judge**: the page says "not implemented" |
| Recommendation validity | 5 rule checks (action verb, target, evidence, specific / not vague, expected effect). Expected category ranked first / anywhere (vs the generator's ground truth). **Human acceptance from the review log** |
| Latency | LLM call and end-to-end (facts + retrieval + LLM + validation) p50 / p95 / max |
| Retrieval | The 22 hand-written questions (recall@1/@3, MRR) and anomaly → playbook rank |

### Actual run on this machine (Mock LLM, MiniLM retrieval) — raw: [`eval/eval_run_mock_latest.json`](eval/eval_run_mock_latest.json)

> These numbers measure the pipeline, validators and templates, **not** a language model. The Mock writes only placeholders, so 100% numeric accuracy is expected by construction.

| Suite | Result |
|---|---|
| Numeric accuracy | 100% (59 / 59 numbers, all via placeholders, 22 of them in the report narrative; 0 typed). Validation passed on the 1st attempt 5/5 |
| Anomaly detection | Demo seed: recall 100%, precision 100%, F1 100%, root cause 1/1. Held-out seeds 1–5: recall 100%, precision 96.2% |
| Factual consistency | Citation validity 100% (60 refs), grounded hypotheses 100%, contradictions 0 in 33 sentences |
| Recommendation validity | Rule checks 100% (15 recommendations). Expected category ranked first **80%** (4/5: for C03 the budget-shift recommendation outranks the landing-page fix). Category present 100%. Human acceptance 100% **of 1 decision** (too few to mean anything) |
| Latency | LLM call p50 0.1 ms (Mock). End-to-end p50 115 ms, p95 197 ms, max 217 ms (almost all retrieval) |
| Retrieval | Recall@1 54.5%, recall@3 95.5%, MRR 0.73. Anomaly → playbook @1 80%, @3 100% |
| Whole run | 5.7 s, 48 case results (10 "failed" = the 10 questions whose expected document was not ranked 1st) |

### Proving the metrics can fail — `test_scores_drop_for_a_bad_model`

A scripted "bad model" returns valid JSON but adds an invented `$123,456`, a contradiction ("CTR rose 12%" while CTR fell), a fake citation `K42` and a vague recommendation ("Optimize the campaign"). Results:
- Numeric accuracy < 100% (≥ 5 typed violations), and the first-attempt pass rate is 0.
- Citation validity < 100% and grounded hypotheses < 100%.
- Contradictions ≥ 1.
- The recommendation rule pass rate falls, with "specific" < 100%.

So the Mock's perfect scores come from the Mock, not from lenient metrics.

### Tests

```
Backend  python -m pytest   193 passed   (app/eval/runner.py 93%, metrics.py 97%, api/evaluation.py 98%; total 96%)
Frontend npm test           Test Files 8 passed, Tests 74 passed
Build    npm run build      passes
```

**`tests/test_eval.py` (17 tests):**
- **Metric functions:** number counting, citations, contradictions, rule checks incl. vague and verbless cases, percentiles.
- **Mock run:** all 6 suites, the Mock label and caveat, results stored, **no AI items created**.
- **Bad model:** scores drop.
- **Human acceptance:** computed from real review actions, and it **survives regeneration**.
- **Uploaded data:** detection is skipped for non-synthetic data.
- **API:** run lifecycle; 404, 422 and 409 (concurrent run / deleting a running run); stale runs failed on startup.

**`EvaluationPage.test.tsx` (5 tests):**
- Empty state with no scores.
- Start request.
- Scorecards incl. caveat, skipped suite and the failed-only filter.
- History comparing a real-model run with a Mock run; selecting a row switches the view and the caveat.
- Failed state.

### Bugs found during the walkthrough and fixed

1. **Human acceptance showed "0 reviews"** even though a recommendation had been approved in Phase 5. It counted current statuses, and regeneration had superseded the approved item. Now it uses the last approve/reject per item from the review log (reopen clears it). A regression test was added.
2. The case-level table showed only the 5 results present while the run was in progress. The detail query is now keyed on run status, and it shows all 48 results.

### Not covered in Phase 7

- **No real-model evaluation.** No API key is configured on this machine. Set `LLM_PROVIDER` and a key, then press Run evaluation; results appear next to the Mock run in the history table.
- No LLM-as-judge for claim-level faithfulness. Consistency is rule-based only (citations, numbers, direction).
- Ground truth covers 5 injected scenarios. Human acceptance currently rests on 1 decision.

---

## Phase 8 — Polish & Delivery (2026-12-18)

- Removed leftover phase references from the UI and the unused placeholder component.
- Added `tests/test_e2e_demo_flow.py` (full demo path through the API, AC-01 timing).
- Added `make` targets for the offline evaluations, demo-data regeneration and `make reset`.
- Docker: backend copies only `app/`, `data/` and `scripts/`; there is a health check, and the embedding model is cached on a volume. **Still untested** (no Docker).
- Ran `make reset` and walked through from an empty app (see the summary at the top).
- Seeded a reviewed demo state (approved C03 insight and recommendation, finalized report, one evaluation run) and rendered the six README screenshots with headless Chrome using a temporary profile.

Bugs found and fixed:
1. Markdown tables inside the app ignored column alignment (numbers left-aligned). The renderer now keeps remark-gfm's `textAlign`.
2. Test isolation. After the e2e test was added, `test_mock_run_covers_all_suites…` failed: it assumed no reviews existed in the shared test DB, but since the Phase 7 fix acceptance is counted from the review log. The assertion now checks consistency (rate is null ⇔ zero decisions) instead of assuming an empty DB.

Final runs: backend 194 passed (96% coverage); frontend 74 passed; build passes.
