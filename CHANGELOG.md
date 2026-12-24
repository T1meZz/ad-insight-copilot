# Changelog

## Unreleased

### Added
- Uploads in the public demo: private to the visitor, small, and deleted when idle. A sample file and a one-click first analysis.
- Public demo mode with a private, temporary database for every visitor, a single-container image, a Render Blueprint, a smoke test and a workflow that checks the image. Off by default.
- Phone and tablet layout: the side menu becomes a drawer below 1024 px, and wide tables scroll inside their card.

### Fixed
- Malformed CSV and JSON files could use hundreds of megabytes or never finish. They are now refused at once.
- Reasons for a refused field mapping were not shown.
- Parsing an upload blocked all other requests.
- Names from uploaded files were not escaped in the HTML export of client reports.

## 0.3.0 (2026-12-21)

### Added
- Chinese interface with a language switch in the top bar. English stays the default, and the choice is remembered.
- Chinese optimization reports in the app, as Markdown and as HTML (`lang=zh`).
- `README.zh-CN.md`.

### Fixed
- A client name typed just as the campaign list loaded could be cleared in the report form.

## 0.2.0 (2026-12-21)

### Added
- Closed-loop optimization rounds with state machine, snapshots, approval, rollback and audit log.
- Business profiles for four business types and custom metrics, safe formulas, field mapping for CSV, XLSX and JSON.
- Metric graph, Shapley attribution, rate and mix decomposition, causal chain.
- A/B and difference-in-differences evaluation, guardrails and decision rules.
- Mock DSP simulator, connector interface, sync with revision, reconciliation, retry and optional schedule.
- Policy engine, autonomy levels L0 to L3, emergency stop, circuit breaker.
- Strategy memory, Bayesian beliefs, experimental bandit.
- Multi-round reports, four demos, benchmark with import for external agents.
- Pages: Optimization Campaigns, Learning Center, DSP Integration, Business Setup, Benchmark Center.
- 19 database tables, created on start. V1 tables are unchanged.

### Changed
- The menu has two groups. V1 pages and routes stay where they were.
- `direction_contradictions` accepts other metric names. V1 behavior is the same.

### Fixed
- Rendered Markdown no longer remounts on every update.

## 0.1.0 (2026-12-18)

First version: dashboards, anomaly detection, AI insights with verified numbers, knowledge base, client reports, AI evaluation.
