"""Policy engine. Every rule reports pass/fail with a reason; one failure blocks execution."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Autonomy = Literal["L0", "L1", "L2", "L3"]
AUTONOMY = {"L0": "Read only", "L1": "Recommend only", "L2": "Execute after human approval", "L3": "Automatic within policy (simulation only)"}


class PolicyConfig(BaseModel):
    """Demo configuration. These limits are illustrative, not industry standards."""
    label: str = "Demo configuration"
    emergency_stop: bool = False
    max_daily_budget: float = Field(default=20000, gt=0)
    max_change_per_action: float = Field(default=0.30, gt=0, le=1)
    max_cumulative_change: float = Field(default=0.50, gt=0, le=2)
    cumulative_window_days: int = Field(default=60, ge=1)
    max_audience_expansion: float = Field(default=0.50, gt=0, le=1)
    bid_min: float = 0.5
    bid_max: float = 2.0
    min_observation_days: int = Field(default=7, ge=1)
    cooldown_days: int = Field(default=3, ge=0)
    max_actions_per_day: int = Field(default=1, ge=1)
    circuit_breaker_failures: int = Field(default=2, ge=1)   # consecutive harmful results or failed executions
    block_repeat_of_failed: bool = True


class PolicyContext(BaseModel):
    environment: str                       # simulation | file | live
    can_write: bool
    can_rollback: bool
    autonomy: Autonomy = "L2"
    budgets: dict[str, float] = {}
    bids: dict[str, float] = {}
    groups: list[dict[str, Any]] = []
    observed_days: int = 0
    days_since_last_change: int | None = None
    actions_today: int = 0
    experiment_running: bool = False
    past_budget_changes: list[float] = []  # kept changes in the cumulative window
    consecutive_failures: int = 0
    duplicate: bool = False
    failed_before: bool = False
    connector_errors: list[str] = []
    manual: bool = False                   # a person applies the change outside the app


def risk_level(action_type: str, params: dict[str, Any]) -> str:
    p = abs(params.get("pct") or 0)
    if action_type in ("budget_change", "budget_reallocate", "bid_adjust", "audience_expand"):
        return "high" if p > 0.25 else "medium"
    return "medium" if action_type == "pause_ad_group" else "low"


def check(action: dict[str, Any], ctx: PolicyContext, cfg: PolicyConfig) -> dict[str, Any]:
    k, v = action["action_type"], action.get("params") or {}
    pct = abs(v.get("pct") or 0)
    out: list[dict[str, Any]] = []

    def rule(name: str, ok: bool, detail: str) -> None:
        out.append({"rule": name, "passed": bool(ok), "detail": detail})

    rule("Emergency stop", not cfg.emergency_stop, "Off" if not cfg.emergency_stop else "All execution is stopped")
    rule("Write permission", ctx.manual or (ctx.can_write and ctx.environment == "simulation"),
         "A person applies this change outside the app; nothing is sent to a platform" if ctx.manual else f"Environment: {ctx.environment}. Writes are allowed only in the simulation.")
    rule("Autonomy level", ctx.autonomy in ("L2", "L3"), f"{ctx.autonomy}: {AUTONOMY[ctx.autonomy]}")
    rule("Circuit breaker", ctx.consecutive_failures < cfg.circuit_breaker_failures, f"{ctx.consecutive_failures} consecutive failures, limit {cfg.circuit_breaker_failures}")
    rule("Rollback available", ctx.can_rollback, "The connector can restore the previous settings" if ctx.can_rollback else "No rollback support")
    rule("One change at a time", not ctx.experiment_running, "No experiment is running" if not ctx.experiment_running else "Another experiment is still running")
    rule("Minimum observation window", ctx.observed_days >= cfg.min_observation_days, f"{ctx.observed_days} days observed, {cfg.min_observation_days} required")
    ds = ctx.days_since_last_change
    rule("Cooldown and learning period", ds is None or ds >= cfg.cooldown_days, "No earlier change" if ds is None else f"{ds} days since the last change, {cfg.cooldown_days} required")
    rule("Actions per day", ctx.actions_today < cfg.max_actions_per_day, f"{ctx.actions_today} today, limit {cfg.max_actions_per_day}")
    rule("Duplicate action", not ctx.duplicate, "Not executed before in this round" if not ctx.duplicate else "Already executed")
    rule("Valid for this platform", not ctx.connector_errors, "; ".join(ctx.connector_errors) or "Accepted by the connector")
    if cfg.block_repeat_of_failed:
        rule("Repeat of a failed strategy", not ctx.failed_before, "No matching failure on this campaign" if not ctx.failed_before else "The same change already failed validation on this campaign")
    if k in ("budget_change", "budget_reallocate", "bid_adjust"):
        rule("Change per action", pct <= cfg.max_change_per_action + 1e-9, f"{pct:.0%}, limit {cfg.max_change_per_action:.0%}")
    if k == "budget_change":
        tgt = action["target"]
        hit = {g["name"] for g in ctx.groups if tgt in ("campaign", g["name"], g.get("device"), g.get("audience"))}
        after = sum(b * (1 + (v.get("pct") or 0) if n in hit else 1) for n, b in ctx.budgets.items())
        rule("Daily budget", after <= cfg.max_daily_budget, f"${after:,.0f} after the change, limit ${cfg.max_daily_budget:,.0f}")
    if k in ("budget_change", "budget_reallocate"):
        cum = sum(abs(x) for x in ctx.past_budget_changes) + pct
        rule("Cumulative budget change", cum <= cfg.max_cumulative_change + 1e-9, f"{cum:.0%} within {cfg.cumulative_window_days} days, limit {cfg.max_cumulative_change:.0%}")
    if k == "bid_adjust":
        new = [b * (1 + (v.get("pct") or 0)) for b in ctx.bids.values()] or [1.0]
        rule("Bid limits", all(cfg.bid_min <= b <= cfg.bid_max for b in new), f"New bid multipliers {min(new):.2f} to {max(new):.2f}, allowed {cfg.bid_min} to {cfg.bid_max}")
    if k == "audience_expand":
        rule("Audience expansion", pct <= cfg.max_audience_expansion, f"{pct:.0%}, limit {cfg.max_audience_expansion:.0%}")
    risk = risk_level(k, v)
    passed = all(r["passed"] for r in out)
    return {"passed": passed, "rules": out, "failed": [r["rule"] for r in out if not r["passed"]], "risk_level": risk, "policy_label": cfg.label,
            "auto_approvable": passed and ctx.autonomy == "L3" and ctx.environment == "simulation" and risk == "low"}
