"""One connector interface, several platforms. Capabilities are declared, never assumed."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, timedelta
from typing import Any

from app.dsp import simulator as sim


class ConnectorError(Exception):
    retryable = False


class RateLimited(ConnectorError):
    retryable = True


class ApiTimeout(ConnectorError):
    """The outcome is unknown: the request may or may not have been applied."""
    retryable = True


class ApiUnavailable(ConnectorError):
    retryable = True


class NotSupported(ConnectorError):
    pass


class Connector(ABC):
    platform: str
    environment: str  # simulation | live

    @abstractmethod
    def get_capabilities(self) -> dict[str, Any]: ...
    @abstractmethod
    def authenticate(self) -> bool: ...
    @abstractmethod
    def get_campaigns(self) -> list[dict[str, Any]]: ...
    @abstractmethod
    def get_campaign_details(self, campaign_id: str) -> dict[str, Any]: ...
    @abstractmethod
    def get_performance_metrics(self, campaign_id: str, since: date, until: date) -> list[dict[str, Any]]: ...
    @abstractmethod
    def get_ad_groups(self, campaign_id: str) -> list[dict[str, Any]]: ...
    @abstractmethod
    def get_creative_performance(self, campaign_id: str) -> list[dict[str, Any]]: ...
    @abstractmethod
    def get_budget(self, campaign_id: str) -> dict[str, float]: ...
    @abstractmethod
    def get_bid_settings(self, campaign_id: str) -> dict[str, float]: ...
    @abstractmethod
    def validate_action(self, campaign_id: str, action: dict[str, Any]) -> list[str]: ...
    @abstractmethod
    def execute_action(self, campaign_id: str, action: dict[str, Any], idempotency_key: str) -> dict[str, Any]: ...
    @abstractmethod
    def get_execution_status(self, campaign_id: str, idempotency_key: str) -> dict[str, Any] | None: ...
    @abstractmethod
    def rollback_action(self, campaign_id: str, idempotency_key: str) -> dict[str, Any]: ...


class MockDSP(Connector):
    """SIMULATION. `store` holds the world, delivered rows, executions and a queue of failures to inject."""
    platform, environment = "mock_dsp", "simulation"

    def __init__(self, store: dict[str, Any]):
        self.s = store

    @staticmethod
    def new_store(world: dict[str, Any], name: str, campaign_id: str) -> dict[str, Any]:
        return {"campaign_id": campaign_id, "name": name, "world": world, "rows": [], "executions": {}, "fail_next": []}

    def _call(self) -> str | None:
        """Injected failures, in order: rate_limit, timeout, unavailable, timeout_after_commit, rollback_failure."""
        if not self.s["fail_next"]:
            return None
        k = self.s["fail_next"][0]
        if k in ("timeout_after_commit", "rollback_failure"):
            return k
        self.s["fail_next"].pop(0)
        raise {"rate_limit": RateLimited("429: rate limit"), "timeout": ApiTimeout("Request timed out"), "unavailable": ApiUnavailable("503: unavailable")}[k]

    @property
    def world(self) -> dict[str, Any]:
        return self.s["world"]

    @property
    def today(self) -> date:
        """The platform reports complete days up to yesterday."""
        return date.fromisoformat(self.world["start"]) + timedelta(self.world["day"])

    def authenticate(self) -> bool:
        return True

    def get_capabilities(self) -> dict[str, Any]:
        return {"read": True, "write": True, "actions": sim.ACTIONS, "rollback": [a for a in sim.ACTIONS], "experiments": ["ab", "geo"], "min_budget": 50.0}

    def get_campaigns(self) -> list[dict[str, Any]]:
        self._call()
        return [{"id": self.s["campaign_id"], "name": self.s["name"], "status": "active"}]

    def get_campaign_details(self, campaign_id: str) -> dict[str, Any]:
        self._call()
        return {"id": campaign_id, "name": self.s["name"], "business_type": self.world["business_type"], "today": self.today.isoformat(),
                "ad_groups": self.get_ad_groups(campaign_id), "experiment_running": bool(self.world["experiment"])}

    def get_ad_groups(self, campaign_id: str) -> list[dict[str, Any]]:
        return [{"name": g["name"], "device": g["device"], "audience": g["audience"], "daily_budget": round(g["budget"], 2), "bid": round(g["bid"], 3),
                 "status": "paused" if g["paused"] else "active", "creative_age_days": g["creative_age"]} for g in self.world["groups"]]

    def get_creative_performance(self, campaign_id: str) -> list[dict[str, Any]]:
        return [{"ad_group": g["name"], "creative_age_days": g["creative_age"]} for g in self.world["groups"]]

    def get_budget(self, campaign_id: str) -> dict[str, float]:
        return {g["name"]: round(g["budget"], 2) for g in self.world["groups"]}

    def get_bid_settings(self, campaign_id: str) -> dict[str, float]:
        return {g["name"]: round(g["bid"], 3) for g in self.world["groups"]}

    def get_performance_metrics(self, campaign_id: str, since: date, until: date) -> list[dict[str, Any]]:
        self._call()
        as_of = self.today - timedelta(1)
        return [sim.reported(r, as_of) for r in self.s["rows"] if since.isoformat() <= r["date"] <= until.isoformat()]

    def validate_action(self, campaign_id: str, action: dict[str, Any]) -> list[str]:
        errs, names = [], [g["name"] for g in self.world["groups"]]
        k, v = action.get("action_type"), action.get("params", {})
        if k not in sim.ACTIONS:
            return [f"Unsupported action '{k}'."]
        ok = {"campaign", *names, *(g["device"] for g in self.world["groups"]), *(g["audience"] for g in self.world["groups"])}
        if action.get("target") not in ok:
            errs.append(f"Unknown target '{action.get('target')}'.")
        if k == "budget_reallocate" and (v.get("from") not in names or v.get("to") not in names or v.get("from") == v.get("to")):
            errs.append("Reallocation needs two different existing ad groups.")
        if k in ("budget_change", "budget_reallocate", "bid_adjust", "audience_expand"):
            p = v.get("pct")
            if not isinstance(p, (int, float)) or not -0.9 <= p <= 3 or p == 0:
                errs.append("pct must be a non-zero number between -0.9 and 3.")
        if self.world["experiment"]:
            errs.append("An experiment is already running on this campaign.")
        return errs

    def execute_action(self, campaign_id: str, action: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        done = self.s["executions"].get(idempotency_key)
        if done:
            return {**done, "duplicate": True}
        mode = self._call()
        errs = self.validate_action(campaign_id, action)
        if errs:
            raise ConnectorError("; ".join(errs))
        info = sim.start_experiment(self.world, dict(action, params=dict(action.get("params", {}))), action.get("design", "ab"))
        rec = {"execution_id": f"sim-{len(self.s['executions']) + 1}", "status": "running", **info}
        self.s["executions"][idempotency_key] = rec
        if mode == "timeout_after_commit":
            self.s["fail_next"].pop(0)
            raise ApiTimeout("Request timed out after the change was applied")
        return rec

    def get_execution_status(self, campaign_id: str, idempotency_key: str) -> dict[str, Any] | None:
        return self.s["executions"].get(idempotency_key)

    def finish(self, idempotency_key: str, keep: bool) -> dict[str, Any]:
        """End the test: keep the change for everyone, or restore the previous settings."""
        rec = self.s["executions"].get(idempotency_key)
        if not rec:
            raise ConnectorError("Unknown execution.")
        if rec["status"] != "running":
            return rec
        if not keep and self._call() == "rollback_failure":
            self.s["fail_next"].pop(0)
            raise ApiUnavailable("Rollback failed on the platform")
        sim.end_experiment(self.world, keep)
        rec["status"] = "rolled_out" if keep else "rolled_back"
        return rec

    def rollback_action(self, campaign_id: str, idempotency_key: str) -> dict[str, Any]:
        return self.finish(idempotency_key, keep=False)

    def advance(self, days: int) -> None:
        """Simulation only: let time pass."""
        for _ in range(days):
            self.s["rows"].extend(sim.step(self.world))


PLANNED = {"dv360": "Google Display & Video 360", "the_trade_desk": "The Trade Desk", "amazon_dsp": "Amazon DSP", "tiktok_ads": "TikTok Ads (ad manager, not a DSP)", "meta_ads": "Meta Ads (ad manager, not a DSP)"}


def catalogue() -> list[dict[str, Any]]:
    return [{"platform": "mock_dsp", "name": "Mock DSP", "environment": "simulation", "status": "implemented", "read": True, "write": True}] + [
        {"platform": k, "name": v, "environment": "live", "status": "planned", "read": False, "write": False} for k, v in PLANNED.items()]
