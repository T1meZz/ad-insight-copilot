# DSP connector guide

**Status:** the Mock DSP is implemented. Real platforms are planned and need an account, API access and written authorization from the account owner.

## Interface

Implement `Connector` in `app/dsp/connectors.py`.

| Method | Notes |
|---|---|
| `authenticate` | Use the platform's OAuth flow. Never store a password |
| `get_capabilities` | Declare supported actions, rollback and test designs. Undeclared means unsupported |
| `get_campaigns`, `get_campaign_details`, `get_ad_groups`, `get_budget`, `get_bid_settings`, `get_creative_performance` | Read only |
| `get_performance_metrics` | One row per day and segment, with the field names of the business profile |
| `validate_action` | Return problems, do not raise |
| `execute_action` | Must respect `idempotency_key` |
| `get_execution_status` | Look up by the same key. Used after timeouts and restarts |
| `rollback_action` | Restore the previous settings |

Raise `RateLimited`, `ApiTimeout` or `ApiUnavailable` for errors worth retrying, and `ConnectorError` for the rest. A timeout means that the outcome is unknown: the service asks `get_execution_status` before it tries again.

## Sync

- Incremental sync re-reads the last five days, because conversions arrive late. Match this to the platform's attribution window.
- Rows are matched by date and segment. Changed rows get a new revision. The same data twice changes nothing.
- Backfill reads everything. Reconcile compares totals and reports differences without changing data.
- Retries wait 0.2, 0.4 and 0.8 seconds, set by `CONNECTOR_BACKOFF_S`. Use longer waits for real platforms.
- Scheduled sync is read only and off by default (`SYNC_SCHEDULER_ENABLED`). Execution never runs on a schedule.

## Order of work for a real platform

1. Read-only connector with recorded responses as test data. Map every field to the profile and check click type, attribution window, currency and time zone.
2. Reconcile against the platform's own interface for two weeks.
3. Check how the platform splits users or regions. Without a true split, results are observational only.
4. Test writes in the platform's sandbox, including timeouts and rollback.
5. Only then allow writes for one campaign with low limits. This needs a deliberate change to the write-permission rule in `app/governance/policy.py`.

TikTok and Meta ad managers are not demand-side platforms, but the same interface fits. Check each platform's current documentation: this guide makes no claims about their APIs.
