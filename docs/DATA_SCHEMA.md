# Data schema (V2)

## Business profile

A profile is versioned JSON, validated by `BusinessProfile` in `app/business/profiles.py`. Saving creates a new version, and each round keeps the version it ran with.

| Field | Meaning |
|---|---|
| `funnel`, `extra_fields` | Data fields, in funnel order, plus inputs such as spend |
| `metrics` | Metric definitions, see below |
| `primary_kpi`, `guardrails` | What a test optimizes, and what may not get worse by more than a limit |
| `windows` | Reference, observation and learning days, conversion delay |
| `anomaly_alpha`, `min_business_lift` | Detection threshold, smallest effect that matters |
| `currency`, `timezone`, `attribution_window` | Must match imported data |

| Metric field | Meaning |
|---|---|
| `formula` | Over data fields, applied to sums: `revenue / spend` |
| `decomposition` | The same metric through other metrics: `1000 * ctr * cvr * aov / cpm`. It defines the graph |
| `direction_of_improvement` | `higher`, `lower` or `neutral` |
| `aggregation_method` | `ratio_of_sums`, or `sum` and `sum_of_daily`, which are compared per day |
| `anomaly_min_change`, `metric_definition_version` | Threshold, version |

Formulas allow names, numbers, `+ - * /` and parentheses. They are parsed, never executed. Division by zero gives no value, not zero. If a decomposition does not reproduce the metric within 1%, it is not used for attribution.

## Import

One campaign per file, one row per day and segment. Rows of several campaigns would be added together. JSON can be a list of rows or an API response that holds one under `data`, `rows` or `results`. `date`, `impressions` and `spend` are required. Segment columns: `ad_group`, `device`, `audience`, `geo`, `arm`, `channel`, `creative`. An `arm` column with `control` and `treatment` allows an A/B evaluation.

| Check | Result |
|---|---|
| Lookalike field, for example all clicks as link clicks, reach as impressions, a rate as a count | Blocked |
| One column used twice, required field missing | Blocked |
| Other currency without an exchange rate, other time zone or attribution window | Blocked |
| Unreadable date, negative value, exact duplicate | Row removed and counted |
| Blank value, extreme value, funnel step larger than the one before | Row kept and counted |

A missing field makes its metrics unavailable. It is never replaced by an estimate. Brand lift needs survey counts from an exposed and a control group.

## Tables

| Table | Content |
|---|---|
| `business_profiles` | Profiles and metric definitions |
| `v2_campaigns` | Campaign, reference window, confirmed mapping |
| `perf_rows` | Daily rows with a unique key. Late data raises `revision` |
| `dsp_connections`, `sync_jobs` | Connection state, sync history |
| `optimization_rounds`, `incidents`, `facts` | Rounds and findings |
| `campaign_snapshots` | Compressed input of each analysis and evaluation, with version and SHA-256 |
| `strategies`, `approvals`, `execution_records` | Proposal, decision, execution with a unique idempotency key |
| `experiments`, `evaluation_results` | Frozen plan, every look at the data |
| `strategy_memory`, `policy_versions` | One row per finished test, belief history |
| `governance_configs`, `audit_log` | Limits by version, events |
| `benchmark_runs` | Executed and imported runs |

## Migration

Starting V2 on a V1 database creates the 19 new tables. V1 tables are not altered. Going back to V1 needs no change either: V1 ignores the new tables. Copy `backend/storage/` first if you want a backup. V1 datasets are not converted to V2 campaigns; import the original file under Business Setup.
