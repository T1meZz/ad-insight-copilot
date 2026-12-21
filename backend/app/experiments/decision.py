"""Turns statistics into one of five outcomes. Rules are ordered; every reason is recorded."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

Outcome = Literal["VALIDATED_POSITIVE", "VALIDATED_NEGATIVE", "INCONCLUSIVE", "GUARDRAIL_VIOLATION", "OBSERVATIONAL_ONLY"]
MIN_MATURITY = 0.95


class DecisionInput(BaseModel):
    method: Literal["ab_test", "did", "observational"]
    lift: float | None = None
    p_value: float | None = None
    direction: Literal["higher", "lower"] = "higher"
    alpha: float = 0.05
    min_business_lift: float = 0.03
    planned_days: int = 0
    observed_days: int = 0
    maturity: float = 1.0
    srm_mismatch: bool = False
    pretrend_passed: bool = True
    permutation_p: float | None = None
    guardrails: list[dict[str, Any]] = []
    problem: str | None = None


def decide(x: DecisionInput) -> dict[str, Any]:
    gain = None if x.lift is None else (x.lift if x.direction == "higher" else -x.lift)
    info = {"favourable_change": gain, "business_significant": gain is not None and abs(gain) >= x.min_business_lift,
            "statistically_significant": bool(x.p_value is not None and x.p_value < x.alpha)}

    def out(o: Outcome, quality: str, *reasons: str) -> dict[str, Any]:
        return {"outcome": o, "evidence_quality": quality, "reasons": list(reasons), **info}

    if x.method == "observational":
        return out("OBSERVATIONAL_ONLY", "low", "No control group: the change cannot be separated from other causes.")
    invalid = []
    if x.problem or x.lift is None or x.p_value is None:
        invalid.append(x.problem or "The effect could not be estimated.")
    if x.srm_mismatch:
        invalid.append("Sample ratio mismatch: the split is not what was planned, so the comparison is not trustworthy.")
    if x.method == "did" and not x.pretrend_passed:
        invalid.append("Treated and control units were already diverging before the change, or this could not be checked.")
    if invalid:
        return out("INCONCLUSIVE", "low", *invalid)
    if x.maturity < MIN_MATURITY:
        return out("INCONCLUSIVE", "low", f"Only {x.maturity:.0%} of conversions are expected to have been reported; {MIN_MATURITY:.0%} is required.")
    # Harm to a guardrail may stop a test early; success may not be declared early.
    bad = [g["metric_name"] for g in x.guardrails if g.get("status") == "violated"]
    if bad:
        return out("GUARDRAIL_VIOLATION", "high", f"Guardrail violated: {', '.join(bad)}.")
    if x.observed_days < x.planned_days:
        return out("INCONCLUSIVE", "low", f"Interim look: {x.observed_days} of {x.planned_days} planned days. No conclusion before the planned end.")
    if not info["statistically_significant"]:
        return out("INCONCLUSIVE", "medium", "The confidence interval includes no effect.")
    if x.method == "did" and x.permutation_p is not None and x.permutation_p >= x.alpha:
        return out("INCONCLUSIVE", "medium", "The unit-level t-test and the permutation test disagree.")
    q = "high" if x.method == "ab_test" else "medium"
    risk = [g["metric_name"] for g in x.guardrails if g.get("status") in ("at_risk", "unknown")]
    notes = [f"Not enough data to rule out harm to {', '.join(risk)}."] if risk else []
    if not info["business_significant"]:
        notes.append(f"The effect is smaller than the {x.min_business_lift:.0%} business threshold.")
    if gain and gain > 0:
        return out("VALIDATED_POSITIVE", q, "Statistically clear improvement in the primary KPI.", *notes)
    return out("VALIDATED_NEGATIVE", q, "Statistically clear deterioration in the primary KPI.", *notes)
