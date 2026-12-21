from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import logging
import threading

from app import public_demo
from app.api import anomalies, datasets, evaluation, insights, kb, llm, metrics, reports, system, v2
from app.config import get_settings
from app.db.session import init_db
from app.dsp import scheduler


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    _sync_knowledge_base()
    _fail_stale_eval_runs()
    _start_v2()
    stop = threading.Event()
    if get_settings().sync_scheduler_enabled:
        scheduler.start(stop)
    yield
    stop.set()


def _start_v2() -> None:
    from app.db.session import SessionLocal
    from app.rounds import service

    with SessionLocal() as db:
        service.ensure_presets(db)
        service.recover(db)


def _fail_stale_eval_runs() -> None:
    """A run left 'running' by a previous process will never finish; mark it failed so new runs can start."""
    from sqlalchemy import update

    from app.db.models import EvalRun
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        db.execute(update(EvalRun).where(EvalRun.status == "running").values(status="failed", summary={"error": "Interrupted: the server restarted during the run."}))
        db.commit()


def _sync_knowledge_base() -> None:
    """Index built-in KB documents. On the first run with local embeddings this downloads
    the model (~80 MB). Failure is logged, not fatal: the rest of the app keeps working."""
    from app.ai import rag
    from app.db.session import SessionLocal

    try:
        with SessionLocal() as db:
            stats = rag.sync_builtin(db)
        logging.getLogger("uvicorn.error").info("Knowledge base sync: %s", stats)
    except Exception as e:  # noqa: BLE001
        logging.getLogger("uvicorn.error").warning("Knowledge base sync skipped: %s", e)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-powered Advertising Insight & Sales Enablement Assistant. "
        "All business metrics are computed deterministically in Python.",
        lifespan=lifespan,
        docs_url=None if settings.public_demo else "/docs", redoc_url=None if settings.public_demo else "/redoc",
        openapi_url=None if settings.public_demo else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system.router, prefix="/api")
    app.include_router(datasets.router, prefix="/api")
    app.include_router(metrics.router, prefix="/api")
    app.include_router(anomalies.router, prefix="/api")
    app.include_router(kb.router, prefix="/api")
    app.include_router(llm.router, prefix="/api")
    app.include_router(insights.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    app.include_router(evaluation.router, prefix="/api")
    app.include_router(v2.router, prefix="/api")
    v2.install_error_handlers(app)
    app.include_router(public_demo.router, prefix="/api")
    if settings.frontend_dist:
        public_demo.serve_frontend(app, settings.frontend_dist)
    if settings.public_demo:
        app.add_middleware(public_demo.SandboxMiddleware, sandboxes=public_demo.Sandboxes(settings))
    return app


app = create_app()
