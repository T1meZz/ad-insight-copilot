from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import report as rp
from app.db.models import Dataset, Report
from app.db.session import get_db

router = APIRouter(prefix="/reports", tags=["reports"])


class ReportIn(BaseModel):
    dataset_id: int
    client_name: str = Field(min_length=1, max_length=200)
    campaign_ids: list[str] = []
    start: date | None = None
    end: date | None = None
    tone: Literal["executive", "detailed"] = "executive"
    title: str | None = Field(default=None, max_length=255)


def _get(db: Session, report_id: int) -> Report:
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, detail="Report not found")
    return r


def _err(e: rp.ReportError) -> HTTPException:
    return HTTPException(e.status_code, detail={"message": str(e), **e.details} if e.details else str(e))


@router.post("", status_code=201)
def create(body: ReportIn, db: Session = Depends(get_db)):
    ds = db.get(Dataset, body.dataset_id)
    if not ds:
        raise HTTPException(404, detail="Dataset not found")
    start, end = body.start, body.end
    if not (start and end):
        start, end = rp.default_period(ds)
    try:
        r = rp.create_report(db, dataset_id=ds.id, client_name=body.client_name.strip(), campaign_ids=body.campaign_ids,
                             start=start, end=end, tone=body.tone, title=body.title)
    except rp.ReportError as e:
        raise _err(e) from e
    return rp.bundle(db, r)


@router.get("")
def list_reports(dataset_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(Report).order_by(Report.id.desc())
    if dataset_id:
        stmt = stmt.where(Report.dataset_id == dataset_id)
    out = []
    for r in db.scalars(stmt).all():
        rd = rp.readiness(rp.sections(db, r))
        out.append({"id": r.id, "title": r.title, "client_name": r.client_name, "status": r.status, "version": r.version,
                    "period_start": r.period_start, "period_end": r.period_end, "tone": r.tone, "created_at": r.created_at,
                    "readiness": rd})
    return out


@router.get("/{report_id}")
def get_report(report_id: int, db: Session = Depends(get_db)):
    return rp.bundle(db, _get(db, report_id))


@router.post("/{report_id}/regenerate")
def regenerate(report_id: int, db: Session = Depends(get_db)):
    try:
        r = rp.regenerate(db, _get(db, report_id))
    except rp.ReportError as e:
        raise _err(e) from e
    return rp.bundle(db, r)


@router.post("/{report_id}/finalize")
def finalize(report_id: int, db: Session = Depends(get_db)):
    try:
        r = rp.finalize(db, _get(db, report_id))
    except rp.ReportError as e:
        raise _err(e) from e
    return rp.bundle(db, r)


@router.get("/{report_id}/export")
def export(report_id: int, format: Literal["md", "html"] = "md", inline: bool = False, db: Session = Depends(get_db)):
    r = _get(db, report_id)
    stem = f"campaign-report-{r.id}-v{r.version}-{'final' if r.status == 'final' else 'draft'}"
    disp = "inline" if inline else "attachment"
    if format == "html":
        return HTMLResponse(rp.to_html(db, r), headers={"Content-Disposition": f'{disp}; filename="{stem}.html"'})
    return PlainTextResponse(rp.to_markdown(db, r), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'{disp}; filename="{stem}.md"'})


@router.delete("/{report_id}", status_code=204)
def delete(report_id: int, db: Session = Depends(get_db)):
    r = _get(db, report_id)
    from app.db.models import AIItem  # local: keep imports small

    for it in db.scalars(select(AIItem).where(AIItem.parent_type == "report", AIItem.parent_id == r.id)).all():
        db.delete(it)
    db.delete(r)
    db.commit()
