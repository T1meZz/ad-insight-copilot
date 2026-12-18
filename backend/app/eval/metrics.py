"""Pure scoring functions used by the evaluation runner (unit-tested directly)."""
from __future__ import annotations

import math
import re
from statistics import median
from typing import Any

from app.ai.facts import PLACEHOLDER, FactPack
from app.ai.validator import InsightOutput, direction_contradictions, numeric_violations

ACTION_VERBS = {
    "add", "adjust", "align", "allocate", "annotate", "audit", "broaden", "cap", "change", "check", "compare", "confirm",
    "correct", "create", "cut", "decrease", "diversify", "document", "exclude", "expand", "fix", "hold", "implement",
    "increase", "introduce", "investigate", "launch", "lower", "monitor", "move", "narrow", "pause", "prioritize", "raise",
    "rebalance", "reduce", "refresh", "relaunch", "remove", "replace", "report", "restore", "resume", "review", "roll",
    "rotate", "run", "schedule", "segment", "set", "shift", "simplify", "split", "stop", "switch", "temporarily", "test",
    "tighten", "track", "update", "verify",
}
VAGUE = re.compile(r"\b(optimi[sz]e (the )?(campaign|performance|results)|improve (the )?(performance|results)|monitor closely|keep an eye)\b", re.I)


def numbers_in_output(out: InsightOutput, pack: FactPack) -> dict[str, int]:
    """Counts every number the output conveys: placeholders (always exact by construction) and bare
    numbers typed as text (checked against the facts)."""
    texts = [out.summary] + [t for h in out.hypotheses for t in (h.title, h.explanation, *h.validation_steps)] \
        + [t for r in out.recommendations for t in (r.action, r.target, r.rationale, r.expected_effect)]
    placeholders, stats, bad = 0, {"checked": 0}, 0
    for t in texts:
        placeholders += len(PLACEHOLDER.findall(t))
        bad += len(numeric_violations(t, pack, stats))
    return {"placeholders": placeholders, "bare_checked": stats["checked"], "bare_violations": bad,
            "total": placeholders + stats["checked"]}


def citation_stats(out: InsightOutput, fact_ids: set[str], kb_ids: set[str]) -> dict[str, Any]:
    refs = [r for h in out.hypotheses for r in h.evidence] + [r for x in out.recommendations for r in x.evidence]
    valid = [r for r in refs if r in fact_ids or r in kb_ids]
    grounded = sum(any(r in fact_ids for r in h.evidence) for h in out.hypotheses)
    return {"refs": len(refs), "valid_refs": len(valid), "hypotheses": len(out.hypotheses), "grounded_hypotheses": grounded,
            "kb_refs": sum(r in kb_ids for r in refs)}


def contradiction_count(out: InsightOutput, pack: FactPack) -> tuple[int, int]:
    """(contradictions, sentences checked)."""
    texts = [out.summary] + [h.explanation for h in out.hypotheses] + [r.rationale for r in out.recommendations]
    sentences = sum(max(1, len(re.split(r"(?<=[.!?])\s+", t.strip()))) for t in texts)
    return sum(len(direction_contradictions(t, pack)) for t in texts), sentences


def recommendation_rule_checks(rec: Any) -> dict[str, bool]:
    first = re.sub(r"[^a-z]", "", rec.action.split()[0].lower()) if rec.action.split() else ""
    return {
        "starts_with_verb": first in ACTION_VERBS,
        "has_target": bool(rec.target.strip()),
        "cites_evidence": len(rec.evidence) > 0,
        "specific": len(rec.action.split()) >= 3 and not VAGUE.search(rec.action),
        "has_expected_effect": len(rec.expected_effect.split()) >= 3,
    }


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (k - lo)


def latency_summary(values: list[float]) -> dict[str, float | int | None]:
    return {"n": len(values), "p50_ms": round(median(values), 1) if values else None,
            "p95_ms": round(percentile(values, 0.95), 1) if values else None, "max_ms": round(max(values), 1) if values else None}


def rate(num: int | float, den: int | float) -> float | None:
    return None if not den else num / den
