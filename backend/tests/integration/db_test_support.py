"""Shared plumbing for Postgres-backed tests (PLAN.md §14 Phase 4 gate):
create the test database on demand, run Alembic against it, and truncate
between tests for isolation. Both ``tests/integration`` and ``tests/api``
use this, so a DB-down machine skips the same way everywhere with one clear
message instead of a wall of unrelated connection-refused tracebacks.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from alembic.config import Config
from app.persistence.db import make_engine, make_session_factory
from app.persistence.orm import Base
from app.settings import settings

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ALEMBIC_INI = _BACKEND_DIR / "alembic.ini"


def _maintenance_url(database_url: str) -> str:
    """The same server/credentials as ``database_url``, but pointed at the
    default ``postgres`` database - needed to issue ``CREATE DATABASE``."""
    parts = urlsplit(database_url)
    return urlunsplit((parts.scheme, parts.netloc, "/postgres", "", ""))


def _psycopg_url(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)


def postgres_available(
    database_url: str = settings.test_database_url, timeout: float = 1.0
) -> bool:
    try:
        with psycopg.connect(
            _psycopg_url(_maintenance_url(database_url)), connect_timeout=timeout
        ):
            return True
    except psycopg.OperationalError:
        return False


def ensure_test_database(database_url: str = settings.test_database_url) -> None:
    target_db = urlsplit(database_url).path.lstrip("/")
    with psycopg.connect(_psycopg_url(_maintenance_url(database_url)), autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target_db,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{target_db}"')


def run_migrations(database_url: str, *, to: str) -> None:
    """``to`` is ``"head"`` or ``"base"`` - the same two states PER-03's
    up/down/up test exercises."""
    previous = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = database_url
    try:
        cfg = Config(str(_ALEMBIC_INI))
        # alembic.ini's `script_location = alembic` is relative, and Alembic
        # resolves a relative script_location against the *process* cwd, not
        # against the ini file's own directory - which breaks whenever tests
        # run from the repo root instead of backend/. Pin it absolutely.
        cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
        if to == "head":
            command.upgrade(cfg, "head")
        elif to == "base":
            command.downgrade(cfg, "base")
        else:
            raise ValueError(f"Unsupported target: {to!r}")
    finally:
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous


def build_test_engine(database_url: str = settings.test_database_url) -> Engine:
    ensure_test_database(database_url)
    run_migrations(database_url, to="head")
    return make_engine(database_url)


def build_test_session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


def truncate_all_tables(session: Session) -> None:
    table_names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    session.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
    session.commit()
