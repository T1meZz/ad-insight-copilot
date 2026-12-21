"""Evidence-gated Beta-Bernoulli beliefs. This updates counts, not a language model."""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from scipy import stats

SUCCESS, FAILURE = {"VALIDATED_POSITIVE"}, {"VALIDATED_NEGATIVE", "GUARDRAIL_VIOLATION"}
PRIOR = (1.0, 1.0)


def counted(outcome: str) -> bool:
    """INCONCLUSIVE and OBSERVATIONAL_ONLY say nothing about success, so they never move a belief."""
    return outcome in SUCCESS | FAILURE


def param_bucket(action_type: str, params: Mapping[str, Any]) -> str:
    p = params.get("pct")
    if p is None:
        return "default"
    size = "small" if abs(p) <= 0.10 else "medium" if abs(p) <= 0.25 else "large"
    return size if action_type in ("budget_reallocate", "audience_expand") else f"{'up' if p > 0 else 'down'}_{size}"


def key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return row["business_type"], row["action_type"], row.get("trigger_metric") or "none", row["param_bucket"]


def posterior(successes: int, failures: int) -> dict[str, float]:
    a, b = PRIOR[0] + successes, PRIOR[1] + failures
    lo, hi = stats.beta.ppf([0.05, 0.95], a, b)
    return {"alpha": a, "beta": b, "mean": a / (a + b), "ci_low": float(lo), "ci_high": float(hi)}


def build(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Recomputed from the evidence each time: one evaluation can only count once."""
    seen: set[Any] = set()
    acc: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        if r["evaluation_id"] in seen:
            continue
        seen.add(r["evaluation_id"])
        c = acc.setdefault(key(r), {"successes": 0, "failures": 0, "not_counted": 0, "evaluation_ids": []})
        c["successes" if r["outcome"] in SUCCESS else "failures" if r["outcome"] in FAILURE else "not_counted"] += 1
        c["evaluation_ids"].append(r["evaluation_id"])
    return [{"business_type": k[0], "action_type": k[1], "trigger_metric": k[2], "param_bucket": k[3], **c, **posterior(c["successes"], c["failures"])}
            for k, c in sorted(acc.items())]


def lookup(beliefs: list[dict[str, Any]], k: tuple[str, str, str, str]) -> dict[str, Any]:
    for b in beliefs:
        if (b["business_type"], b["action_type"], b["trigger_metric"], b["param_bucket"]) == k:
            return b
    return {"successes": 0, "failures": 0, "not_counted": 0, "evaluation_ids": [], **posterior(0, 0)}
