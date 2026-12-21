"""Runs the full benchmark in parallel and writes docs/eval/benchmark_v2.json. Takes about a minute.

python scripts/run_benchmark.py [--workers 4]
"""
import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.benchmark import suite  # noqa: E402

BT = ["ecommerce", "app_acquisition", "lead_generation", "brand_awareness"]


def job(j):
    kind, args = j
    if kind == "diag":
        c, name = args
        return kind, name, suite.score(c, (suite.adinsight_answer if name == "C" else suite.naive_answer)(c))
    if kind == "engine":
        return kind, None, suite.engine_case(*args)
    return kind, None, suite.multi_round_case(*args)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--per-kind", type=int, default=20)
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--seed", type=int, default=5000, help="diagnosis suite seed; 100 is the development suite")
    a = ap.parse_args()
    t0 = time.time()
    cs = suite.cases(a.per_kind, a.seed)
    jobs = [("diag", (c, n)) for c in cs for n in ("C", "naive")]
    jobs += [("engine", (s, BT[s % 4], act, False)) for s in range(1500, 1540) for act in suite.ENGINE_ACTIONS]
    jobs += [("engine", (s, BT[s % 4], act, True)) for act in suite.NULL_ACTIONS for s in range(1700, 1860)]
    jobs += [("multi", (pol, s, bt, sc)) for sc in suite.SCENARIOS for pol in suite.MULTI for s in range(1900, 1900 + a.seeds) for bt in BT]
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(job, jobs, chunksize=4))
    pick = lambda k, n=None: [r for kk, nn, r in res if kk == k and nn == n]  # noqa: E731
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "suite": suite.SUITE, "seconds": round(time.time() - t0, 1), "data": "synthetic (Mock DSP)", "llm": "mock-template-v1 (no language model)",
           "diagnosis": {"config": {"per_kind": a.per_kind, "seed": a.seed}, "A": "Not Evaluated", "B": "Not Evaluated", "C": suite.summarize(pick("diag", "C")), "naive_rule_reference": suite.summarize(pick("diag", "naive")),
                         "C_misses": [r for r in pick("diag", "C") if not r["root_cause"]]},
           "evaluation_engine": suite.summarize_engine(pick("engine")), "multi_round": {"config": {"rounds": 5, "seeds": a.seeds, "business_types": BT}, "scenarios": {k: {"label": v, **suite.summarize_multi([r for r in pick("multi") if r["scenario"] == k])} for k, v in suite.SCENARIOS.items()}}}
    p = Path(__file__).resolve().parents[2] / "docs" / "eval" / "benchmark_v2.json"
    p.write_text(json.dumps(out, indent=2))
    d = out["diagnosis"]
    for k in ("C", "naive_rule_reference"):
        print(k, {m: f"{v['correct']}/{v['n']}" for m, v in d[k]["metrics"].items()}, {m: f"{v['correct']}/{v['n']}" for m, v in d[k]["by_kind"].items()})
    print("misses", [(r["kind"], r["expected"], r["given"]) for r in d["C_misses"]])
    print(json.dumps(out["evaluation_engine"]))
    for k, v in out["multi_round"]["scenarios"].items():
        print(k, v["memory_vs_no_memory"], *[(p, {x: round(y, 3) if isinstance(y, float) else y for x, y in q.items() if x != "label"}) for p, q in v["policies"].items()], sep="\n  ")
    print("seconds", out["seconds"])


if __name__ == "__main__":
    main()
