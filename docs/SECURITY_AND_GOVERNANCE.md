# Security and governance

## Autonomy

| Level | Meaning | Where |
|---|---|---|
| L0 | Read only | All campaigns |
| L1 | Recommend only | Default for uploaded data |
| L2 | Execute after human approval | **Default for simulated campaigns** |
| L3 | The policy engine approves low-risk changes that pass every rule | Simulation only, enforced by the server |

At L1, uploaded campaigns can still record a change that a person made outside the app. Nothing is sent anywhere.

## Path of an action

Schema → policy → human approval → policy again → execution → verification → audit. The second policy check catches limits that changed after approval. One failed rule blocks the action before it reaches the connector.

| Rule | Demo limit |
|---|---|
| Emergency stop, write permission, autonomy level, rollback available | On or off |
| Daily budget | $20,000 |
| Change per action, total budget change in 60 days | 30%, 50% |
| Audience expansion, bid multiplier | 50%, 0.5 to 2.0 |
| Days observed, days between changes, actions per day | 7, 3, 1 |
| Circuit breaker | 2 harmful results or failed executions in a row |
| Running test, duplicate action, repeat of a failed strategy | Not allowed |

**These limits are a demo configuration, not industry standards.** Every change creates a version and an audit entry.

If the circuit breaker opens, raise its limit on the DSP Integration page after reviewing the failures. It has no automatic reset.

## Real platforms

There is no code that can write to a real platform. The policy engine also refuses any environment other than the simulation, so a new connector cannot write until that rule is changed on purpose.

## Language model

- Receives computed facts and visible settings. No simulator truth, API keys or personal data.
- Its output is data: actions come from a fixed catalogue and are validated.
- Segment names from uploads and campaign names are untrusted text. They can reach the prompt or report, so output is validated and reports escape HTML.

## Data and secrets

- Keys live in `.env`, which git ignores. They are not stored in the database, logged or returned by the API.
- Formulas are parsed with a whitelist and never executed.
- Uploads are limited to 20 MB, 100,000 rows and 200 columns, and lower in the public demo.

## Public demo

`PUBLIC_DEMO=true` is the only mode meant for the internet. It isolates visitors, limits uploads and does not start with a model or key configured. See [PUBLIC_DEMO.md](PUBLIC_DEMO.md).

## Known gaps

- **No authentication or roles.** Reviewer names are free text. Do not expose the app to a network.
- Workspaces separate data by a request header that anyone can set.
- The audit log is an ordinary table. Someone with access to the database can change it.
- No encryption at rest.
