"""Score anomaly detection against the generator's injected ground truth.

Matching rule (incident level):
  a truth anomaly is DETECTED if at least one detected anomaly has the same campaign,
  a metric listed in the truth's affected_metrics, and an overlapping date window.
  A detected incident is a TRUE POSITIVE if any of its anomalies matches a truth anomaly;
  otherwise it is a FALSE POSITIVE.
Anomaly-level counts are reported too, so nothing is hidden by the grouping.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Protocol


class _Det(Protocol):
    campaign_id: str
    metric: str
    window_start: date
    window_end: date
    incident_key: str
    is_primary: bool
    contributions: dict


def _d(x: Any) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def _matches(det: _Det, truth: dict) -> bool:
    affected = {m.lower() for m in truth["affected_metrics"]} | {truth["primary_metric"].lower()}
    overlap = _d(det.window_start) <= _d(truth["end_date"]) and _d(truth["start_date"]) <= _d(det.window_end)
    return det.campaign_id == truth["campaign_id"] and det.metric in affected and overlap


def evaluate(detected: list[_Det], truth: list[dict]) -> dict[str, Any]:
    per_truth = []
    for t in truth:
        hits = [a for a in detected if _matches(a, t)]
        rc = None
        if t.get("root_cause_dimension") and hits:
            dim, seg = next(iter(t["root_cause_dimension"].items()))
            attrs = [a.contributions[dim] for a in hits if a.contributions.get(dim)]
            tops = [x["top_segment"] for x in attrs]
            conc = [x["concentrated"] for x in attrs]
            rc = {"dimension": dim, "expected": seg, "top_segments": tops, "concentrated": conc,
                  "correct": bool(tops) and all(s == seg for s in tops) and any(conc)}
        per_truth.append({
            "id": t["id"], "campaign_id": t["campaign_id"], "type": t["anomaly_type"], "primary_metric": t["primary_metric"],
            "detected": bool(hits),
            "matched_metrics": sorted({a.metric for a in hits}),
            "start_error_days": min((_d(a.window_start) - _d(t["start_date"])).days for a in hits) if hits else None,
            "root_cause": rc,
            "spurious_concentration": [a.metric for a in hits if not t.get("root_cause_dimension")
                                       and any(v["concentrated"] for v in a.contributions.values())],
        })

    incidents: dict[str, list[_Det]] = {}
    for a in detected:
        incidents.setdefault(a.incident_key, []).append(a)
    tp_inc = [k for k, g in incidents.items() if any(_matches(a, t) for a in g for t in truth)]
    fp_inc = [k for k in incidents if k not in tp_inc]
    tp_anom = [a for a in detected if any(_matches(a, t) for t in truth)]

    n_truth = len(truth)
    recall = sum(p["detected"] for p in per_truth) / n_truth if n_truth else None
    precision = len(tp_inc) / len(incidents) if incidents else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else 0.0
    return {
        "truth_count": n_truth,
        "detected_truth": sum(p["detected"] for p in per_truth),
        "recall": recall,
        "incident_count": len(incidents),
        "true_positive_incidents": len(tp_inc),
        "false_positive_incidents": len(fp_inc),
        "precision": precision,
        "f1": f1,
        "anomaly_count": len(detected),
        "anomalies_matching_truth": len(tp_anom),
        "anomalies_unmatched": len(detected) - len(tp_anom),
        "false_positive_incident_keys": fp_inc,
        "per_truth": per_truth,
    }
