"""API V2. The simulator's hidden parameters are served only by /simulation/.../truth, for people, never to the agent."""
from __future__ import annotations

import json
import threading
from datetime import date
from typing import Annotated, Any, Literal

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.benchmark import suite
from app.business import capability, mapping as mp
from app.business.formula import FormulaError
from app.business.profiles import BusinessProfile
from app.config import REPO_DIR, get_settings
from app.core.ingestion import IngestionError
from app.db.models_v2 import (Approval, AuditLog, BenchmarkRun, BusinessProfileRow, CampaignV2, EvaluationRow, ExecutionRecord, ExperimentRow, FactRow, OptimizationRound, PerfRow,
                              PolicyVersion, StrategyRow, SyncJob)
from app.db.session import get_db
from app.dsp import store
from app.dsp.connectors import ConnectorError, catalogue
from app.governance.policy import AUTONOMY, PolicyConfig
from app.i18n import translate, translate_markdown
from app.learning import bandit
from app.rounds import crossround as xr
from app.rounds import demo
from app.rounds import service as sv
from app.rounds.strategy import CATALOGUE, Cand

router = APIRouter(prefix="/v2", tags=["v2"])
DB = Annotated[Session, Depends(get_db)]
_demo_lock = threading.Lock()


def workspace(x_workspace: Annotated[str | None, Header()] = None) -> str:
    """Separates data between workspaces. This is not authentication."""
    ws = (x_workspace or "default").strip()
    if not ws.replace("-", "").replace("_", "").isalnum() or len(ws) > 60:
        raise HTTPException(422, "Invalid workspace.")
    return ws


WS = Annotated[str, Depends(workspace)]


def row(o: Any, *skip: str) -> dict[str, Any]:
    return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name not in skip}


# ------------------------------------------------------------------ profiles and mapping
@router.get("/profiles")
def list_profiles(db: DB, ws: WS) -> list[dict[str, Any]]:
    sv.ensure_presets(db, ws)
    best: dict[str, BusinessProfileRow] = {}
    for r in db.scalars(select(BusinessProfileRow).where(BusinessProfileRow.workspace_id == ws).order_by(BusinessProfileRow.version)):
        best[r.profile_key] = r
    return [{**row(r), "metrics": [{"metric_id": m.metric_id, "required_fields": m.required_fields, "dependencies": m.dependencies} for m in BusinessProfile.model_validate(r.definition).metrics]} for r in best.values()]


@router.post("/profiles", status_code=201)
def save_profile(body: dict[str, Any], db: DB, ws: WS) -> dict[str, Any]:
    sv.ensure_presets(db, ws)
    try:
        p = BusinessProfile.model_validate(body)
    except (ValidationError, FormulaError) as e:
        errs = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()] if isinstance(e, ValidationError) else [str(e)]
        raise HTTPException(422, {"message": "The profile is not valid.", "errors": errs}) from e
    return row(sv.save_profile(db, ws, p))


def _read(f: UploadFile) -> pd.DataFrame:
    mb = get_settings().upload_max_mb
    content = f.file.read(mb * 1024 * 1024 + 1)
    if len(content) > mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {mb} MB.")
    return mp.read_any(content, f.filename or "upload.csv")


@router.post("/mapping/preview")
def mapping_preview(db: DB, ws: WS, file: UploadFile = File(...), profile_key: str = Form(...)) -> dict[str, Any]:
    p = sv.profile_of(db, sv.latest_profile(db, ws, profile_key).id)
    df = _read(file)
    m = mp.suggest(list(df.columns), p)
    return {"columns": list(df.columns), "rows": len(df), "sample": json.loads(df.head(5).astype("string").to_json(orient="records")), "suggested": m, "targets": mp.targets(p),
            "problems": mp.validate(m, list(df.columns), p, mp.MappingMeta())}


@router.post("/mapping/import", status_code=201)
def mapping_import(db: DB, ws: WS, file: UploadFile = File(...), profile_key: str = Form(...), name: str = Form(..., min_length=1, max_length=200), mapping: str = Form(...), meta: str = Form("{}"),
                   confirmed: bool = Form(False), campaign_id: int | None = Form(None)) -> dict[str, Any]:
    if not confirmed:
        raise HTTPException(422, "Confirm the field mapping before importing.")
    try:
        m, mt = json.loads(mapping), mp.MappingMeta.model_validate_json(meta)
        if not isinstance(m, dict):
            raise ValueError
    except (ValueError, ValidationError) as e:
        raise HTTPException(422, "The mapping is not valid JSON.") from e
    c, rep = sv.import_campaign(db, ws, name, profile_key, _read(file), m, mt, campaign_id)
    return {"campaign_id": c.id, "report": rep}


# ------------------------------------------------------------------ campaigns
class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    profile_key: str
    seed: int = Field(default=1, ge=0, le=10**6)
    scenario: str = Field(default="conversion_drop", pattern="^(conversion_drop|ctr_drop|healthy)$")


def campaign_dict(db: Session, c: CampaignV2) -> dict[str, Any]:
    p, pr = sv.profile_of(db, c.profile_id), db.get(BusinessProfileRow, c.profile_id)
    conn, ts = store.connection(db, c.id), xr.timeline(db, c)
    k = next((t["kpi"] for t in reversed(ts) if t["kpi"]), None)
    hi = db.scalar(select(func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id))
    return {**row(c, "mapping"), "business_type": p.business_type, "profile_key": p.profile_key, "profile_name": p.name, "profile_version": pr.version, "primary_kpi": p.metric(p.primary_kpi).metric_name, "kpi": k, "rounds": len(ts),
            "current_round": ts[-1] if ts else None, "last_outcome": next((t["outcome"] for t in reversed(ts) if t["outcome"]), None), "data_through": hi, "connection": row(conn, "sim_store")}


@router.get("/campaigns")
def campaigns(db: DB, ws: WS) -> list[dict[str, Any]]:
    return [campaign_dict(db, c) for c in db.scalars(select(CampaignV2).where(CampaignV2.workspace_id == ws).order_by(CampaignV2.id.desc()))]


@router.post("/campaigns", status_code=201)
def new_campaign(b: CampaignIn, db: DB, ws: WS) -> dict[str, Any]:
    from app.dsp.simulator import BUSINESS

    sv.ensure_presets(db, ws)
    bt = sv.latest_profile(db, ws, b.profile_key).definition["business_type"]
    f = BUSINESS.get(bt, {}).get("landing")
    first = next(iter(BUSINESS.get(bt, {"rates": {"": 0}})["rates"]))
    issues = {"healthy": [], "conversion_drop": [{"day": 14, "field": f, "device": "mobile", "mult": 0.6}], "ctr_drop": [{"day": 14, "field": first, "device": None, "mult": 0.7}]}[b.scenario]
    return campaign_dict(db, sv.create_simulated(db, ws, b.name, b.profile_key, b.seed, 28, issues, fatigue_scale=0.3))


@router.get("/campaigns/{cid}")
def campaign(cid: int, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    df = store.load_frame(db, cid)
    return {**campaign_dict(db, c), "timeline": xr.timeline(db, c), "conclusions": xr.conclusions(db, c), "settings": sv.settings_of(db, c), "import": c.mapping,
            "capability": capability.assess(df, sv.profile_of(db, c.profile_id)) if len(df) else None}


class AutonomyIn(BaseModel):
    autonomy: str = Field(pattern="^L[0-3]$")


@router.put("/campaigns/{cid}/autonomy")
def set_autonomy(cid: int, b: AutonomyIn, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    if b.autonomy == "L3" and c.source != "simulation":
        raise HTTPException(409, "L3 is available only for simulated campaigns.")
    sv.audit(db, c, "autonomy.changed", "local-user", None, **{"from": c.autonomy, "to": b.autonomy})
    c.autonomy = b.autonomy
    db.commit()
    return campaign_dict(db, c)


@router.get("/campaigns/{cid}/compare")
def compare(cid: int, a: int, b: int, db: DB, ws: WS) -> dict[str, Any]:
    try:
        return xr.compare(db, sv.campaign_of(db, ws, cid), a, b)
    except KeyError as e:
        raise HTTPException(409, e.args[0]) from e


@router.get("/campaigns/{cid}/report")
def report(cid: int, db: DB, ws: WS, kind: str = "lifecycle", format: str = "json", round_number: int | None = None, lang: Literal["en", "zh"] = "en") -> Any:
    c = sv.campaign_of(db, ws, cid)
    if kind not in xr.REPORTS or format not in ("json", "md", "html"):
        raise HTTPException(422, "Unknown report kind or format.")
    try:
        text = xr.report_markdown(db, c, kind, round_number)
    except KeyError as e:
        raise HTTPException(404, e.args[0]) from e
    title = xr.REPORTS[kind]
    if lang == "zh":
        text, title = translate_markdown(text), translate(title)
    fn = f"campaign-{cid}-{kind}{'-zh' if lang == 'zh' else ''}{'' if round_number is None else f'-r{round_number}'}"
    if format == "md":
        return Response(text, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{fn}.md"'})
    if format == "html":
        return Response(xr.report_html(text, title, lang), media_type="text/html; charset=utf-8")
    return {"kind": kind, "title": title, "markdown": text}


# ------------------------------------------------------------------ rounds
def round_dict(db: Session, c: CampaignV2, r: OptimizationRound) -> dict[str, Any]:
    ss = list(db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status != "superseded").order_by(StrategyRow.id)))
    ap = {s.id: [row(a, "policy_result") for a in db.scalars(select(Approval).where(Approval.strategy_id == s.id))] for s in ss}
    ex = db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).first()
    xp = db.scalars(select(ExperimentRow).where(ExperimentRow.round_id == r.id)).first()
    return {**row(r), "campaign_name": c.name, "strategies": [{**row(s), "label": CATALOGUE[s.action_type]["label"], "approvals": ap[s.id]} for s in ss],
            "execution": ex and row(ex), "experiment": xp and row(xp), "evaluations": [row(e) for e in db.scalars(select(EvaluationRow).where(EvaluationRow.round_id == r.id).order_by(EvaluationRow.id))],
            "audit": [row(a) for a in db.scalars(select(AuditLog).where(AuditLog.round_id == r.id).order_by(AuditLog.id))]}


class RoundIn(BaseModel):
    kind: str = Field(default="optimization", pattern="^(baseline|optimization)$")


@router.post("/campaigns/{cid}/rounds", status_code=201)
def new_round(cid: int, b: RoundIn, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    return round_dict(db, c, sv.create_round(db, c, b.kind))


@router.get("/rounds/{rid}")
def get_round(rid: int, db: DB, ws: WS) -> dict[str, Any]:
    return round_dict(db, *sv.round_of(db, ws, rid))


@router.get("/rounds/{rid}/facts")
def facts(rid: int, db: DB, ws: WS) -> list[dict[str, Any]]:
    sv.round_of(db, ws, rid)
    return [row(f) for f in db.scalars(select(FactRow).where(FactRow.round_id == rid).order_by(FactRow.id))]


class StepIn(BaseModel):
    actor: str = Field(default="local-user", min_length=1, max_length=80)
    reason: str | None = Field(default=None, max_length=1000)
    start_date: date | None = None
    keep: bool | None = None


STEPS = {"analyze", "propose", "execute", "retry", "evaluate", "finish", "close", "cancel", "emergency-rollback"}


@router.post("/rounds/{rid}/{step}")
def step(rid: int, step: str, db: DB, ws: WS, b: StepIn | None = None) -> dict[str, Any]:
    if step not in STEPS:
        raise HTTPException(404, "Unknown step.")
    b = b or StepIn()
    c, r = sv.round_of(db, ws, rid)
    if step == "analyze":
        sv.analyze_round(db, c, r, b.actor)
    elif step == "propose":
        sv.propose_round(db, c, r, actor=b.actor)
        _auto_approve(db, c, r)
    elif step == "execute":
        sv.execute(db, c, r, b.actor, b.start_date)
    elif step == "retry":
        sv.retry(db, c, r, b.actor)
    elif step == "evaluate":
        sv.evaluate_round(db, c, r, b.actor)
    elif step == "finish":
        if b.keep is None:
            raise HTTPException(422, "Say whether to keep the change.")
        sv.finish(db, c, r, b.keep, b.actor, b.reason)
    elif step == "close":
        sv.close_baseline(db, c, r, b.actor)
    elif step == "cancel":
        sv.cancel(db, c, r, b.actor, b.reason)
    else:
        if not b.reason:
            raise HTTPException(422, "Give a reason for the emergency rollback.")
        sv.emergency_rollback(db, c, r, b.actor, b.reason)
    return round_dict(db, c, r)


def _auto_approve(db: Session, c: CampaignV2, r: OptimizationRound) -> None:
    """L3, simulation only: the best low-risk strategy that passes every rule."""
    if c.autonomy != "L3" or r.state != "PENDING_APPROVAL":
        return
    for s in db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status == "proposed").order_by(StrategyRow.id)):
        if s.policy_result["auto_approvable"]:
            sv.review(db, c, r, s, True, "policy-engine (L3, simulation)")
            return


@router.post("/rounds/{rid}/strategies/add", status_code=201)
def add_strategy(rid: int, b: Cand, db: DB, ws: WS) -> dict[str, Any]:
    c, r = sv.round_of(db, ws, rid)
    sv.add_strategy(db, c, r, b)
    return round_dict(db, c, r)


class ReviewIn(BaseModel):
    approve: bool
    reviewer: str = Field(default="local-user", min_length=1, max_length=80)
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/strategies/{sid}/review")
def review(sid: int, b: ReviewIn, db: DB, ws: WS) -> dict[str, Any]:
    s = db.get(StrategyRow, sid)
    if not s:
        raise HTTPException(404, "Strategy not found.")
    c, r = sv.round_of(db, ws, s.round_id)
    sv.review(db, c, r, s, b.approve, b.reviewer, b.comment)
    return round_dict(db, c, r)


# ------------------------------------------------------------------ DSP, sync, simulation
@router.get("/dsp/platforms")
def platforms() -> list[dict[str, Any]]:
    return catalogue()


@router.get("/dsp/connections")
def connections(db: DB, ws: WS) -> list[dict[str, Any]]:
    out = []
    for c in db.scalars(select(CampaignV2).where(CampaignV2.workspace_id == ws).order_by(CampaignV2.id.desc())):
        jobs = [row(j) for j in db.scalars(select(SyncJob).where(SyncJob.campaign_id == c.id).order_by(SyncJob.id.desc()).limit(8))]
        out.append({**row(store.connection(db, c.id), "sim_store"), "campaign_name": c.name, "data_through": db.scalar(select(func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id)),
                    "rows": db.scalar(select(func.count()).select_from(PerfRow).where(PerfRow.campaign_id == c.id)), "jobs": jobs})
    return out


class SyncIn(BaseModel):
    mode: str = Field(default="incremental", pattern="^(incremental|backfill|reconcile)$")


@router.post("/campaigns/{cid}/sync")
def run_sync(cid: int, b: SyncIn, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    if c.source != "simulation":
        raise HTTPException(409, "Uploaded campaigns are updated by importing a file.")
    return row(store.sync(db, c, sv.profile_of(db, c.profile_id).fields, b.mode))


class ScheduleIn(BaseModel):
    interval_minutes: int | None = Field(default=None, ge=5, le=1440)


@router.put("/campaigns/{cid}/schedule")
def schedule(cid: int, b: ScheduleIn, db: DB, ws: WS) -> dict[str, Any]:
    """Data sync only. Execution never runs on a schedule."""
    from app.config import get_settings
    from app.dsp.scheduler import next_run

    c = sv.campaign_of(db, ws, cid)
    conn = store.connection(db, cid)
    conn.sync_interval_minutes, conn.next_sync_at = b.interval_minutes, next_run(b.interval_minutes)
    sv.audit(db, c, "sync.schedule", "local-user", None, minutes=b.interval_minutes)
    db.commit()
    return {**row(conn, "sim_store"), "scheduler_enabled": get_settings().sync_scheduler_enabled}


class AdvanceIn(BaseModel):
    days: int = Field(ge=1, le=60)


@router.post("/simulation/{cid}/advance")
def advance(cid: int, b: AdvanceIn, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    sv.advance(db, c, b.days)
    return campaign_dict(db, c)


class FailIn(BaseModel):
    kind: str = Field(pattern="^(rate_limit|timeout|unavailable|timeout_after_commit|rollback_failure)$")
    times: int = Field(default=1, ge=1, le=10)


@router.post("/simulation/{cid}/fail")
def inject(cid: int, b: FailIn, db: DB, ws: WS) -> dict[str, Any]:
    c = sv.campaign_of(db, ws, cid)
    conn = store.connection(db, cid)
    d = store.open_mock(conn)
    d.s["fail_next"] += [b.kind] * b.times
    store.save_mock(conn, d)
    sv.audit(db, c, "simulation.failure_injected", "local-user", None, kind=b.kind, times=b.times)
    db.commit()
    return {"queued": d.s["fail_next"]}


@router.get("/simulation/{cid}/truth")
def truth(cid: int, db: DB, ws: WS) -> dict[str, Any]:
    """True effects next to the estimates. For people judging the evaluation engine; not part of any agent input."""
    sv.campaign_of(db, ws, cid)
    d = store.open_mock(store.connection(db, cid))
    out = []
    for x in db.scalars(select(ExecutionRecord).join(OptimizationRound, ExecutionRecord.round_id == OptimizationRound.id).where(OptimizationRound.campaign_id == cid).order_by(ExecutionRecord.id)):
        r, e = db.get(OptimizationRound, x.round_id), None
        e = xr.final_eval(db, r)
        if e and e.is_final and r.decision:      # revealed only after the decision
            p, t = e.result["primary"], d.s.get("truth", {}).get(x.idempotency_key)
            out.append({"round_number": r.round_number, "true_lift": t, "estimate": p.get("lift"), "ci_low": p.get("ci_low"), "ci_high": p.get("ci_high"), "covered": None if t is None or p.get("ci_low") is None else p["ci_low"] <= t <= p["ci_high"]})
    return {"label": "SIMULATION GROUND TRUTH", "note": "Shown after a round is decided. The agent never receives these values.", "effects": out}


# ------------------------------------------------------------------ governance, learning, demo
@router.get("/governance")
def get_governance(db: DB, ws: WS) -> dict[str, Any]:
    cfg, v = sv.governance(db, ws)
    return {"version": v, "config": cfg.model_dump(), "autonomy_levels": AUTONOMY}


class GovIn(BaseModel):
    config: PolicyConfig
    actor: str = Field(default="local-user", min_length=1, max_length=80)


@router.put("/governance")
def put_governance(b: GovIn, db: DB, ws: WS) -> dict[str, Any]:
    sv.set_governance(db, ws, b.config, b.actor)
    return get_governance(db, ws)


@router.get("/audit")
def audit_log(db: DB, ws: WS, campaign_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    q = select(AuditLog).where(AuditLog.workspace_id == ws)
    if campaign_id:
        q = q.where(AuditLog.campaign_id == campaign_id)
    return [row(a) for a in db.scalars(q.order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 500)))]


@router.get("/learning")
def learning(db: DB, ws: WS) -> dict[str, Any]:
    names = {c.id: c.name for c in db.scalars(select(CampaignV2).where(CampaignV2.workspace_id == ws))}
    mem = sv.memory_rows(db, ws)
    vs = db.scalars(select(PolicyVersion).where(PolicyVersion.workspace_id == ws).order_by(PolicyVersion.version))
    return {"beliefs": sv.beliefs(db, ws), "memory": [{**m, "campaign_name": names.get(m["campaign_id"])} for m in reversed(mem)], "versions": [{"version": v.version, "created_at": v.created_at, "trigger_memory_id": v.trigger_memory_id} for v in vs],
            "labels": {k: v["label"] for k, v in CATALOGUE.items()}}


class BanditIn(BaseModel):
    rounds: int = Field(default=120, ge=20, le=300)
    seeds: int = Field(default=20, ge=5, le=30)
    delay: int = Field(default=2, ge=0, le=10)
    drift: bool = False
    exploration_budget: float = Field(default=0.5, ge=0, le=1)


@router.post("/learning/simulate")
def simulate(b: BanditIn) -> dict[str, Any]:
    return {**bandit.simulate(**b.model_dump()), "offline": bandit.offline_evaluation()}


@router.post("/demo/{key}", status_code=201)
def run_demo(key: str, db: DB, ws: WS) -> dict[str, Any]:
    if key not in demo.DEMOS:
        raise HTTPException(404, "Unknown demo.")
    if not _demo_lock.acquire(blocking=False):
        raise HTTPException(409, "A demo is already being prepared.")
    try:
        sv.ensure_presets(db, ws)
        return campaign_dict(db, demo.create(db, ws, key))
    finally:
        _demo_lock.release()


# ------------------------------------------------------------------ benchmark
SUITE_ARGS = {"per_kind": 4, "seed": 5000}


class BenchIn(BaseModel):
    kind: str = Field(default="diagnosis", pattern="^diagnosis$")


@router.get("/benchmark")
def benchmark(db: DB) -> dict[str, Any]:
    f = REPO_DIR / "docs" / "eval" / "benchmark_v2.json"
    runs = list(db.scalars(select(BenchmarkRun).order_by(BenchmarkRun.id.desc()).limit(50)))
    systems = []
    for k, name in suite.SYSTEMS.items():
        r = next((r for r in runs if r.system == k), None)
        systems.append({"key": k, "name": name, "status": "evaluated" if r else "not_evaluated", "run": r and {**row(r, "cases")}})
    return {"systems": systems, "runs": [row(r, "cases") for r in runs], "full_run": json.loads(f.read_text()) if f.exists() else None, "suite": {"version": suite.SUITE, **SUITE_ARGS}, "rubric": suite.RUBRIC}


@router.post("/benchmark/run", status_code=201)
def run_benchmark(b: BenchIn, db: DB) -> dict[str, Any]:
    from app.config import get_settings

    s, res = get_settings(), suite.run_diagnosis(**SUITE_ARGS)
    r = BenchmarkRun(system="C", kind=b.kind, source="executed", config={**res["config"], "llm": s.llm_model, "llm_is_mock": s.llm_is_mock}, summary=res["summary"], cases=res["cases"])
    db.add(r)
    db.commit()
    return row(r)


@router.get("/benchmark/bundle")
def benchmark_bundle() -> Response:
    return Response(suite.bundle(**SUITE_ARGS), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="adinsight-benchmark-tasks.zip"'})


class ImportIn(BaseModel):
    system: str = Field(pattern="^[AB]$")
    agent: str = Field(min_length=2, max_length=100, description="Product and model that produced the answers")
    run_date: date
    operator: str = Field(min_length=1, max_length=80)
    answers: list[dict[str, Any]] = Field(min_length=1, max_length=500)


@router.post("/benchmark/import", status_code=201)
def benchmark_import(b: ImportIn, db: DB) -> dict[str, Any]:
    """The same scorer as system C. Results stay labelled as imported: the app did not run the agent."""
    try:
        res = suite.score_import(b.answers, **SUITE_ARGS)
    except (ValueError, ValidationError) as e:
        raise HTTPException(422, f"The answers cannot be scored: {str(e)[:300]}") from e
    r = BenchmarkRun(system=b.system, kind="diagnosis", source="imported", config={**res["config"], "agent": b.agent, "run_date": str(b.run_date), "operator": b.operator}, summary=res["summary"], cases=res["cases"])
    db.add(r)
    db.commit()
    return row(r)


def install_error_handlers(app: Any) -> None:
    from fastapi.responses import JSONResponse

    @app.exception_handler(sv.FlowError)
    async def _flow(_: Any, e: sv.FlowError) -> JSONResponse:
        return JSONResponse({"detail": {"message": str(e), "details": e.details}}, e.status)

    @app.exception_handler(ConnectorError)
    async def _conn(_: Any, e: ConnectorError) -> JSONResponse:
        return JSONResponse({"detail": {"message": str(e)}}, 409)

    @app.exception_handler(IngestionError)
    async def _ing(_: Any, e: IngestionError) -> JSONResponse:
        return JSONResponse({"detail": {"message": str(e), "details": e.payload}}, 422)


