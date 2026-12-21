"""Opt-in periodic data sync (read only) inside the API process. Off unless SYNC_SCHEDULER_ENABLED=true."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

log = logging.getLogger("uvicorn.error")


def next_run(minutes: int | None) -> datetime | None:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes) if minutes else None


def run_due() -> int:
    from app.db.models_v2 import CampaignV2, DSPConnection
    from app.db.session import SessionLocal
    from app.dsp.store import sync
    from app.rounds.service import profile_of

    n = 0
    with SessionLocal() as db:
        for conn in db.scalars(select(DSPConnection).where(DSPConnection.next_sync_at.is_not(None), DSPConnection.platform == "mock_dsp")).all():
            due = conn.next_sync_at.replace(tzinfo=timezone.utc) if conn.next_sync_at.tzinfo is None else conn.next_sync_at
            if due <= datetime.now(timezone.utc):
                c = db.get(CampaignV2, conn.campaign_id)
                sync(db, c, profile_of(db, c.profile_id).fields, "incremental", "scheduled")
                n += 1
    return n


def start(stop: threading.Event, every_s: float = 30) -> threading.Thread:
    def loop() -> None:
        while not stop.wait(every_s):
            try:
                run_due()
            except Exception as e:  # noqa: BLE001 - one bad pass must not end the scheduler
                log.warning("Scheduled sync failed: %s", e)

    t = threading.Thread(target=loop, name="sync-scheduler", daemon=True)
    t.start()
    return t
