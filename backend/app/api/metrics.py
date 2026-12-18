from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import distinct, select
from sqlalchemy.orm import Session

from app.api.datasets import get_dataset_or_404
from app.core import metrics as m
from app.db.models import AdRecord
from app.db.session import get_db

router = APIRouter(prefix="/metrics", tags=["metrics"])
DEFAULT_WINDOW_DAYS = 28


@dataclass
class Scope:
    dataset_id: int
    period: m.Period
    compare: m.Period | None
    filters: dict[str, list[str]]
    data_start: date
    data_end: date


def scope_params(
    dataset_id: int,
    start: date | None = None,
    end: date | None = None,
    compare_start: date | None = None,
    compare_end: date | None = None,
    compare: Literal["previous", "none"] = "previous",
    campaign_id: list[str] = Query(default=[]),
    channel: list[str] = Query(default=[]),
    region: list[str] = Query(default=[]),
    device: list[str] = Query(default=[]),
    objective: list[str] = Query(default=[]),
    ad_group: list[str] = Query(default=[]),
    db: Session = Depends(get_db),
) -> Scope:
    ds = get_dataset_or_404(db, dataset_id)
    end = end or ds.date_max
    start = start or max(ds.date_min, end - timedelta(days=DEFAULT_WINDOW_DAYS - 1))
    if start > end:
        raise HTTPException(422, detail="start must be on or before end")
    period = m.Period(start, end)
    if compare_start or compare_end:
        if not (compare_start and compare_end) or compare_start > compare_end:
            raise HTTPException(422, detail="compare_start and compare_end must both be set and ordered")
        cmp_period: m.Period | None = m.Period(compare_start, compare_end)
    else:
        cmp_period = period.previous() if compare == "previous" else None
    if cmp_period and cmp_period.end < ds.date_min:
        # No data at all in the comparison window: "unknown", not zero.
        cmp_period = None
    filters = {"campaign_id": campaign_id, "channel": channel, "region": region, "device": device,
               "objective": objective, "ad_group": ad_group}
    return Scope(dataset_id, period, cmp_period, {k: v for k, v in filters.items() if v}, ds.date_min, ds.date_max)


def _frame(db: Session, s: Scope, include_compare: bool):
    lo = min(s.period.start, s.compare.start) if include_compare and s.compare else s.period.start
    return m.load_frame(db, s.dataset_id, lo, s.period.end, s.filters)


@router.get("/definitions")
def metric_definitions():
    return m.definitions()


@router.get("/overview")
def metrics_overview(s: Scope = Depends(scope_params), db: Session = Depends(get_db)):
    df = _frame(db, s, include_compare=True)
    out = m.overview(df, s.period, s.compare)
    out["compare_fully_covered"] = bool(s.compare and s.compare.start >= s.data_start)
    out["filters"] = s.filters
    return out


@router.get("/timeseries")
def metrics_timeseries(granularity: Literal["day", "week"] = "day", s: Scope = Depends(scope_params),
                       db: Session = Depends(get_db)):
    df = _frame(db, s, include_compare=False)
    return {"period": s.period.as_dict(), "granularity": granularity, "points": m.timeseries(df, granularity)}


@router.get("/breakdown")
def metrics_breakdown(by: str = "campaign_id", s: Scope = Depends(scope_params), db: Session = Depends(get_db)):
    if by not in m.BREAKDOWN_DIMENSIONS:
        raise HTTPException(422, detail=f"by must be one of {m.BREAKDOWN_DIMENSIONS}")
    df = _frame(db, s, include_compare=True)
    current = m.breakdown(m.filter_period(df, s.period), by)
    previous = {r["key"]: r for r in m.breakdown(m.filter_period(df, s.compare), by)} if s.compare else {}
    for r in current:
        p = previous.get(r["key"])
        r["change_pct"] = {k: m.change_pct(r[k], p[k] if p else None) for k in m.METRIC_KEYS}
    return {"period": s.period.as_dict(), "compare_period": s.compare.as_dict() if s.compare else None,
            "by": by, "rows": current}


@router.get("/filters")
def metric_filters(dataset_id: int, db: Session = Depends(get_db)):
    ds = get_dataset_or_404(db, dataset_id)
    out: dict = {"date_min": ds.date_min, "date_max": ds.date_max}
    for dim in m.BREAKDOWN_DIMENSIONS:
        col = getattr(AdRecord, dim)
        vals = db.scalars(select(distinct(col)).where(AdRecord.dataset_id == dataset_id, col.is_not(None)).order_by(col)).all()
        out[dim] = vals
    out["campaigns"] = [
        {"id": cid, "name": name}
        for cid, name in db.execute(
            select(AdRecord.campaign_id, AdRecord.campaign_name).where(AdRecord.dataset_id == dataset_id)
            .group_by(AdRecord.campaign_id).order_by(AdRecord.campaign_id)
        ).all()
    ]
    return out
