"""Connector access and data sync: retry with backoff, late-conversion re-pull, upsert, reconciliation."""
from __future__ import annotations

import gzip
import json
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypeVar

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models_v2 import CampaignV2, DSPConnection, PerfRow, SyncJob
from app.dsp.connectors import ConnectorError, MockDSP

T = TypeVar("T")
MAX_ATTEMPTS = 4
REPULL_DAYS = 5          # conversion delay is at most 3 days
DIMS = ("ad_group", "device", "audience", "geo", "arm", "channel", "creative")
KEY_DIMS = ("ad_group", "device", "audience", "geo", "arm", "channel", "creative")


def pack(obj: Any) -> bytes:
    return gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), 3)


def unpack(b: bytes) -> Any:
    return json.loads(gzip.decompress(b))


def connection(db: Session, campaign_id: int) -> DSPConnection:
    return db.scalars(select(DSPConnection).where(DSPConnection.campaign_id == campaign_id)).one()


def open_mock(conn: DSPConnection) -> MockDSP:
    if conn.platform != "mock_dsp" or not conn.sim_store:
        raise ConnectorError("This campaign has no simulated connection.")
    return MockDSP(unpack(conn.sim_store))


def save_mock(conn: DSPConnection, dsp: MockDSP) -> None:
    conn.sim_store = pack(dsp.s)


def with_retry(fn: Callable[[], T], on_error: Callable[[ConnectorError], T | None] | None = None) -> tuple[T, int]:
    """Retries only errors that can succeed later. `on_error` may resolve an unknown outcome (e.g. a timeout after commit)."""
    delay = get_settings().connector_backoff_s
    for n in range(1, MAX_ATTEMPTS + 1):
        try:
            return fn(), n
        except ConnectorError as e:
            found = on_error(e) if on_error and e.retryable else None
            if found is not None:
                return found, n
            if not e.retryable or n == MAX_ATTEMPTS:
                e.attempts = n  # type: ignore[attr-defined]
                raise
            time.sleep(delay * 2 ** (n - 1))
    raise AssertionError("unreachable")


def upsert(db: Session, campaign_id: int, rows: list[dict[str, Any]], fields: list[str]) -> dict[str, int]:
    """Late data revises a row and raises its revision. The same data twice changes nothing."""
    if not rows:
        return {"inserted": 0, "updated": 0, "unchanged": 0}
    lo, hi = min(r["date"] for r in rows), max(r["date"] for r in rows)
    old = {r.row_key: r for r in db.scalars(select(PerfRow).where(PerfRow.campaign_id == campaign_id, PerfRow.date >= date.fromisoformat(lo), PerfRow.date <= date.fromisoformat(hi)))}
    n = {"inserted": 0, "updated": 0, "unchanged": 0}
    for r in rows:
        dims = {d: r[d] for d in DIMS if r.get(d) is not None}
        vals = {f: r[f] for f in (*fields, "users") if r.get(f) is not None}
        k = "|".join([r["date"], *(str(dims.get(d, "")) for d in KEY_DIMS)])
        o = old.get(k)
        if o is None:
            old[k] = o = PerfRow(campaign_id=campaign_id, row_key=k, date=date.fromisoformat(r["date"]), dims=dims, values=vals)
            db.add(o)
            n["inserted"] += 1
        elif o.values != vals:
            o.values, o.revision = vals, (o.revision or 1) + 1
            n["updated"] += 1
        else:
            n["unchanged"] += 1
    return n


def load_frame(db: Session, campaign_id: int, since: date | None = None) -> pd.DataFrame:
    q = select(PerfRow.date, PerfRow.dims, PerfRow.values).where(PerfRow.campaign_id == campaign_id)
    if since:
        q = q.where(PerfRow.date >= since)
    return pd.DataFrame([{"date": d, **a, **b} for d, a, b in db.execute(q.order_by(PerfRow.date, PerfRow.row_key))])


def sync(db: Session, campaign: CampaignV2, fields: list[str], mode: str = "incremental", trigger: str = "manual") -> SyncJob:
    conn = connection(db, campaign.id)
    job = SyncJob(campaign_id=campaign.id, mode=mode, trigger=trigger, status="running")
    db.add(job)
    db.flush()
    now = datetime.now(timezone.utc)
    try:
        dsp = open_mock(conn)
        end = dsp.today - timedelta(1)
        last = db.scalar(select(PerfRow.date).where(PerfRow.campaign_id == campaign.id).order_by(PerfRow.date.desc()).limit(1))
        since = last - timedelta(REPULL_DAYS - 1) if mode == "incremental" and last else date.fromisoformat(dsp.world["start"])
        job.since, job.until = since, end
        rows, job.attempts = with_retry(lambda: dsp.get_performance_metrics(str(campaign.id), since, end))
        if mode == "reconcile":
            have = load_frame(db, campaign.id)
            src = pd.DataFrame(rows)
            diff = {f: {"platform": float(src[f].sum()), "stored": float(have[f].sum()) if f in have else 0.0} for f in fields if f in src}
            job.result = {"platform_rows": len(src), "stored_rows": len(have), "totals": diff,
                          "matched": len(src) == len(have) and all(abs(v["platform"] - v["stored"]) <= max(0.01, 1e-6 * abs(v["platform"])) for v in diff.values())}
        else:
            job.result = upsert(db, campaign.id, rows, fields)
        save_mock(conn, dsp)
        job.status, conn.status, conn.consecutive_failures, conn.last_sync_at = "succeeded", "connected", 0, now
    except ConnectorError as e:
        job.status, job.error, job.attempts = "failed", str(e), getattr(e, "attempts", 1)
        conn.consecutive_failures += 1
        conn.status = "degraded"
        if "dsp" in locals():
            save_mock(conn, dsp)       # the simulated failure queue has advanced
    conn.next_sync_at = now + timedelta(minutes=conn.sync_interval_minutes) if conn.sync_interval_minutes else None
    db.commit()
    return job
