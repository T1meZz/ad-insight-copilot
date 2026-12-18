"""Run detection for a stored dataset and persist results."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.anomaly import DetectionConfig, detect, metric_label
from app.core.metrics import load_frame
from app.db.models import Anomaly, DetectionRun


def run_detection(db: Session, dataset_id: int, cfg: DetectionConfig | None = None) -> DetectionRun:
    cfg = cfg or DetectionConfig()
    t0 = time.perf_counter()
    df = load_frame(db, dataset_id)
    found = detect(df, cfg)
    ms = (time.perf_counter() - t0) * 1000
    run_id = uuid.uuid4().hex

    from app.ai.insights import supersede_for_anomalies  # local import: avoid cycle

    old_ids = list(db.scalars(select(Anomaly.id).where(Anomaly.dataset_id == dataset_id)).all())
    supersede_for_anomalies(db, old_ids, "detection re-run")
    db.execute(delete(Anomaly).where(Anomaly.dataset_id == dataset_id))
    db.execute(delete(DetectionRun).where(DetectionRun.dataset_id == dataset_id))
    rows = []
    for a in found:
        row = Anomaly(
            dataset_id=dataset_id, detection_run_id=run_id, scope_type="campaign", scope_id=a.campaign_id,
            metric=a.metric, direction=a.direction, anomaly_type=a.anomaly_type,
            window_start=a.window_start, window_end=a.window_end,
            baseline_value=a.baseline_value, current_value=a.current_value, change_pct=a.change_pct,
            robust_z=a.robust_z, p_value=a.p_value, severity=a.severity, est_impact=a.est_impact,
            details={
                "campaign_name": a.campaign_name, "metric_label": metric_label(a.metric),
                "baseline_start": a.baseline_start.isoformat(), "baseline_end": a.baseline_end.isoformat(),
                "days": a.days, "method": a.method, "incident_key": a.incident_key, "is_primary": a.is_primary,
                "contributions": a.contributions,
            },
        )
        db.add(row)
        rows.append(row)
    db.flush()
    for row in rows:
        row.fact_id = f"F-A-{row.id:04d}"
    run = DetectionRun(dataset_id=dataset_id, run_id=run_id, config=asdict(cfg), anomaly_count=len(found),
                       incident_count=len({a.incident_key for a in found}), duration_ms=round(ms, 1))
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def latest_run(db: Session, dataset_id: int) -> DetectionRun | None:
    return db.scalars(select(DetectionRun).where(DetectionRun.dataset_id == dataset_id).order_by(DetectionRun.id.desc())).first()
