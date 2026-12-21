"""One-click demos. The operator's choices are scripted; every outcome comes from the simulator and the evaluation engine."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models_v2 import CampaignV2, StrategyRow
from app.learning import beliefs as bl
from app.rounds import service as sv
from app.rounds.strategy import Cand

OPERATOR = "demo-operator"
DEMOS: dict[str, dict[str, Any]] = {
    "ecommerce": {"name": "Demo: Home goods store", "issue": ("add_to_cart", "mobile", 0.6), "seed": 7, "fatigue_scale": 0.3,
                  "script": [("landing_page_fix", {}), ("audience_expand", {"target": "Prospecting Mobile", "pct": 0.25}), ("budget_reallocate", {"pct": 0.2}), ("creative_refresh", {"target": "campaign"})]},
    "app_acquisition": {"name": "Demo: Puzzle game", "issue": ("installs", "mobile", 0.65), "seed": 11, "fatigue_scale": 0.15, "script": [("landing_page_fix", {})]},
    "lead_generation": {"name": "Demo: Software trials", "issue": ("leads", "desktop", 0.6), "seed": 13, "fatigue_scale": 0.15, "script": [("landing_page_fix", {})]},
    "brand_awareness": {"name": "Demo: Drink launch", "issue": None, "seed": 17, "fatigue_scale": 3.0, "script": [("creative_refresh", {"target": "campaign"})]},
}


def _pick(db: Session, c: CampaignV2, r: Any, action: str, args: dict[str, Any]) -> StrategyRow:
    """Use the agent's own proposal when it made one; otherwise the operator adds the scripted strategy."""
    for s in db.scalars(select(StrategyRow).where(StrategyRow.round_id == r.id, StrategyRow.approval_status == "proposed")):
        if s.action_type == action:
            return s
    a = dict(args)
    if action == "budget_reallocate":
        higher = sv.profile_of(db, r.profile_id).metric(r.analysis["primary_kpi"]).direction_of_improvement == "higher"
        g = sorted([x for x in r.analysis["ad_groups"] if x["kpi"] is not None], key=lambda x: x["kpi"], reverse=not higher)
        a.update(target="campaign", from_group=g[0]["ad_group"], to_group=g[-1]["ad_group"])
    return sv.add_strategy(db, c, r, Cand(action_type=action, incident="none", rationale="Added by the demo operator to show how a person can add a strategy.", evidence=[], expected_effect="Unknown. The experiment decides.", **a), OPERATOR)


def create(db: Session, ws: str, key: str, max_rounds: int | None = None) -> CampaignV2:
    d = DEMOS[key]
    issues = [dict(zip(("field", "device", "mult"), d["issue"]), day=14)] if d["issue"] else []   # brand: only fast creative fatigue
    c = sv.create_simulated(db, ws, d["name"], key, d["seed"], 28, issues, is_demo=True, actor=OPERATOR, fatigue_scale=d["fatigue_scale"])
    p = sv.profile_of(db, c.profile_id)

    def observe() -> None:
        r = sv.create_round(db, c, "baseline", OPERATOR)
        sv.analyze_round(db, c, r, OPERATOR)
        sv.close_baseline(db, c, r, OPERATOR)

    observe()
    for action, args in d["script"][:max_rounds]:
        r = sv.create_round(db, c, actor=OPERATOR)
        sv.analyze_round(db, c, r, OPERATOR)
        sv.propose_round(db, c, r, actor=OPERATOR)
        s = _pick(db, c, r, action, args)
        sv.review(db, c, r, s, True, OPERATOR, "Scripted demo choice")
        sv.execute(db, c, r, OPERATOR)
        sv.advance(db, c, p.windows.learning_days + p.windows.observation_days)
        e = sv.evaluate_round(db, c, r, OPERATOR)
        sv.finish(db, c, r, e.outcome in bl.SUCCESS, OPERATOR, "Follows the evaluation result")
        sv.advance(db, c, p.windows.observation_days)
    observe()          # closing check: where the KPI stands after the last decision
    return c
