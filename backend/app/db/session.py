from collections.abc import Generator
from contextvars import ContextVar
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


engine = _make_engine(get_settings().database_url)
_default = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
# Set per request by the public demo, so each visitor works on a private copy. Unset everywhere else.
session_scope: ContextVar[sessionmaker | None] = ContextVar("session_scope", default=None)


def SessionLocal() -> Session:  # noqa: N802 - keeps the name used across the app
    return (session_scope.get() or _default)()


def init_db(bind: Engine | None = None) -> None:
    from app.db import models, models_v2  # noqa: F401  (register tables)

    eng = bind or engine
    Base.metadata.create_all(bind=eng)
    _add_missing_nullable_columns(eng)


def _add_missing_nullable_columns(eng: Engine) -> None:
    """Tiny additive migration: create_all() never alters existing tables, so add any new
    *nullable* columns to databases created by an earlier version. Nothing is dropped or changed."""
    from sqlalchemy import inspect

    insp = inspect(eng)
    with eng.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in existing and col.nullable:
                    conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(eng.dialect)}')


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
