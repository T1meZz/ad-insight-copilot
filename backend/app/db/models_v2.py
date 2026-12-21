"""V2 tables. All new: V1 tables are not altered, so upgrading is `init_db()` on the next start."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import TimestampMixin
from app.db.session import Base


def _fk(t: str) -> Any:
    return mapped_column(ForeignKey(t), index=True)


class BusinessProfileRow(TimestampMixin, Base):
    __tablename__ = "business_profiles"
    __table_args__ = (UniqueConstraint("workspace_id", "profile_key", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), default="default", index=True)
    profile_key: Mapped[str] = mapped_column(String(60))
    version: Mapped[int] = mapped_column(Integer)
    is_preset: Mapped[bool] = mapped_column(Boolean, default=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)     # BusinessProfile, including metric definitions


class CampaignV2(TimestampMixin, Base):
    __tablename__ = "v2_campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), default="default", index=True)
    name: Mapped[str] = mapped_column(String(200))
    profile_id: Mapped[int] = _fk("business_profiles.id")
    source: Mapped[str] = mapped_column(String(20))              # simulation | upload
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    reference_start: Mapped[date | None] = mapped_column(Date)   # baseline shared by all rounds
    reference_end: Mapped[date | None] = mapped_column(Date)
    mapping: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # confirmed DataMapping + import report
    autonomy: Mapped[str] = mapped_column(String(2), default="L2")


class DSPConnection(TimestampMixin, Base):
    __tablename__ = "dsp_connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("v2_campaigns.id"), unique=True)
    platform: Mapped[str] = mapped_column(String(40))
    environment: Mapped[str] = mapped_column(String(20))         # simulation | file
    status: Mapped[str] = mapped_column(String(20), default="connected")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sync_interval_minutes: Mapped[int | None] = mapped_column(Integer)   # None = manual only
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    sim_store: Mapped[bytes | None] = mapped_column(LargeBinary)  # SIMULATION state incl. hidden truth; never sent to the agent


class PerfRow(Base):
    __tablename__ = "perf_rows"
    __table_args__ = (UniqueConstraint("campaign_id", "row_key"), Index("ix_perf_campaign_date", "campaign_id", "date"))
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("v2_campaigns.id"))
    row_key: Mapped[str] = mapped_column(String(255))
    date: Mapped[date] = mapped_column(Date)
    dims: Mapped[dict[str, Any]] = mapped_column(JSON)
    values: Mapped[dict[str, Any]] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class SyncJob(TimestampMixin, Base):
    __tablename__ = "sync_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = _fk("v2_campaigns.id")
    mode: Mapped[str] = mapped_column(String(20))                # incremental | backfill | reconcile
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    status: Mapped[str] = mapped_column(String(20))
    since: Mapped[date | None] = mapped_column(Date)
    until: Mapped[date | None] = mapped_column(Date)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)


class CampaignSnapshot(TimestampMixin, Base):
    """Frozen input of one analysis. Never updated: a correction is a new version."""
    __tablename__ = "campaign_snapshots"
    __table_args__ = (UniqueConstraint("round_id", "kind", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    kind: Mapped[str] = mapped_column(String(20))                # analysis | evaluation
    version: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(Integer)
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON)


class OptimizationRound(TimestampMixin, Base):
    __tablename__ = "optimization_rounds"
    __table_args__ = (UniqueConstraint("campaign_id", "round_number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("v2_campaigns.id"), index=True)
    round_number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20), default="optimization")   # baseline | optimization
    state: Mapped[str] = mapped_column(String(20), default="CREATED")
    profile_id: Mapped[int] = mapped_column(ForeignKey("business_profiles.id"))  # version in force for this round
    observation_start: Mapped[date | None] = mapped_column(Date)
    observation_end: Mapped[date | None] = mapped_column(Date)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    context_pack: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    proposal: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    outcome: Mapped[str | None] = mapped_column(String(30))
    decision: Mapped[str | None] = mapped_column(String(20))     # rollout | rollback | none
    note: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    key: Mapped[str] = mapped_column(String(20))
    root_metric: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(10))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)


class FactRow(TimestampMixin, Base):
    __tablename__ = "facts"
    id: Mapped[int] = mapped_column(primary_key=True)
    fact_id: Mapped[str] = mapped_column(String(40), index=True)  # R{round row id}-v{snapshot}-F{n}
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    metric_id: Mapped[str | None] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str] = mapped_column(String(20))
    observed_value: Mapped[float | None] = mapped_column(Float)
    baseline_value: Mapped[float | None] = mapped_column(Float)
    change: Mapped[float | None] = mapped_column(Float)
    calculation_method: Mapped[str] = mapped_column(String(200))
    source_data: Mapped[str] = mapped_column(String(100))
    observation_window: Mapped[str] = mapped_column(String(60))
    data_version: Mapped[int] = mapped_column(Integer)
    evidence_type: Mapped[str] = mapped_column(String(40))


class StrategyRow(TimestampMixin, Base):
    __tablename__ = "strategies"
    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = _fk("v2_campaigns.id")
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    origin: Mapped[str] = mapped_column(String(10), default="agent")    # agent | human
    action_type: Mapped[str] = mapped_column(String(40))
    target_entity: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    trigger_metric: Mapped[str | None] = mapped_column(String(60))
    current_value: Mapped[str | None] = mapped_column(String(200))
    proposed_value: Mapped[str | None] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(Text)
    expected_effect: Mapped[str] = mapped_column(Text)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    risk_level: Mapped[str] = mapped_column(String(10))
    required_permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    approval_status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | approved | rejected | blocked | superseded
    evaluation_plan: Mapped[dict[str, Any]] = mapped_column(JSON)
    rollback_plan: Mapped[str] = mapped_column(Text)
    policy_result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ranking: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Approval(TimestampMixin, Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = _fk("strategies.id")
    decision: Mapped[str] = mapped_column(String(20))
    reviewer: Mapped[str] = mapped_column(String(80))
    comment: Mapped[str | None] = mapped_column(Text)
    policy_result: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class ExecutionRecord(TimestampMixin, Base):
    __tablename__ = "execution_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    strategy_id: Mapped[int] = _fk("strategies.id")
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    environment: Mapped[str] = mapped_column(String(20))         # simulation | manual
    status: Mapped[str] = mapped_column(String(20))              # pending | running | failed | rolled_out | rolled_back
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    start_date: Mapped[date | None] = mapped_column(Date)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)


class ExperimentRow(TimestampMixin, Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    strategy_id: Mapped[int] = _fk("strategies.id")
    design: Mapped[str] = mapped_column(String(20))              # ab | geo | observational
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)           # frozen before launch
    status: Mapped[str] = mapped_column(String(20), default="running")


class EvaluationRow(TimestampMixin, Base):
    __tablename__ = "evaluation_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    experiment_id: Mapped[int] = _fk("experiments.id")
    round_id: Mapped[int] = _fk("optimization_rounds.id")
    is_final: Mapped[bool] = mapped_column(Boolean, default=False)
    outcome: Mapped[str] = mapped_column(String(30))
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class StrategyMemory(TimestampMixin, Base):
    __tablename__ = "strategy_memory"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), index=True)
    evaluation_id: Mapped[int] = mapped_column(ForeignKey("evaluation_results.id"), unique=True)  # one result counts once
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    round_id: Mapped[int] = mapped_column(Integer)
    round_number: Mapped[int] = mapped_column(Integer)
    business_type: Mapped[str] = mapped_column(String(40))
    action_type: Mapped[str] = mapped_column(String(40))
    trigger_metric: Mapped[str | None] = mapped_column(String(60))
    target_entity: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict[str, Any]] = mapped_column(JSON)
    param_bucket: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(30))
    counted: Mapped[bool] = mapped_column(Boolean)
    lift: Mapped[float | None] = mapped_column(Float)
    ci_low: Mapped[float | None] = mapped_column(Float)
    ci_high: Mapped[float | None] = mapped_column(Float)
    primary_kpi: Mapped[str] = mapped_column(String(60))
    method: Mapped[str] = mapped_column(String(20))
    evidence_quality: Mapped[str] = mapped_column(String(10))
    decision: Mapped[str] = mapped_column(String(20))
    environment: Mapped[str] = mapped_column(String(20))


class PolicyVersion(TimestampMixin, Base):
    """Belief snapshot after each counted result, so any past ranking can be explained."""
    __tablename__ = "policy_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    trigger_memory_id: Mapped[int | None] = mapped_column(Integer)
    beliefs: Mapped[list[dict[str, Any]]] = mapped_column(JSON)


class GovernanceConfig(TimestampMixin, Base):
    __tablename__ = "governance_configs"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    changed_by: Mapped[str] = mapped_column(String(80))


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(60), index=True)
    campaign_id: Mapped[int | None] = mapped_column(Integer, index=True)
    round_id: Mapped[int | None] = mapped_column(Integer, index=True)
    actor: Mapped[str] = mapped_column(String(80))
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class BenchmarkRun(TimestampMixin, Base):
    __tablename__ = "benchmark_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    system: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(30))                # diagnosis | multi_round
    source: Mapped[str] = mapped_column(String(20))              # executed | imported
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON)
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
