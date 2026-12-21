"""Validation of AI output against the fact pack.

1. Schema       — pydantic models mirror the prompt's JSON schema.
2. References   — every cited F#/K# and every {{F#}} placeholder must exist in the input.
3. Numeric guard — any number written as text (not via a placeholder) must equal a fact
                   value within display rounding; otherwise it is a violation.
4. Direction    — "<metric> rose/fell" must agree with the sign of that metric's change fact.

The same numeric and direction checks run on human edits, so a reviewer cannot
accidentally approve a wrong number either.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.ai.facts import PLACEHOLDER, FactPack

# ---------------------------------------------------------------- schema
class Hypothesis(BaseModel):
    title: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    evidence: list[str]
    confidence: Literal["high", "medium", "low"]
    validation_steps: list[str] = []


class Recommendation(BaseModel):
    action: str = Field(min_length=1)
    target: str
    rationale: str
    evidence: list[str]
    category: Literal["creative_refresh", "landing_page", "tracking", "budget_pacing", "bidding", "targeting", "reporting", "other"]
    confidence: int = Field(ge=1, le=3)
    effort: int = Field(ge=1, le=3)
    expected_effect: str


class InsightOutput(BaseModel):
    summary: str = Field(min_length=1)
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=3)
    recommendations: list[Recommendation] = Field(min_length=1, max_length=4)


# ---------------------------------------------------------------- numeric guard
_NUM = re.compile(r"(?<![\w.])(?P<cur>[$€£])?\s?(?P<num>[+-−]?\d[\d,]*(?:\.\d+)?)\s?(?P<suf>%|x\b|×|pp\b|k\b|K\b|m\b|M\b)?")
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_STRIP = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),                       # ISO dates
    re.compile(rf"\b{_MONTH}\s+\d{{1,2}}(?:\s*[–-]\s*(?:{_MONTH}\s+)?\d{{1,2}})?(?:,\s*\d{{4}})?"),  # Mar 14, Mar 14–31, 2026
    re.compile(r"\b[A-Z]{1,4}-?\d+\b"),                           # IDs such as C03, F-A-0005, K2, F12
    re.compile(r"\b(?:19|20)\d{2}\b"),                             # years
    re.compile(r"\bp\s*[<=]\s*[\d.e-]+"),                          # p-values rendered from facts
]
SMALL_INT_EXEMPT = 31   # bare integers up to this, with no unit, are treated as counts/durations


@dataclass
class NumberIssue:
    number: str
    context: str


def _candidates(pack: FactPack) -> list[tuple[float, str]]:
    """(value, unit tag) pairs a number in text may legitimately refer to. Tags: % x $ #"""
    out: list[tuple[float, str]] = []
    for f in pack.facts:
        v = f.value
        if v is None or f.unit == "p_value":
            continue
        if f.unit in ("ratio", "pct_change", "share"):
            out.append((abs(v) * 100, "%"))
        elif f.unit == "multiple":
            out.append((v, "x"))
        elif f.unit == "currency":
            out.append((abs(v), "$"))
        else:
            out.append((abs(v), "#"))
    return out


# which fact unit tags a number written with a given unit may match
_COMPATIBLE = {"%": {"%"}, "x": {"x"}, "$": {"$"}, "": {"%", "x", "$", "#"}}


def _matches(num: float, tol_abs: float, unit: str, cands: list[tuple[float, str]]) -> bool:
    ok_tags = _COMPATIBLE[unit]
    return any(tag in ok_tags and abs(num - c) <= max(tol_abs, abs(c) * 0.005) for c, tag in cands)


def numeric_violations(text: str, pack: FactPack, stats: dict[str, int] | None = None) -> list[NumberIssue]:
    """Bare numbers in `text` (placeholders already removed or rendered) that match no fact.

    A number must match a fact of a compatible unit ($ -> currency, % -> percentages,
    x -> multiples) within half of its last displayed digit (or 0.5% relative)."""
    scrubbed = PLACEHOLDER.sub(" ", text)
    for rx in _STRIP:
        scrubbed = rx.sub(" ", scrubbed)
    cands = _candidates(pack)
    issues: list[NumberIssue] = []
    for m in _NUM.finditer(scrubbed):
        cleaned = m.group("num").replace("−", "-").replace(",", "").lstrip("+-")
        try:
            num = float(cleaned)
        except ValueError:
            continue
        suffix = (m.group("suf") or "").lower()
        decimals = len(cleaned.split(".")[1]) if "." in cleaned else 0
        scale = 1e3 if suffix == "k" else 1e6 if suffix == "m" else 1.0
        num *= scale
        tol_abs = 0.5 * 10 ** (-decimals) * scale
        unit = "%" if suffix == "%" else "x" if suffix in ("x", "×") else "$" if m.group("cur") else ""
        if suffix == "pp":
            unit = "%"
        if not m.group("cur") and not suffix and decimals == 0 and num <= SMALL_INT_EXEMPT:
            continue
        if stats is not None:
            stats["checked"] = stats.get("checked", 0) + 1
        if _matches(num, tol_abs, unit, cands):
            continue
        s, e = max(0, m.start() - 30), min(len(scrubbed), m.end() + 30)
        issues.append(NumberIssue(number=m.group(0).strip(), context=" ".join(scrubbed[s:e].split())))
    return issues


# ---------------------------------------------------------------- direction consistency
_UP = r"(?:rose|risen|increas\w*|up|grew|jump\w*|spik\w*|climb\w*|higher|went up)"
_DOWN = r"(?:fell|fall\w*|decreas\w*|down|dropp\w*|declin\w*|lower|shrank|went down)"
_METRIC_NAMES = {"cpm": "CPM", "ctr": "CTR", "cvr": r"(?:CVR|conversion rate)", "cpc": "CPC", "cpa": "CPA", "roas": "ROAS"}


_CLAUSE = re.compile(r"[.;,:()]|\b(?:and|while|but|whereas|although|so|because)\b", re.I)
_METRIC_RX = re.compile(r"\b(" + "|".join(f"(?P<{k}>{v})" for k, v in _METRIC_NAMES.items()) + r")\b", re.I)
_VERB_RX = re.compile(rf"\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b", re.I)


def metric_regex(names: dict[str, str]) -> re.Pattern[str]:
    """names: metric id -> regex for how it is written in text."""
    return re.compile(r"\b(" + "|".join(f"(?P<{k}>{v})" for k, v in names.items()) + r")\b", re.I)


def direction_contradictions(text: str, pack: FactPack, metric_rx: re.Pattern[str] = _METRIC_RX) -> list[str]:
    """Within each clause, a direction verb belongs to the nearest metric named before it."""
    out = []
    for clause in _CLAUSE.split(PLACEHOLDER.sub(" ", text)):
        metrics = [(m.start(), next(k for k, v in m.groupdict().items() if v)) for m in metric_rx.finditer(clause)]
        if not metrics:
            continue
        for v in _VERB_RX.finditer(clause):
            before = [km for pos, km in metrics if pos < v.start()]
            if not before:
                continue
            key = before[-1]
            f = pack.by_key.get(f"{key}.change")
            if not f or f.value is None or abs(f.value) < 0.05:
                continue  # small or unknown change: no directional claim to check
            said_up = v.group("up") is not None
            if said_up != (f.value > 0):
                out.append(f"Text says '{clause.strip()[:60]}' but {f.label} is {f.display}.")
    return out


# ---------------------------------------------------------------- reference checks
_REF = re.compile(r"^[FK]\d+$")


@dataclass
class ValidationReport:
    schema_ok: bool
    schema_errors: list[str] = field(default_factory=list)
    unknown_references: list[str] = field(default_factory=list)
    uncited_items: list[str] = field(default_factory=list)
    numeric_violations: list[dict[str, str]] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    placeholders_used: int = 0
    evidence_refs: int = 0

    @property
    def passed(self) -> bool:
        return self.schema_ok and not (self.unknown_references or self.uncited_items or self.numeric_violations or self.contradictions)

    def as_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        d["passed"] = self.passed
        return d

    def feedback(self) -> str:
        """Short error list sent back to the model on retry."""
        parts = self.schema_errors[:3]
        if self.unknown_references:
            parts.append(f"Unknown IDs cited: {', '.join(sorted(set(self.unknown_references)))}")
        if self.uncited_items:
            parts.append(f"Items without evidence: {', '.join(self.uncited_items)}")
        for n in self.numeric_violations[:5]:
            parts.append(f"Number '{n['number']}' is not a provided fact; use a {{{{F#}}}} placeholder")
        parts += self.contradictions[:3]
        return "; ".join(parts)


def _texts(o: InsightOutput) -> list[tuple[str, str]]:
    items = [("summary", o.summary)]
    for i, h in enumerate(o.hypotheses, 1):
        items += [(f"hypothesis {i}", h.title), (f"hypothesis {i}", h.explanation)] + [(f"hypothesis {i}", s) for s in h.validation_steps]
    for i, r in enumerate(o.recommendations, 1):
        items += [(f"recommendation {i}", t) for t in (r.action, r.target, r.rationale, r.expected_effect)]
    return items


def validate_output(data: dict[str, Any] | None, pack: FactPack, kb_ids: set[str]) -> tuple[InsightOutput | None, ValidationReport]:
    try:
        out = InsightOutput.model_validate(data or {})
    except ValidationError as e:
        return None, ValidationReport(schema_ok=False, schema_errors=[f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()][:10])
    rep = ValidationReport(schema_ok=True)
    fact_ids = {f.id for f in pack.facts}
    for where, t in _texts(out):
        for fid, _mod in PLACEHOLDER.findall(t):
            rep.placeholders_used += 1
            if fid not in fact_ids:
                rep.unknown_references.append(fid)
        for issue in numeric_violations(t, pack):
            rep.numeric_violations.append({"where": where, "number": issue.number, "context": issue.context})
        rep.contradictions += [f"{where}: {c}" for c in direction_contradictions(t, pack)]
    for kind, items in (("hypothesis", out.hypotheses), ("recommendation", out.recommendations)):
        for i, it in enumerate(items, 1):
            refs = [r.strip() for r in it.evidence]
            rep.evidence_refs += len(refs)
            valid = [r for r in refs if _REF.match(r) and (r in fact_ids or r in kb_ids)]
            rep.unknown_references += [r for r in refs if r not in valid]
            if kind == "hypothesis" and not any(r in fact_ids for r in valid):
                rep.uncited_items.append(f"{kind} {i} (needs at least one fact)")
            elif not valid:
                rep.uncited_items.append(f"{kind} {i}")
    return out, rep


def validate_text(text: str, pack: FactPack) -> dict[str, Any]:
    """For human edits: numbers and directions only (edits contain rendered values, not placeholders)."""
    nums = [{"where": "edit", "number": n.number, "context": n.context} for n in numeric_violations(text, pack)]
    contra = direction_contradictions(text, pack)
    return {"schema_ok": True, "numeric_violations": nums, "contradictions": contra, "unknown_references": [],
            "uncited_items": [], "passed": not nums and not contra, "checked": "human_edit"}
