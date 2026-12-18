from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Dataset, EvalResult, EvalRun
from app.db.session import SessionLocal, get_db
from app.eval import runner

router = APIRouter(prefix="/eval", tags=["evaluation"])


class RunIn(BaseModel):
    dataset_id: int
    suites: list[str] | None = None
    name: str | None = Field(default=None, max_length=200)


def _execute(run_id: int) -> None:
    with SessionLocal() as db:
        runner.execute_run(db, run_id)


def _run_out(r: EvalRun) -> dict:
    return {"id": r.id, "name": r.name, "provider": r.provider, "model": r.model, "config": r.prompt_versions,
            "status": r.status, "started_at": r.started_at, "finished_at": r.finished_at, "summary": r.summary}


@router.get("/suites")
def suites():
    return runner.SUITES


@router.post("/runs", status_code=202)
def start_run(body: RunIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    if not db.get(Dataset, body.dataset_id):
        raise HTTPException(404, detail="Dataset not found")
    bad = [s for s in body.suites or [] if s not in runner.SUITES]
    if bad:
        raise HTTPException(422, detail=f"Unknown suites: {bad}")
    if db.scalar(select(EvalRun.id).where(EvalRun.status == "running")):
        raise HTTPException(409, detail="An evaluation is already running.")
    run = runner.create_run(db, body.dataset_id, body.suites, body.name)
    background.add_task(_execute, run.id)
    return _run_out(run)


@router.get("/runs")
def list_runs(db: Session = Depends(get_db)):
    return [_run_out(r) for r in db.scalars(select(EvalRun).order_by(EvalRun.id.desc())).all()]


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)):
    r = db.get(EvalRun, run_id)
    if not r:
        raise HTTPException(404, detail="Run not found")
    results = db.scalars(select(EvalResult).where(EvalResult.run_id == run_id).order_by(EvalResult.id)).all()
    return {**_run_out(r), "results": [{"id": x.id, "metric": x.metric_name, "score": x.score, "passed": x.passed,
                                        "details": x.details, "latency_ms": x.latency_ms} for x in results]}


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: int, db: Session = Depends(get_db)):
    r = db.get(EvalRun, run_id)
    if not r:
        raise HTTPException(404, detail="Run not found")
    if r.status == "running":
        raise HTTPException(409, detail="Cannot delete a running evaluation.")
    db.delete(r)
    db.commit()
