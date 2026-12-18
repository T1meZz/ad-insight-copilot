"""Measure knowledge-base retrieval quality.

Two query sets:
  A. Anomaly queries: built by build_anomaly_query() from the primary anomalies detected on
     the synthetic demo data. Expected playbook = the generator's expected_recommendation_category.
  B. Natural-language questions written by hand.
Caveat: the same author wrote the KB documents and both query sets, so these scores are
optimistic. They show the pipeline works; they don't predict performance on real users' wording.

Usage (from backend/):  python -m scripts.evaluate_retrieval [--embedding local|hash] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time

from app.eval.retrieval_cases import CATEGORY_TO_CASE, CATEGORY_TO_PLAYBOOK, QUESTIONS  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedding", choices=["local", "hash"], default="local")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="adinsight-rag-eval-")
    os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/eval.db", "CHROMA_DIR": f"{tmp}/chroma", "EMBEDDING_PROVIDER": args.embedding})
    sys.path.insert(0, ".")
    from dataclasses import asdict

    from app.ai import rag
    from app.core import demo_data as dd
    from app.core.anomaly import detect
    from app.db.models import KBDocument
    from app.db.session import SessionLocal, init_db

    init_db()
    with SessionLocal() as db:
        t0 = time.perf_counter()
        stats = rag.sync_builtin(db)
        index_s = time.perf_counter() - t0
        file_of = {d.id: d.file_name for d in db.query(KBDocument).all()}

    def ranked_docs(query: str, doc_types=None) -> list[str]:
        seen: list[str] = []
        for h in rag.search(query, k=40, doc_types=doc_types):
            f = file_of[h.document_id]
            if f not in seen:
                seen.append(f)
        return seen

    def rank_of(query: str, expected: str, doc_types=None) -> int | None:
        seen = ranked_docs(query, doc_types)
        return seen.index(expected) + 1 if expected in seen else None

    def summarize(ranks: list[int | None]) -> dict:
        n = len(ranks)
        return {"n": n, "recall@1": sum(r == 1 for r in ranks) / n, "recall@3": sum(r is not None and r <= 3 for r in ranks) / n,
                "mrr": sum(1 / r for r in ranks if r) / n}

    # A. anomaly queries
    df, truth = dd.generate()
    found = detect(df)
    by_campaign = {t.campaign_id: t for t in truth}
    a_rows, a_play, a_case, a_quota = [], [], [], []
    for a in [x for x in found if x.is_primary]:
        t = by_campaign.get(a.campaign_id)
        if not t:
            continue
        rel = [asdict(x) for x in found if x.incident_key == a.incident_key and not x.is_primary]
        q = rag.build_anomaly_query(asdict(a), rel)
        play = CATEGORY_TO_PLAYBOOK[t.expected_recommendation_category]
        case = CATEGORY_TO_CASE[t.expected_recommendation_category]
        rp, rc = rank_of(q, play, ["strategy"]), rank_of(q, case, ["case_study"])
        quota = [file_of[h.document_id] for h in rag.retrieve_with_quota(q, k=5)]
        a_play.append(rp)
        a_case.append(rc)
        a_quota.append(play in quota)
        a_rows.append({"campaign": a.campaign_id, "query": q, "expected_playbook": play, "playbook_rank": rp,
                       "expected_case": case, "case_rank": rc, "quota_top5": quota})

    # B. natural-language questions
    b_rows, b_ranks, lat = [], [], []
    for q, exp in QUESTIONS:
        t0 = time.perf_counter()
        r = rank_of(q, exp)
        lat.append((time.perf_counter() - t0) * 1000)
        b_ranks.append(r)
        top = ranked_docs(q)[:3]
        b_rows.append({"query": q, "expected": exp, "rank": r, "top3": top})

    out = {
        "embedding": args.embedding, "index": {**stats, "seconds": round(index_s, 2)},
        "anomaly_queries": {"playbook_among_strategy_docs": summarize(a_play), "case_among_case_studies": summarize(a_case),
                            "playbook_in_quota_top5": f"{sum(a_quota)}/{len(a_quota)}", "rows": a_rows},
        "natural_language_questions": {**summarize(b_ranks),
                                       "misses_where_rank1_was_a_case_study": sum(1 for x in b_rows if x["rank"] != 1 and x["top3"][0].startswith("case_")),
                                       "rows": b_rows},
        "search_latency_ms_median": round(statistics.median(lat), 1),
        "caveat": "KB documents and both query sets were written by the same author; scores are optimistic.",
    }
    print(json.dumps(out, indent=2))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
