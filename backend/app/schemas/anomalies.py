from datetime import date, datetime
from typing import Any

from pydantic import BaseModel


class AnomalyOut(BaseModel):
    id: int
    dataset_id: int
    fact_id: str | None
    campaign_id: str
    campaign_name: str
    metric: str
    metric_label: str
    direction: str
    anomaly_type: str
    severity: str
    window_start: date
    window_end: date
    baseline_start: date
    baseline_end: date
    days: int
    baseline_value: float | None
    current_value: float | None
    change_pct: float | None
    robust_z: float | None
    p_value: float | None
    est_impact: dict[str, float]
    method: str
    incident_key: str
    is_primary: bool
    related_ids: list[int] = []
    contributions: dict[str, Any] = {}


class DetectionRunOut(BaseModel):
    run_id: str
    created_at: datetime
    anomaly_count: int
    incident_count: int
    duration_ms: float | None
    config: dict[str, Any] | None


class AnomalyListOut(BaseModel):
    run: DetectionRunOut | None
    anomalies: list[AnomalyOut]
