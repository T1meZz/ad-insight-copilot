"""Evaluation runner: executes the real pipelines and scores them. Results are stored per run.

Suites
  numeric_accuracy      numbers in AI output that match computed facts (insights + report narrative)
  anomaly_detection     detection vs injected ground truth (synthetic data only), incl. held-out seeds
  factual_consistency   citation validity, grounding, direction contradictions
  recommendation_validity  rule checks, category match vs ground truth, human acceptance from reviews
  latency               LLM call and end-to-end latency
  retrieval             knowledge-base retrieval vs expected documents

Nothing here writes AI items: generation uses run_pipeline(), which persists only the llm_calls log.
"""
from __future__ import annotations

import time
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import rag
from app.ai.insights import run_pipeline
from app.ai.llm import LLMProvider, get_provider
from app.config import get_settings
from app.core import demo_data as dd
from app.core.anomaly import DetectionConfig, detect
from app.db.models import AIItem, Anomaly, Dataset, EvalCase, EvalResult, EvalRun, KBDocument, ReviewLog
from app.eval import metrics as em
from app.eval.anomaly_eval import evaluate as eval_detection
from app.eval.retrieval_cases import CATEGORY_TO_PLAYBOOK, QUESTIONS

SUITES = ["numeric_accuracy", "anomaly_detection", "factual_consistency", "recommendation_validity", "latency", "retrieval"]
CATEGORY = {"landing_page": "landing_page", "creative_refresh": "creative_refresh", "budget_pacing": "budget_pacing",
            "tracking": "tracking", "bidding": "bidding"}
HELD_OUT_SEEDS = [1, 2, 3, 4, 5]

MOCK_CAVEAT = ("Mock LLM: outputs are fixed templates that write only fact placeholders. These scores measure the "
               "pipeline, validators and templates — not a language model's ability.")


def _seed_cases(db: Session) -> dict[str, EvalCase]:
    """Ground-truth cases from the generator's injected anomalies (upserted once)."""
    existing = {c.name: c for c in db.scalars(select(EvalCase).where(EvalCase.source == "synthetic_injected")).all()}
    for t in dd.INJECTED:
        if t.id not in existing:
            c = EvalCase(suite="anomaly_detection", name=t.id, input={"campaign_id": t.campaign_id}, expected=asdict(t),
                         source="synthetic_injected")
            db.add(c)
            existing[t.id] = c
    db.flush()
    return existing


class Ctx:
    def __init__(self, db: Session, run: EvalRun, ds: Dataset, provider: LLMProvider):
        self.db, self.run, self.ds, self.provider = db, run, ds, provider
        self.pipelines: list[Any] = []   # run_pipeline results, shared across suites
        self.pipeline_ms: list[float] = []

    def result(self, suite: str, metric: str, score: float | None, passed: bool | None = None,
               details: dict | None = None, case: EvalCase | None = None, latency_ms: float | None = None) -> None:
        self.db.add(EvalResult(run_id=self.run.id, case_id=case.id if case else None, metric_name=f"{suite}.{metric}",
                               score=score, passed=passed, details=details or {}, latency_ms=latency_ms))


def _ensure_pipelines(c: Ctx) -> None:
    if c.pipelines:
        return
    prim = [a for a in c.db.scalars(select(Anomaly).where(Anomaly.dataset_id == c.ds.id)).all() if (a.details or {}).get("is_primary")]
    for a in sorted(prim, key=lambda x: x.id):
        t0 = time.perf_counter()
        pr = run_pipeline(c.db, a.id, c.provider)
        c.pipeline_ms.append((time.perf_counter() - t0) * 1000)
        c.pipelines.append(pr)


def suite_numeric_accuracy(c: Ctx) -> dict[str, Any]:
    _ensure_pipelines(c)
    tot = {"placeholders": 0, "bare_checked": 0, "bare_violations": 0, "total": 0}
    first_pass = final_pass = usable = 0
    for pr in c.pipelines:
        ok_first = bool(pr.attempts and pr.attempts[0].ok)
        first_pass += ok_first
        final_pass += bool(pr.report and pr.report.passed)
        if pr.out is None:
            c.result("numeric_accuracy", "incident", 0.0, False, {"campaign": pr.primary.scope_id, "error": pr.attempts[-1].error if pr.attempts else None})
            continue
        usable += 1
        n = em.numbers_in_output(pr.out, pr.pack)
        for k in tot:
            tot[k] += n[k]
        acc = em.rate(n["total"] - n["bare_violations"], n["total"])
        c.result("numeric_accuracy", "incident", acc, n["bare_violations"] == 0, {"campaign": pr.primary.scope_id, **n,
                 "first_attempt_passed": ok_first, "attempts": len(pr.attempts)})
    rep = _report_narrative_numbers(c)
    if rep:
        for k in ("placeholders", "bare_checked", "bare_violations", "total"):
            tot[k] += rep[k]
    n_inc = len(c.pipelines)
    return {"report_narrative": rep, "numeric_accuracy": em.rate(tot["total"] - tot["bare_violations"], tot["total"]), "numbers_total": tot["total"],
            "via_placeholders": tot["placeholders"], "typed_numbers_checked": tot["bare_checked"], "typed_number_violations": tot["bare_violations"],
            "first_attempt_validation_pass_rate": em.rate(first_pass, n_inc), "final_validation_pass_rate": em.rate(final_pass, n_inc),
            "usable_outputs": f"{usable}/{n_inc}", "n": n_inc}


def _report_narrative_numbers(c: Ctx) -> dict[str, Any] | None:
    """Dry-run the report narrative for all campaigns over the last 28 days (nothing is saved)."""
    from app.ai import report as rp
    from app.ai.facts import PLACEHOLDER
    from app.ai.validator import numeric_violations

    start, end = rp.default_period(c.ds)
    t0 = time.perf_counter()
    narrative, checks, pack, attempts = rp.dry_run_narrative(c.db, c.ds, start, end, c.provider)
    ms = (time.perf_counter() - t0) * 1000
    c.pipeline_ms_report = ms
    if narrative is None:
        c.result("numeric_accuracy", "report_narrative", 0.0, False, {"error": "unusable output", "attempts": attempts})
        return {"placeholders": 0, "bare_checked": 0, "bare_violations": 0, "total": 0, "usable": False}
    texts = [narrative.executive_summary] + [p.text for k in ("highlights", "issues", "next_steps") for p in getattr(narrative, k)]
    stats, bad, ph = {"checked": 0}, 0, 0
    for tx in texts:
        ph += len(PLACEHOLDER.findall(tx))
        bad += len(numeric_violations(tx, pack, stats))
    out = {"placeholders": ph, "bare_checked": stats["checked"], "bare_violations": bad, "total": ph + stats["checked"], "usable": True,
           "sections_passed": sum(v["passed"] for v in checks.values()), "sections": len(checks)}
    c.result("numeric_accuracy", "report_narrative", em.rate(out["total"] - bad, out["total"]), bad == 0, out, latency_ms=ms)
    return out


def suite_anomaly_detection(c: Ctx) -> dict[str, Any]:
    if not c.ds.is_synthetic:
        return {"skipped": "Ground truth exists only for the synthetic demo dataset."}
    cases = _seed_cases(c.db)
    views = [type("V", (), {"campaign_id": a.scope_id, "metric": a.metric, "window_start": a.window_start, "window_end": a.window_end,
                            "incident_key": (a.details or {}).get("incident_key", ""), "is_primary": bool((a.details or {}).get("is_primary")),
                            "contributions": (a.details or {}).get("contributions", {})})()
             for a in c.db.scalars(select(Anomaly).where(Anomaly.dataset_id == c.ds.id)).all()]
    truth = [asdict(t) for t in dd.INJECTED]
    r = eval_detection(views, truth)
    for p in r["per_truth"]:
        c.result("anomaly_detection", "truth_case", 1.0 if p["detected"] else 0.0, p["detected"], p, case=cases.get(p["id"]))
    held = []
    for seed in HELD_OUT_SEEDS:
        df, t = dd.generate(seed)
        held.append(eval_detection(detect(df, DetectionConfig()), [asdict(x) for x in t]))
    h_tp = sum(x["true_positive_incidents"] for x in held)
    h_inc = sum(x["incident_count"] for x in held)
    h_det = sum(x["detected_truth"] for x in held)
    h_tot = sum(x["truth_count"] for x in held)
    return {"recall": r["recall"], "precision": r["precision"], "f1": r["f1"], "incidents": r["incident_count"],
            "false_positive_incidents": r["false_positive_incidents"],
            "root_cause_correct": sum(1 for p in r["per_truth"] if (p["root_cause"] or {}).get("correct")),
            "held_out_seeds": HELD_OUT_SEEDS, "held_out_recall": em.rate(h_det, h_tot), "held_out_precision": em.rate(h_tp, h_inc),
            "note": "The demo seed was used to set thresholds (optimistic). Held-out seeds were not."}


def suite_factual_consistency(c: Ctx) -> dict[str, Any]:
    _ensure_pipelines(c)
    refs = valid = hyps = grounded = contra = sents = kb_refs = 0
    for pr in c.pipelines:
        if pr.out is None:
            continue
        s = em.citation_stats(pr.out, {f.id for f in pr.pack.facts}, {h["id"] for h in pr.kb_hits})
        k, n = em.contradiction_count(pr.out, pr.pack)
        refs, valid, hyps, grounded, kb_refs = refs + s["refs"], valid + s["valid_refs"], hyps + s["hypotheses"], grounded + s["grounded_hypotheses"], kb_refs + s["kb_refs"]
        contra, sents = contra + k, sents + n
        c.result("factual_consistency", "incident", em.rate(s["valid_refs"], s["refs"]), s["valid_refs"] == s["refs"] and k == 0,
                 {"campaign": pr.primary.scope_id, **s, "contradictions": k, "sentences": n})
    return {"citation_validity": em.rate(valid, refs), "grounded_hypotheses": em.rate(grounded, hyps),
            "contradiction_rate": em.rate(contra, sents), "contradictions": contra, "sentences_checked": sents,
            "kb_citations": kb_refs, "evidence_refs": refs,
            "llm_judge": "not implemented: claim-level faithfulness is checked by rules (citations, numbers, direction) only"}


def suite_recommendation_validity(c: Ctx) -> dict[str, Any]:
    _ensure_pipelines(c)
    truth = {t.campaign_id: t for t in dd.INJECTED} if c.ds.is_synthetic else {}
    rule_total = rule_pass = hit1 = hitk = scored = 0
    checks_agg: dict[str, int] = {}
    for pr in c.pipelines:
        if pr.out is None:
            continue
        for rec in pr.out.recommendations:
            ch = em.recommendation_rule_checks(rec)
            for k, v in ch.items():
                checks_agg[k] = checks_agg.get(k, 0) + v
            rule_total += 1
            rule_pass += all(ch.values())
        t = truth.get(pr.primary.scope_id)
        if t:
            expected = CATEGORY.get(t.expected_recommendation_category)
            by_priority = sorted(pr.out.recommendations, key=lambda r: -(r.confidence / max(r.effort, 1)))
            h1 = by_priority[0].category == expected
            hk = any(r.category == expected for r in pr.out.recommendations)
            scored += 1
            hit1, hitk = hit1 + h1, hitk + hk
            c.result("recommendation_validity", "category_match", 1.0 if hk else 0.0, hk,
                     {"campaign": pr.primary.scope_id, "expected": expected, "got": [r.category for r in pr.out.recommendations], "top1": h1})
    # Human decisions come from the review log (the last approve/reject per item), so they survive
    # regeneration: superseding an item does not undo the reviewer's judgment of it.
    rec_ids = [i.id for i in c.db.scalars(select(AIItem).where(AIItem.item_type == "recommendation")).all()
               if (i.content_json or {}).get("dataset_id") == c.ds.id]
    last: dict[int, str] = {}
    if rec_ids:
        for log in c.db.scalars(select(ReviewLog).where(ReviewLog.ai_item_id.in_(rec_ids), ReviewLog.action.in_(["approve", "reject", "reopen"]))
                                .order_by(ReviewLog.id)).all():
            if log.action == "reopen":
                last.pop(log.ai_item_id, None)
            else:
                last[log.ai_item_id] = log.action
    decided = list(last.values())
    approved = sum(a == "approve" for a in decided)
    return {"rule_pass_rate": em.rate(rule_pass, rule_total), "recommendations": rule_total,
            "rule_breakdown": {k: em.rate(v, rule_total) for k, v in checks_agg.items()},
            "category_hit_at_1": em.rate(hit1, scored), "category_hit_any": em.rate(hitk, scored), "category_cases": scored,
            "human_acceptance_rate": em.rate(approved, len(decided)), "human_decisions": len(decided),
            "note": "Human acceptance = share of recommendations whose latest review decision is approve (from the review log, including superseded items); null when nobody has reviewed yet."}


def suite_latency(c: Ctx) -> dict[str, Any]:
    _ensure_pipelines(c)
    calls = [a.latency_ms for pr in c.pipelines for a in pr.attempts]
    for pr, ms in zip(c.pipelines, c.pipeline_ms):
        c.result("latency", "pipeline", ms, None, {"campaign": pr.primary.scope_id, "attempts": len(pr.attempts)}, latency_ms=ms)
    return {"llm_call": em.latency_summary(calls), "end_to_end": em.latency_summary(c.pipeline_ms),
            "note": "End-to-end = facts + retrieval + LLM + validation for one incident."}


def suite_retrieval(c: Ctx) -> dict[str, Any]:
    try:
        file_of = {d.id: d.file_name for d in c.db.scalars(select(KBDocument)).all()}

        def rank(q: str, expected: str, types: list[str] | None = None) -> int | None:
            seen: list[str] = []
            for h in rag.search(q, k=40, doc_types=types):
                f = file_of.get(h.document_id)
                if f and f not in seen:
                    seen.append(f)
            return seen.index(expected) + 1 if expected in seen else None

        ranks = []
        for q, exp in QUESTIONS:
            r = rank(q, exp)
            ranks.append(r)
            c.result("retrieval", "question", 1.0 if r == 1 else 0.0, r == 1, {"query": q, "expected": exp, "rank": r})
        a_ranks = []
        if c.ds.is_synthetic:
            _ensure_pipelines(c)
            truth = {t.campaign_id: t for t in dd.INJECTED}
            for pr in c.pipelines:
                t = truth.get(pr.primary.scope_id)
                if t:
                    a_ranks.append(rank(pr.kb_query, CATEGORY_TO_PLAYBOOK[t.expected_recommendation_category], ["strategy"]))
    except rag.KBUnavailable as e:
        return {"skipped": f"Knowledge base unavailable: {e}"}
    n = len(ranks)
    return {"embedding_model": rag.get_embedder().name, "questions": n,
            "recall_at_1": em.rate(sum(r == 1 for r in ranks), n), "recall_at_3": em.rate(sum(r is not None and r <= 3 for r in ranks), n),
            "mrr": em.rate(sum(1 / r for r in ranks if r), n),
            "anomaly_playbook_recall_at_1": em.rate(sum(r == 1 for r in a_ranks), len(a_ranks)),
            "anomaly_playbook_recall_at_3": em.rate(sum(r is not None and r <= 3 for r in a_ranks), len(a_ranks)),
            "note": "Questions and documents were written by the same author; scores are optimistic."}


SUITE_FUNCS: dict[str, Callable[[Ctx], dict[str, Any]]] = {
    "numeric_accuracy": suite_numeric_accuracy, "anomaly_detection": suite_anomaly_detection,
    "factual_consistency": suite_factual_consistency, "recommendation_validity": suite_recommendation_validity,
    "latency": suite_latency, "retrieval": suite_retrieval,
}


def create_run(db: Session, dataset_id: int, suites: list[str] | None, name: str | None) -> EvalRun:
    s = get_settings()
    provider = get_provider()
    run = EvalRun(name=name or f"Evaluation {datetime.now(timezone.utc):%Y-%m-%d %H:%M}", provider=provider.name, model=provider.model,
                  prompt_versions={"insight": "anomaly_insight.v1", "report": "report_narrative.v1",
                                   "embedding": s.embedding_provider, "dataset_id": dataset_id, "suites": suites or SUITES},
                  status="running")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_run(db: Session, run_id: int, provider: LLMProvider | None = None) -> EvalRun:
    run = db.get(EvalRun, run_id)
    cfg = run.prompt_versions or {}
    ds = db.get(Dataset, cfg.get("dataset_id"))
    provider = provider or get_provider()
    summary: dict[str, Any] = {"is_mock": provider.name == "mock", "caveat": MOCK_CAVEAT if provider.name == "mock" else None,
                               "dataset": {"id": ds.id, "name": ds.name, "is_synthetic": ds.is_synthetic} if ds else None, "suites": {}}
    t0 = time.perf_counter()
    try:
        if not ds:
            raise ValueError("Dataset not found")
        c = Ctx(db, run, ds, provider)
        for name in cfg.get("suites") or SUITES:
            st = time.perf_counter()
            try:
                summary["suites"][name] = {**SUITE_FUNCS[name](c), "seconds": round(time.perf_counter() - st, 2)}
            except Exception as e:  # noqa: BLE001 - one failing suite must not hide the others
                db.rollback()
                summary["suites"][name] = {"error": f"{type(e).__name__}: {e}"}
        run.status = "done"
    except Exception as e:  # noqa: BLE001
        run.status = "failed"
        summary["error"] = f"{type(e).__name__}: {e}"
    summary["seconds"] = round(time.perf_counter() - t0, 2)
    run.summary = summary
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)
    return run
