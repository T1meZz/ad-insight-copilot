"""Evaluate anomaly detection against injected ground truth.

The detection thresholds were chosen while looking at the default demo seed
(20260101), so that seed's score is optimistic. Seeds 1..N regenerate the same
scenario with different random noise and were NOT looked at while tuning; they are
the honest estimate.

Usage (from backend/):  python -m scripts.evaluate_detection [--seeds 20] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from dataclasses import asdict

from app.core import demo_data as dd
from app.core.anomaly import DetectionConfig, detect
from app.eval.anomaly_eval import evaluate


def run_seed(seed: int, cfg: DetectionConfig) -> dict:
    df, truth = dd.generate(seed)
    t0 = time.perf_counter()
    found = detect(df, cfg)
    ms = (time.perf_counter() - t0) * 1000
    r = evaluate(found, [asdict(t) for t in truth])
    r["seed"], r["detect_ms"] = seed, round(ms, 1)
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--json", type=str, default=None)
    args = ap.parse_args()
    cfg = DetectionConfig()

    tuning = run_seed(dd.SEED, cfg)
    held = [run_seed(s, cfg) for s in range(1, args.seeds + 1)]

    def summarize(rs: list[dict]) -> dict:
        tp = sum(r["true_positive_incidents"] for r in rs)
        inc = sum(r["incident_count"] for r in rs)
        det = sum(r["detected_truth"] for r in rs)
        tot = sum(r["truth_count"] for r in rs)
        per_id: dict[str, list[bool]] = {}
        rc_ok, rc_n, spurious, start_err = 0, 0, 0, []
        for r in rs:
            for p in r["per_truth"]:
                per_id.setdefault(p["id"], []).append(p["detected"])
                if p["root_cause"] is not None:
                    rc_n += 1
                    rc_ok += p["root_cause"]["correct"]
                spurious += bool(p["spurious_concentration"])
                if p["start_error_days"] is not None:
                    start_err.append(abs(p["start_error_days"]))
        return {
            "runs": len(rs),
            "recall": det / tot if tot else None,
            "detected": f"{det}/{tot}",
            "incident_precision": tp / inc if inc else None,
            "incidents": f"{tp} TP / {inc - tp} FP",
            "false_positive_incidents_per_run": statistics.mean(r["false_positive_incidents"] for r in rs),
            "recall_by_injected_anomaly": {k: f"{sum(v)}/{len(v)}" for k, v in per_id.items()},
            "root_cause_correct": f"{rc_ok}/{rc_n}",
            "spurious_concentration_flags": spurious,
            "start_error_days_median": statistics.median(start_err) if start_err else None,
            "start_error_days_max": max(start_err) if start_err else None,
            "detect_ms_median": statistics.median(r["detect_ms"] for r in rs),
        }

    clean = []
    for s in range(1, args.seeds + 1):
        df, _ = dd.generate(s, inject=False)
        found = detect(df, cfg)
        clean.append({"seed": s, "incidents": len({a.incident_key for a in found}),
                      "by_severity": {sev: len({a.incident_key for a in found if a.severity == sev and a.is_primary}) for sev in ("high", "medium", "low")}})

    out = {"config": asdict(cfg), "tuning_seed": {"seed": dd.SEED, **summarize([tuning])},
           "held_out_seeds": {"seeds": f"1..{args.seeds}", **summarize(held)},
           "no_injection_false_alarms": {
               "seeds": f"1..{args.seeds}",
               "incidents_total": sum(c["incidents"] for c in clean),
               "incidents_per_run": statistics.mean(c["incidents"] for c in clean),
               "runs_with_zero_alerts": sum(c["incidents"] == 0 for c in clean),
               "by_primary_severity": {sev: sum(c["by_severity"][sev] for c in clean) for sev in ("high", "medium", "low")},
           },
           "held_out_false_positive_keys": {r["seed"]: r["false_positive_incident_keys"] for r in held if r["false_positive_incident_keys"]},
           "held_out_misses": {r["seed"]: [p["id"] for p in r["per_truth"] if not p["detected"]] for r in held
                               if any(not p["detected"] for p in r["per_truth"])}}
    print(json.dumps(out, indent=2, default=str))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f, indent=2, default=str)


if __name__ == "__main__":
    main()
