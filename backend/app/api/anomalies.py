from dataclasses import dataclass
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.datasets import get_dataset_or_404
from app.core import demo_data
from app.core.anomaly_service import latest_run, run_detection
from app.db.models import Anomaly
from app.db.session import get_db
from app.eval.anomaly_eval import evaluate
from app.schemas.anomalies import AnomalyListOut, AnomalyOut, DetectionRunOut

router = APIRouter(prefix="/anomalies", tags=["anomalies"])
SEV = {"high": 0, "medium": 1, "low": 2}


def to_out(a: Anomaly, related: list[int] | None = None) -> AnomalyOut:
    d = a.details or {}
    return AnomalyOut(
        id=a.id, dataset_id=a.dataset_id, fact_id=a.fact_id, campaign_id=a.scope_id,
        campaign_name=d.get("campaign_name", a.scope_id), metric=a.metric, metric_label=d.get("metric_label", a.metric),
        direction=a.direction, anomaly_type=a.anomaly_type, severity=a.severity,
        window_start=a.window_start, window_end=a.window_end,
        baseline_start=date.fromisoformat(d["baseline_start"]), baseline_end=date.fromisoformat(d["baseline_end"]),
        days=d.get("days", (a.window_end - a.window_start).days + 1),
        baseline_value=a.baseline_value, current_value=a.current_value, change_pct=a.change_pct,
        robust_z=a.robust_z, p_value=a.p_value, est_impact=a.est_impact or {}, method=d.get("method", ""),
        incident_key=d.get("incident_key", ""), is_primary=bool(d.get("is_primary")),
        related_ids=related or [], contributions=d.get("contributions", {}),
    )


def _all(db: Session, dataset_id: int) -> list[Anomaly]:
    return list(db.scalars(select(Anomaly).where(Anomaly.dataset_id == dataset_id)).all())


@router.post("/detect", response_model=DetectionRunOut)
def detect_anomalies(dataset_id: int, db: Session = Depends(get_db)):
    get_dataset_or_404(db, dataset_id)
    return run_detection(db, dataset_id)


@router.get("", response_model=AnomalyListOut)
def list_anomalies(
    dataset_id: int,
    start: date | None = None,
    end: date | None = None,
    severity: list[str] = Query(default=[]),
    campaign_id: list[str] = Query(default=[]),
    primary_only: bool = False,
    db: Session = Depends(get_db),
):
    get_dataset_or_404(db, dataset_id)
    run = latest_run(db, dataset_id) or run_detection(db, dataset_id)  # lazily run once for older datasets
    items = _all(db, dataset_id)
    by_incident: dict[str, list[int]] = {}
    for a in items:
        by_incident.setdefault((a.details or {}).get("incident_key", str(a.id)), []).append(a.id)
    out = []
    for a in items:
        if start and a.window_end < start:
            continue
        if end and a.window_start > end:
            continue
        if severity and a.severity not in severity:
            continue
        if campaign_id and a.scope_id not in campaign_id:
            continue
        if primary_only and not (a.details or {}).get("is_primary"):
            continue
        related = [i for i in by_incident[(a.details or {}).get("incident_key", str(a.id))] if i != a.id]
        out.append(to_out(a, related))
    out.sort(key=lambda x: (SEV.get(x.severity, 9), not x.is_primary, -(x.est_impact.get("excess_spend") or 0), x.campaign_id))
    return {"run": run, "anomalies": out}


@dataclass
class _EvalView:
    campaign_id: str
    metric: str
    window_start: date
    window_end: date
    incident_key: str
    is_primary: bool
    contributions: dict


@router.get("/evaluation")
def evaluate_against_truth(dataset_id: int, db: Session = Depends(get_db)):
    """Only meaningful for the synthetic demo dataset, whose injected anomalies are known."""
    ds = get_dataset_or_404(db, dataset_id)
    if not ds.is_synthetic:
        raise HTTPException(400, detail="Ground truth exists only for the synthetic demo dataset.")
    run = latest_run(db, dataset_id) or run_detection(db, dataset_id)
    views = [_EvalView(a.scope_id, a.metric, a.window_start, a.window_end, (a.details or {}).get("incident_key", ""),
                       bool((a.details or {}).get("is_primary")), (a.details or {}).get("contributions", {}))
             for a in _all(db, dataset_id)]
    truth = demo_data.load_truth()
    result = evaluate(views, truth["anomalies"])
    result["run_id"] = run.run_id
    result["note"] = ("Thresholds were tuned on this seed, so this score is optimistic. "
                      "See scripts/evaluate_detection.py for held-out seeds.")
    return result


@router.get("/{anomaly_id}", response_model=AnomalyOut)
def get_anomaly(anomaly_id: int, db: Session = Depends(get_db)):
    a = db.get(Anomaly, anomaly_id)
    if not a:
        raise HTTPException(404, detail="Anomaly not found")
    key = (a.details or {}).get("incident_key")
    related = [x.id for x in _all(db, a.dataset_id) if x.id != a.id and (x.details or {}).get("incident_key") == key]
    return to_out(a, related)


