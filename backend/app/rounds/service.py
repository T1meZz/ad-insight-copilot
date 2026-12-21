"""Runs the closed loop and persists every step. Each public function is one user or system action."""
from __future__ import annotations

import copy
import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.llm import LLMProvider
from app.business import mapping as mp
from app.business.profiles import PRESETS, BusinessProfile
from app.db.models_v2 import (Approval, AuditLog, BusinessProfileRow, CampaignSnapshot, CampaignV2, DSPConnection, EvaluationRow, ExecutionRecord, ExperimentRow, FactRow,
                              GovernanceConfig, Incident, OptimizationRound, PerfRow, PolicyVersion, StrategyMemory, StrategyRow)
from app.dsp import simulator as sim
from app.dsp import store
from app.dsp.connectors import ConnectorError, MockDSP
from app.governance.policy import PolicyConfig, PolicyContext, check as policy_check, risk_level
from app.learning import beliefs as bl
from app.rounds import evaluate as ev
from app.rounds import states
from app.rounds.analysis import analyze as run_analysis
from app.rounds.strategy import CATALOGUE, Cand, check_candidate, describe_action, propose as run_proposal


class FlowError(Exception):
    def __init__(self, message: str, status: int = 409, details: Any = None):
        super().__init__(message)
        self.status, self.details = status, details


# ------------------------------------------------------------------ helpers
def audit(db: Session, c: CampaignV2, event: str, actor: str, r: OptimizationRound | None = None, **detail: Any) -> None:
    db.add(AuditLog(workspace_id=c.workspace_id, campaign_id=c.id, round_id=r.id if r else None, actor=actor, event=event, detail=detail))


def move(db: Session, c: CampaignV2, r: OptimizationRound, to: str, actor: str = "system", **detail: Any) -> None:
    try:
        states.check(r.state, to)
    except states.IllegalTransition as e:
        raise FlowError(str(e)) from e
    audit(db, c, f"round.{to.lower()}", actor, r, **{"from": r.state, **detail})
    r.state = to


def ensure_presets(db: Session, ws: str = "default") -> None:
    have = set(db.scalars(select(BusinessProfileRow.profile_key).where(BusinessProfileRow.workspace_id == ws)))
    for k, p in PRESETS.items():
        if k not in have:
            db.add(BusinessProfileRow(workspace_id=ws, profile_key=k, version=1, is_preset=True, definition=p.model_dump()))
    db.commit()


def save_profile(db: Session, ws: str, p: BusinessProfile, actor: str = "local-user") -> BusinessProfileRow:
    """Editing never changes an existing version; rounds keep the version they ran with."""
    last = db.scalar(select(func.max(BusinessProfileRow.version)).where(BusinessProfileRow.workspace_id == ws, BusinessProfileRow.profile_key == p.profile_key)) or 0
    row = BusinessProfileRow(workspace_id=ws, profile_key=p.profile_key, version=last + 1, definition=p.model_dump())
    db.add(row)
    db.add(AuditLog(workspace_id=ws, actor=actor, event="profile.saved", detail={"profile_key": p.profile_key, "version": last + 1}))
    db.commit()
    return row


def latest_profile(db: Session, ws: str, key: str) -> BusinessProfileRow:
    row = db.scalars(select(BusinessProfileRow).where(BusinessProfileRow.workspace_id == ws, BusinessProfileRow.profile_key == key).order_by(BusinessProfileRow.version.desc())).first()
    if not row:
        raise FlowError(f"Unknown business profile '{key}'.", 404)
    return row


def profile_of(db: Session, profile_id: int) -> BusinessProfile:
    return BusinessProfile.model_validate(db.get(BusinessProfileRow, profile_id).definition)


def governance(db: Session, ws: str) -> tuple[PolicyConfig, int]:
    row = db.scalars(select(GovernanceConfig).where(GovernanceConfig.workspace_id == ws).order_by(GovernanceConfig.version.desc())).first()
    return (PolicyConfig.model_validate(row.config), row.version) if row else (PolicyConfig(), 0)


def set_governance(db: Session, ws: str, cfg: PolicyConfig, actor: str) -> int:
    old, v = governance(db, ws)
    db.add(GovernanceConfig(workspace_id=ws, version=v + 1, config=cfg.model_dump(), changed_by=actor))
    a, b = old.model_dump(), cfg.model_dump()
    db.add(AuditLog(workspace_id=ws, actor=actor, event="policy.changed", detail={"version": v + 1, "changes": {k: [a[k], b[k]] for k in b if a[k] != b[k]}}))
    db.commit()
    return v + 1


def campaign_of(db: Session, ws: str, cid: int) -> CampaignV2:
    c = db.get(CampaignV2, cid)
    if not c or c.workspace_id != ws:
        raise FlowError("Campaign not found.", 404)
    return c


def round_of(db: Session, ws: str, rid: int) -> tuple[CampaignV2, OptimizationRound]:
    r = db.get(OptimizationRound, rid)
    if not r:
        raise FlowError("Round not found.", 404)
    return campaign_of(db, ws, r.campaign_id), r


def rounds(db: Session, cid: int) -> list[OptimizationRound]:
    return list(db.scalars(select(OptimizationRound).where(OptimizationRound.campaign_id == cid).order_by(OptimizationRound.round_number)))


def snapshot(db: Session, r: OptimizationRound, kind: str, df: pd.DataFrame, **meta: Any) -> CampaignSnapshot:
    data = store.pack(df.assign(date=df["date"].astype(str)).astype(object).where(df.notna(), None).to_dict("records"))
    raw_hash = hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()
    v = (db.scalar(select(func.max(CampaignSnapshot.version)).where(CampaignSnapshot.round_id == r.id, CampaignSnapshot.kind == kind)) or 0) + 1
    s = CampaignSnapshot(round_id=r.id, kind=kind, version=v, sha256=raw_hash, row_count=len(df), payload=data, meta=meta)
    db.add(s)
    return s


def memory_rows(db: Session, ws: str, **eq: Any) -> list[dict[str, Any]]:
    q = select(StrategyMemory).where(StrategyMemory.workspace_id == ws)
    for k, v in eq.items():
        q = q.where(getattr(StrategyMemory, k) == v)
    cols = [x.name for x in StrategyMemory.__table__.columns]
    return [{k: getattr(m, k) for k in cols} for m in db.scalars(q.order_by(StrategyMemory.id))]


def beliefs(db: Session, ws: str) -> list[dict[str, Any]]:
    return bl.build(memory_rows(db, ws))


# ------------------------------------------------------------------ campaigns
def create_simulated(db: Session, ws: str, name: str, profile_key: str, seed: int, days: int, issues: list[dict[str, Any]] | None = None, is_demo: bool = False,
                     start: date = date(2026, 3, 2), actor: str = "local-user", **world: Any) -> CampaignV2:
    pr = latest_profile(db, ws, profile_key)
    bt = pr.definition["business_type"]
    if bt not in sim.BUSINESS:
        raise FlowError(f"The simulator has no market for business type '{bt}'. Upload data instead.", 422)
    c = CampaignV2(workspace_id=ws, name=name, profile_id=pr.id, source="simulation", is_demo=is_demo)
    db.add(c)
    db.flush()
    dsp = MockDSP(MockDSP.new_store(sim.new_world(bt, seed, start, issues, **world), name, str(c.id)))
    dsp.s["truth"] = {}
    dsp.advance(days)
    db.add(DSPConnection(campaign_id=c.id, platform="mock_dsp", environment="simulation", sim_store=store.pack(dsp.s)))
    audit(db, c, "campaign.created", actor, source="simulation", seed=seed)
    db.commit()
    store.sync(db, c, profile_of(db, c.profile_id).fields, "backfill")
    return c


def import_campaign(db: Session, ws: str, name: str, profile_key: str, raw: pd.DataFrame, mapping: dict[str, str | None], meta: mp.MappingMeta, campaign_id: int | None = None,
                    actor: str = "local-user") -> tuple[CampaignV2, dict[str, Any]]:
    if campaign_id:
        c = campaign_of(db, ws, campaign_id)
        if c.source != "upload":
            raise FlowError("Files can only be added to an uploaded campaign.")
        pr = db.get(BusinessProfileRow, c.profile_id)
    else:
        pr = latest_profile(db, ws, profile_key)
        c = None
    p = BusinessProfile.model_validate(pr.definition)
    df, rep = mp.apply(raw, mapping, p, meta)
    if c is None:
        c = CampaignV2(workspace_id=ws, name=name, profile_id=pr.id, source="upload", autonomy="L1")
        db.add(c)
        db.flush()
        db.add(DSPConnection(campaign_id=c.id, platform="file", environment="file"))
        db.flush()
    dims = [d for d in store.DIMS if d in df.columns]
    df = df.groupby(["date", *dims], dropna=False, as_index=False).sum(min_count=1)
    recs = df.assign(date=df["date"].astype(str)).astype(object).where(df.notna(), None).to_dict("records")
    rep["stored"] = store.upsert(db, c.id, recs, p.fields)
    c.mapping = {"mapping": mapping, "report": rep, "confirmed_by": actor}
    store.connection(db, c.id).last_sync_at = datetime.now(timezone.utc)
    audit(db, c, "data.imported", actor, rows=rep["rows_loaded"], issues=len(rep["issues"]))
    db.commit()
    return c, rep


def settings_of(db: Session, c: CampaignV2) -> list[dict[str, Any]]:
    conn = store.connection(db, c.id)
    return store.open_mock(conn).get_ad_groups(str(c.id)) if conn.platform == "mock_dsp" else []


def _last_change_end(db: Session, cid: int) -> date | None:
    ends = [x.result.get("ended_on") for x in db.scalars(select(ExecutionRecord).join(OptimizationRound, ExecutionRecord.round_id == OptimizationRound.id).where(OptimizationRound.campaign_id == cid)) if x.result]
    ends = [date.fromisoformat(e) for e in ends if e]
    return max(ends) if ends else None


# ------------------------------------------------------------------ round steps
def create_round(db: Session, c: CampaignV2, kind: str = "optimization", actor: str = "local-user") -> OptimizationRound:
    rs = rounds(db, c.id)
    if rs and rs[-1].state not in states.TERMINAL:
        raise FlowError(f"Round {rs[-1].round_number} is still open ({rs[-1].state}). Finish or cancel it first.")
    p = profile_of(db, c.profile_id)
    lo, hi = db.execute(select(func.min(PerfRow.date), func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id)).one()
    if lo is None:
        raise FlowError("No data has been synced yet.")
    w = p.windows
    if c.reference_start is None:
        c.reference_start, c.reference_end = lo, lo + timedelta(w.baseline_days - 1)
    since = max(c.reference_end + timedelta(1), (_last_change_end(db, c.id) or date.min) + timedelta(1) if _last_change_end(db, c.id) else date.min, hi - timedelta(w.observation_days + w.conversion_lag_days - 1))
    need = governance(db, c.workspace_id)[0].min_observation_days
    hi -= timedelta(w.conversion_lag_days)     # the newest days still miss late conversions and would look like a drop
    days = (hi - since).days + 1
    if days < need:
        raise FlowError(f"{max(days, 0)} complete days of data since the last change; at least {need} are needed before the next round.")
    r = OptimizationRound(campaign_id=c.id, round_number=(rs[-1].round_number + 1) if rs else 0, kind=kind, profile_id=c.profile_id, observation_start=since, observation_end=hi)
    db.add(r)
    db.flush()
    audit(db, c, "round.created", actor, r, number=r.round_number)
    move(db, c, r, "DATA_READY")
    db.commit()
    return r


def analyze_round(db: Session, c: CampaignV2, r: OptimizationRound, actor: str = "local-user") -> OptimizationRound:
    move(db, c, r, "ANALYZING", actor)
    db.commit()
    try:
        p = profile_of(db, r.profile_id)
        df = store.load_frame(db, c.id)
        used = df[((df["date"] >= c.reference_start) & (df["date"] <= c.reference_end)) | ((df["date"] >= r.observation_start) & (df["date"] <= r.observation_end))]
        a = run_analysis(df, p, (c.reference_start, c.reference_end), (r.observation_start, r.observation_end))
        s = snapshot(db, r, "analysis", used, reference=a["reference_window"], observation=a["observation_window"], profile_id=r.profile_id)
        db.flush()
        r.analysis = {**a, "snapshot": {"id": s.id, "version": s.version, "sha256": s.sha256, "rows": s.row_count}}
        r.proposal = None
        for old in db.scalars(select(Incident).where(Incident.round_id == r.id)):
            old.superseded = True
        for i in a["incidents"]:
            db.add(Incident(round_id=r.id, key=i["key"], root_metric=i["root_metric"], severity=i["severity"], detail=i))
        move(db, c, r, "DIAGNOSED", snapshot=s.sha256[:12], incidents=len(a["incidents"]))
        r.error = None
        db.commit()
    except Exception as e:  # noqa: BLE001 - any failure must leave a recoverable state
        db.rollback()
        r = db.get(OptimizationRound, r.id)
        move(db, c, r, "FAILED", error=str(e)[:300])
        r.error = f"Analysis failed: {e}"[:500]
        db.commit()
        raise FlowError(r.error, 500) from e
    return r


def relevant_history(db: Session, c: CampaignV2, r: OptimizationRound, limit: int = 6) -> list[dict[str, Any]]:
    """Episodic memory for the context pack: this campaign's results, those matching today's incidents first. Not the whole history."""
    roots = {i["root_metric"] for i in (r.analysis or {}).get("incidents", [])}
    rows = memory_rows(db, c.workspace_id, campaign_id=c.id)
    rows.sort(key=lambda m: (m["trigger_metric"] in roots, bl.counted(m["outcome"]), m["round_number"]), reverse=True)
    keep = ("round_number", "action_type", "target_entity", "params", "param_bucket", "trigger_metric", "outcome", "lift", "ci_low", "ci_high", "primary_kpi", "method", "evidence_quality", "decision", "evaluation_id")
    return [{k: m[k] for k in keep} for m in rows[:limit]]


def policy_context(db: Session, c: CampaignV2, r: OptimizationRound, action: dict[str, Any]) -> PolicyContext:
    cfg, _ = governance(db, c.workspace_id)
    conn = store.connection(db, c.id)
    hist = memory_rows(db, c.workspace_id, campaign_id=c.id)
    execs = list(db.scalars(select(ExecutionRecord).join(OptimizationRound, ExecutionRecord.round_id == OptimizationRound.id).where(OptimizationRound.campaign_id == c.id).order_by(ExecutionRecord.id)))
    hi = db.scalar(select(func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id))
    end = _last_change_end(db, c.id)
    bad = 0
    for m in reversed(hist):
        if m["outcome"] not in bl.FAILURE:
            break
        bad += 1
    failed_calls = 0
    for x in reversed(execs):
        if x.status != "failed":
            break
        failed_calls += 1
    mine = (action["action_type"], action["target"], bl.param_bucket(action["action_type"], action.get("params") or {}))
    base = dict(environment=conn.environment, autonomy=c.autonomy, observed_days=(r.observation_end - r.observation_start).days + 1, consecutive_failures=max(bad, failed_calls),
                duplicate=any(x.round_id == r.id and x.status != "failed" for x in execs), failed_before=any((m["action_type"], m["target_entity"], m["param_bucket"]) == mine and m["outcome"] in bl.FAILURE for m in hist),
                past_budget_changes=[m["params"].get("pct", 0) for m in hist if m["action_type"] in ev.BUDGET_ACTIONS and m["decision"] == "rollout"
                                     and (d := db.get(OptimizationRound, m["round_id"]).observation_end) and (hi - d).days <= cfg.cumulative_window_days],
                days_since_last_change=(hi - end).days if end else None, actions_today=sum(1 for x in execs if x.start_date and x.start_date == hi + timedelta(1) and x.status != "failed"))
    if conn.platform != "mock_dsp":
        return PolicyContext(**{**base, "autonomy": "L2"}, can_write=False, can_rollback=True, manual=True)
    dsp = store.open_mock(conn)
    cap = dsp.get_capabilities()
    return PolicyContext(**base, can_write=cap["write"], can_rollback=action["action_type"] in cap["rollback"], budgets=dsp.get_budget(""), bids=dsp.get_bid_settings(""), groups=dsp.get_ad_groups(""),
                         experiment_running=bool(dsp.world["experiment"]), connector_errors=[e for e in dsp.validate_action("", action) if "already running" not in e])


def action_of(s: StrategyRow) -> dict[str, Any]:
    return {"action_type": s.action_type, "target": s.target_entity, "params": s.params or {}}


def _add_strategy(db: Session, c: CampaignV2, r: OptimizationRound, p: BusinessProfile, df: pd.DataFrame, x: dict[str, Any], origin: str) -> StrategyRow:
    act = {"action_type": x["action_type"], "target": x["target"], "params": x["params"]}
    if c.source == "upload":
        plan = ev.plan(df, p, x["action_type"], "ab" if "arm" in df.columns and {"control", "treatment"} <= set(df["arm"].dropna()) else "observational")
        plan["why"] = "The file contains control and treatment arms." if plan["design"] == "ab" else "The file has no control group, so only a before and after comparison is possible. It cannot validate the strategy."
    else:
        plan = ev.plan(df, p, x["action_type"])
    s = StrategyRow(campaign_id=c.id, round_id=r.id, origin=origin, action_type=x["action_type"], target_entity=x["target"], params=x["params"], trigger_metric=x.get("trigger_metric"),
                    current_value=x["current_value"], proposed_value=x["proposed_value"], rationale=x["rationale"], expected_effect=x["expected_effect"], evidence_ids=x["evidence"],
                    risk_level=risk_level(x["action_type"], x["params"]), required_permissions=["campaign:write", "strategy:approve"], evaluation_plan=plan,
                    rollback_plan=f"{CATALOGUE[x['action_type']]['reversible']} if a guardrail is violated or the test does not show an improvement.", ranking=x.get("ranking"))
    s.policy_result = policy_check(act, policy_context(db, c, r, act), governance(db, c.workspace_id)[0])
    db.add(s)
    return s


def propose_round(db: Session, c: CampaignV2, r: OptimizationRound, provider: LLMProvider | None = None, actor: str = "local-user") -> OptimizationRound:
    if r.state == "PENDING_APPROVAL":
        move(db, c, r, "DIAGNOSED", actor, reason="regenerate")
    if r.state != "DIAGNOSED":
        raise FlowError(f"Strategies can be proposed after diagnosis, not in state {r.state}.")
    if c.autonomy == "L0":
        raise FlowError("Autonomy level L0 is read only.")
    p = profile_of(db, r.profile_id)
    hist = relevant_history(db, c, r)
    out = run_proposal(db, p, r.analysis, settings_of(db, c), hist, beliefs(db, c.workspace_id), r.round_number, provider)
    r.proposal = {k: v for k, v in out.items() if k != "strategies"}
    snap = r.analysis["snapshot"]
    r.context_pack = {"snapshot": snap, "history_evaluations": [h["evaluation_id"] for h in hist], "beliefs_version": db.scalar(select(func.max(PolicyVersion.version)).where(PolicyVersion.workspace_id == c.workspace_id)) or 0,
                      "kb": [{"id": k["id"], "title": k["title"]} for k in out["kb_sources"]], "facts": len(out["facts"]), "governance_version": governance(db, c.workspace_id)[1]}
    for old in db.scalars(select(FactRow).where(FactRow.round_id == r.id)):
        db.delete(old)       # facts are derived from the immutable snapshot and rebuilt with the same IDs
    for f in out["facts"]:
        db.add(FactRow(fact_id=f"R{r.round_number}-{f['id']}", campaign_id=c.id, round_id=r.id, metric_id=f["metric_id"], label=f["label"], unit=f["unit"], observed_value=f["observed_value"] if f["observed_value"] is not None else f["value"],
                       baseline_value=f["baseline_value"], change=f["change"], calculation_method=f["calculation_method"], source_data=f"snapshot {snap['sha256'][:12]}" if f["source_data"] == "analysis snapshot" else f["source_data"],
                       observation_window=f["observation_window"], data_version=snap["version"], evidence_type=f["evidence_type"]))
    for s in db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status.in_(["proposed", "blocked"]))):
        s.approval_status = "superseded"
    if not out["ok"]:
        r.error = "The proposal failed validation twice, so nothing can be approved. Regenerate it or add a strategy by hand."
        audit(db, c, "proposal.blocked", "system", r, checks={k: v for k, v in out["validation"]["checks"].items() if v}, attempts=out["meta"]["attempts"])
        db.commit()
        return r
    df = store.load_frame(db, c.id)
    for x in out["strategies"]:
        _add_strategy(db, c, r, p, df, x, "agent")
    r.error = None
    move(db, c, r, "STRATEGY_PROPOSED", "agent", count=len(out["strategies"]), model=out["meta"]["model"])
    move(db, c, r, "PENDING_APPROVAL")
    db.commit()
    return r


def add_strategy(db: Session, c: CampaignV2, r: OptimizationRound, cand: Cand, actor: str = "local-user") -> StrategyRow:
    """A person can add a strategy; it goes through the same checks."""
    if r.state not in ("DIAGNOSED", "PENDING_APPROVAL"):
        raise FlowError(f"A strategy cannot be added in state {r.state}.")
    groups = settings_of(db, c)
    errs = check_candidate(cand, groups)
    if errs:
        raise FlowError("; ".join(errs), 422)
    params = {k: v for k, v in (("pct", cand.pct), ("from", cand.from_group), ("to", cand.to_group)) if v is not None}
    cur, new = describe_action(cand.action_type, cand.target, params, groups)
    trig = next((i["root_metric"] for i in r.analysis["incidents"] if i["key"] == cand.incident), "none")
    s = _add_strategy(db, c, r, profile_of(db, r.profile_id), store.load_frame(db, c.id), dict(action_type=cand.action_type, target=cand.target, params=params, trigger_metric=trig, current_value=cur, proposed_value=new,
                      rationale=cand.rationale, expected_effect=cand.expected_effect, evidence=cand.evidence), "human")
    if r.state == "DIAGNOSED":
        move(db, c, r, "STRATEGY_PROPOSED", actor)
        move(db, c, r, "PENDING_APPROVAL")
    audit(db, c, "strategy.added", actor, r, action=cand.action_type, target=cand.target)
    db.commit()
    return s


def review(db: Session, c: CampaignV2, r: OptimizationRound, s: StrategyRow, approve: bool, reviewer: str, comment: str | None = None) -> StrategyRow:
    if r.state != "PENDING_APPROVAL" or s.approval_status not in ("proposed", "blocked"):
        raise FlowError(f"This strategy cannot be reviewed (round {r.state}, strategy {s.approval_status}).")
    s.policy_result = policy_check(action_of(s), policy_context(db, c, r, action_of(s)), governance(db, c.workspace_id)[0])
    if approve and not s.policy_result["passed"]:
        s.approval_status = "blocked"
        db.add(Approval(strategy_id=s.id, decision="blocked_by_policy", reviewer=reviewer, comment=comment, policy_result=s.policy_result))
        audit(db, c, "strategy.blocked", reviewer, r, strategy_id=s.id, failed=s.policy_result["failed"])
        db.commit()
        raise FlowError("Blocked by policy: " + ", ".join(s.policy_result["failed"]), 409, s.policy_result)
    s.approval_status = "approved" if approve else "rejected"
    db.add(Approval(strategy_id=s.id, decision=s.approval_status, reviewer=reviewer, comment=comment, policy_result=s.policy_result))
    audit(db, c, f"strategy.{s.approval_status}", reviewer, r, strategy_id=s.id, comment=comment)
    if approve:
        move(db, c, r, "APPROVED", reviewer, strategy_id=s.id)
    else:
        db.flush()
        if not db.scalar(select(func.count()).select_from(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status == "proposed")):
            move(db, c, r, "REJECTED", reviewer)
    db.commit()
    return s


def approved_strategy(db: Session, r: OptimizationRound) -> StrategyRow | None:
    return db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status == "approved")).first()


def execute(db: Session, c: CampaignV2, r: OptimizationRound, actor: str = "local-user", start_date: date | None = None) -> ExecutionRecord:
    """Safe to call twice: the idempotency key makes the second call return the first record."""
    s = approved_strategy(db, r)
    key = f"r{r.id}-s{s.id}" if s else ""
    rec = db.scalars(select(ExecutionRecord).where(ExecutionRecord.idempotency_key == key)).first() if s else None
    if rec and rec.status == "running":
        return rec
    if r.state != "APPROVED" or not s:
        raise FlowError(f"Nothing to execute: the round is {r.state} and needs an approved strategy.")
    act = action_of(s)
    pol = policy_check(act, policy_context(db, c, r, act), governance(db, c.workspace_id)[0])   # limits may have changed since approval
    if not pol["passed"]:
        s.policy_result = pol
        audit(db, c, "execution.blocked", actor, r, failed=pol["failed"])
        db.commit()
        raise FlowError("Blocked by policy: " + ", ".join(pol["failed"]), 409, pol)
    conn = store.connection(db, c.id)
    if rec is None:
        rec = ExecutionRecord(round_id=r.id, strategy_id=s.id, idempotency_key=key, environment="simulation" if conn.platform == "mock_dsp" else "manual", status="pending")
        db.add(rec)
    move(db, c, r, "EXECUTING", actor, key=key)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise FlowError("This strategy is already being executed.") from e
    plan = s.evaluation_plan
    if conn.platform != "mock_dsp":
        if not start_date:
            move(db, c, r, "APPROVED")
            rec.status = "failed"
            db.commit()
            raise FlowError("Give the date on which the change was applied.", 422)
        info, n = {"start_date": start_date.isoformat(), "treated_geos": []}, 1
    else:
        dsp = store.open_mock(conn)
        before = copy.deepcopy(dsp.world)
        try:
            info, n = store.with_retry(lambda: dsp.execute_action(str(c.id), {**act, "design": plan["design"]}, key),
                                       on_error=lambda _e: dsp.get_execution_status(str(c.id), key))
        except ConnectorError as e:
            store.save_mock(conn, dsp)
            rec.status, rec.error, rec.attempts = "failed", str(e), rec.attempts + getattr(e, "attempts", 1)
            move(db, c, r, "FAILED", error=str(e))
            r.error = f"Execution failed: {e}"
            db.commit()
            raise FlowError(r.error, 502) from e
        dsp.s.setdefault("truth", {})[key] = sim.true_lift(before, act, plan["design"], plan["total_days"], profile_of(db, r.profile_id).metric(plan["primary_metric"]).formula)
        store.save_mock(conn, dsp)
    rec.status, rec.attempts, rec.error, rec.start_date, rec.result = "running", rec.attempts + n, None, date.fromisoformat(info["start_date"]), {k: info.get(k) for k in ("start_date", "treated_geos", "execution_id")}
    db.add(ExperimentRow(round_id=r.id, strategy_id=s.id, design=plan["design"], plan=plan))
    r.error = None
    move(db, c, r, "OBSERVING", execution=rec.result.get("execution_id"), attempts=n)
    db.commit()
    return rec


def retry(db: Session, c: CampaignV2, r: OptimizationRound, actor: str = "local-user") -> OptimizationRound:
    if r.state != "FAILED":
        raise FlowError("Only a failed round can be retried.")
    move(db, c, r, "APPROVED" if approved_strategy(db, r) else "DATA_READY", actor, reason="retry")
    db.commit()
    return r


def advance(db: Session, c: CampaignV2, days: int, sync: bool = True) -> None:
    """SIMULATION: let time pass, then sync."""
    conn = store.connection(db, c.id)
    dsp = store.open_mock(conn)
    dsp.advance(days)
    store.save_mock(conn, dsp)
    audit(db, c, "simulation.advanced", "simulation", None, days=days)
    db.commit()
    if sync:
        store.sync(db, c, profile_of(db, c.profile_id).fields, "incremental")


def evaluate_round(db: Session, c: CampaignV2, r: OptimizationRound, actor: str = "local-user") -> EvaluationRow:
    if r.state != "OBSERVING":
        raise FlowError(f"There is no running experiment to evaluate (state {r.state}).")
    conn, p = store.connection(db, c.id), profile_of(db, r.profile_id)
    if conn.platform == "mock_dsp":
        job = store.sync(db, c, p.fields, "incremental", "evaluation")
        if job.status == "failed":
            raise FlowError(f"Data sync failed, so nothing was evaluated: {job.error}", 502)
    exp = db.scalars(select(ExperimentRow).where(ExperimentRow.round_id == r.id)).one()
    rec = db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).one()
    move(db, c, r, "EVALUATING", actor)
    db.commit()
    df = store.load_frame(db, c.id, rec.start_date - timedelta(p.windows.baseline_days))
    last = max(df["date"])
    lagged = conn.platform == "mock_dsp" and bool(sim.BUSINESS[p.business_type]["lagged"])
    res = ev.evaluate(df, p, exp.plan, rec.start_date, last, last, (rec.result or {}).get("treated_geos"), sim.LAG if lagged else None)
    snap = snapshot(db, r, "evaluation", df, start=str(rec.start_date), last=str(last))
    db.flush()
    final = (not res["interim"] and res["maturity"] >= 0.95) or res["outcome"] == "GUARDRAIL_VIOLATION"
    e = EvaluationRow(experiment_id=exp.id, round_id=r.id, is_final=final, outcome=res["outcome"], result={**res, "snapshot": {"version": snap.version, "sha256": snap.sha256}})
    db.add(e)
    if final:
        r.outcome, exp.status = res["outcome"], "evaluated"
        audit(db, c, "evaluation.final", "system", r, outcome=res["outcome"], reasons=res["reasons"])
    else:
        move(db, c, r, "OBSERVING", reason="interim look", observed_days=res["observed_days"])
    db.commit()
    return e


def finish(db: Session, c: CampaignV2, r: OptimizationRound, keep: bool, reviewer: str, comment: str | None = None) -> OptimizationRound:
    """Human decision after the final evaluation: keep the change or roll it back, then learn from it."""
    if r.state != "EVALUATING" or not r.outcome:
        raise FlowError("The final evaluation is not ready.")
    if keep and r.outcome in bl.FAILURE:
        raise FlowError(f"A change with outcome {r.outcome} cannot be kept.")
    if keep and r.outcome != "VALIDATED_POSITIVE" and not comment:
        raise FlowError("Keeping an unproven change needs a written reason.", 422)
    s = approved_strategy(db, r)
    rec = db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).one()
    conn = store.connection(db, c.id)
    if conn.platform == "mock_dsp":
        dsp = store.open_mock(conn)
        try:
            store.with_retry(lambda: dsp.finish(rec.idempotency_key, keep))
        except ConnectorError as e:
            store.save_mock(conn, dsp)
            r.error = f"{'Rollout' if keep else 'Rollback'} failed: {e}. The test is still live. Try again."
            audit(db, c, "rollback.failed" if not keep else "rollout.failed", "system", r, error=str(e))
            db.commit()
            raise FlowError(r.error, 502) from e
        store.save_mock(conn, dsp)
    hi = db.scalar(select(func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id))
    rec.status, rec.result = "rolled_out" if keep else "rolled_back", {**(rec.result or {}), "ended_on": str(hi)}
    r.decision, r.note, r.error = "rollout" if keep else "rollback", comment, None
    move(db, c, r, "INCONCLUSIVE" if not bl.counted(r.outcome) else "COMPLETED" if keep else "ROLLED_BACK", reviewer, decision=r.decision, comment=comment)
    _learn(db, c, r, s, conn.environment)
    db.commit()
    return r


def _learn(db: Session, c: CampaignV2, r: OptimizationRound, s: StrategyRow, env: str) -> None:
    e = db.scalars(select(EvaluationRow).where(EvaluationRow.round_id == r.id, EvaluationRow.is_final).order_by(EvaluationRow.id.desc())).first()
    if db.scalar(select(StrategyMemory.id).where(StrategyMemory.evaluation_id == e.id)):
        return
    p, pr = profile_of(db, r.profile_id), e.result["primary"]
    m = StrategyMemory(workspace_id=c.workspace_id, evaluation_id=e.id, campaign_id=c.id, round_id=r.id, round_number=r.round_number, business_type=p.business_type, action_type=s.action_type, trigger_metric=s.trigger_metric or "none",
                       target_entity=s.target_entity, params=s.params or {}, param_bucket=bl.param_bucket(s.action_type, s.params or {}), outcome=e.outcome, counted=bl.counted(e.outcome), lift=pr.get("lift"), ci_low=pr.get("ci_low"),
                       ci_high=pr.get("ci_high"), primary_kpi=p.primary_kpi, method=e.result["method"], evidence_quality=e.result["evidence_quality"], decision=r.decision, environment=env)
    db.add(m)
    db.flush()
    if m.counted:
        v = (db.scalar(select(func.max(PolicyVersion.version)).where(PolicyVersion.workspace_id == c.workspace_id)) or 0) + 1
        db.add(PolicyVersion(workspace_id=c.workspace_id, version=v, trigger_memory_id=m.id, beliefs=beliefs(db, c.workspace_id)))
        audit(db, c, "learning.updated", "system", r, version=v, memory_id=m.id)


def emergency_rollback(db: Session, c: CampaignV2, r: OptimizationRound, reviewer: str, reason: str) -> OptimizationRound:
    """Stop a running test at once. No conclusion is drawn, so nothing is learned."""
    if r.state != "OBSERVING":
        raise FlowError("Only a running test can be stopped.")
    rec, conn = db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).one(), store.connection(db, c.id)
    if conn.platform == "mock_dsp":
        dsp = store.open_mock(conn)
        try:
            store.with_retry(lambda: dsp.rollback_action(str(c.id), rec.idempotency_key))
        except ConnectorError as e:
            store.save_mock(conn, dsp)
            r.error = f"Rollback failed: {e}. Try again."
            audit(db, c, "rollback.failed", "system", r, error=str(e))
            db.commit()
            raise FlowError(r.error, 502) from e
        store.save_mock(conn, dsp)
    hi = db.scalar(select(func.max(PerfRow.date)).where(PerfRow.campaign_id == c.id))
    rec.status, rec.result = "rolled_back", {**(rec.result or {}), "ended_on": str(hi)}
    r.decision, r.note, r.error = "rollback", reason, None
    move(db, c, r, "ROLLED_BACK", reviewer, reason=reason, emergency=True)
    db.commit()
    return r


def close_baseline(db: Session, c: CampaignV2, r: OptimizationRound, actor: str = "local-user") -> OptimizationRound:
    r.decision = "none"
    move(db, c, r, "COMPLETED", actor, reason="No change was made in this round")
    db.commit()
    return r


def cancel(db: Session, c: CampaignV2, r: OptimizationRound, actor: str, reason: str | None = None) -> OptimizationRound:
    move(db, c, r, "CANCELLED", actor, reason=reason)
    db.commit()
    return r


def recover(db: Session) -> int:
    """After a restart no step is running. Put interrupted rounds back to the last safe state."""
    n = 0
    for r in db.scalars(select(OptimizationRound).where(OptimizationRound.state.in_(["ANALYZING", "EXECUTING", "EVALUATING"]))):
        c = db.get(CampaignV2, r.campaign_id)
        if r.state == "ANALYZING":
            move(db, c, r, "DATA_READY", reason="recovered after restart")
        elif r.state == "EVALUATING":
            if r.outcome:
                continue               # waiting for a person, not interrupted
            move(db, c, r, "OBSERVING", reason="recovered after restart")
        else:
            # state and connector store are saved together, so an unfinished call left no change behind; ask the platform anyway
            rec = db.scalars(select(ExecutionRecord).where(ExecutionRecord.round_id == r.id)).first()
            conn = store.connection(db, c.id)
            live = conn.platform == "mock_dsp" and rec and store.open_mock(conn).get_execution_status(str(c.id), rec.idempotency_key)
            if live:
                s = approved_strategy(db, r)
                rec.status, rec.start_date, rec.result = "running", date.fromisoformat(live["start_date"]), {k: live.get(k) for k in ("start_date", "treated_geos", "execution_id")}
                db.add(ExperimentRow(round_id=r.id, strategy_id=s.id, design=s.evaluation_plan["design"], plan=s.evaluation_plan))
                move(db, c, r, "OBSERVING", reason="recovered: the change was already live")
            else:
                move(db, c, r, "APPROVED", reason="recovered: the change was not applied")
        n += 1
    db.commit()
    return n
