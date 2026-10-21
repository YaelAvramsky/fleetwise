"""Startup diagnostics, run once from the app's lifespan.

- Settings that cannot work stop startup with ``StartupConfigError``, naming
  the env var to fix (the same fail-fast rule as LLM-02).
- Problems the app can run with (the database down or not migrated, the
  development rep token) are logged as one actionable warning each.
- Nothing logged here contains a secret: the database is named by host, port
  and database name only.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from alembic.config import Config
from alembic.script import ScriptDirectory
from app.settings import Settings

logger = logging.getLogger(__name__)

DEV_REP_TOKEN = "dev-rep-token"
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_DB_CONNECT_TIMEOUT_SECONDS = 3


class StartupConfigError(RuntimeError):
    """The configuration cannot work; the message names the env var to fix."""


def check_settings(settings: Settings) -> list[str]:
    """Raises on the first unusable setting; returns warnings for risky ones."""
    if not settings.rep_access_token.strip():
        raise StartupConfigError(
            "REP_ACCESS_TOKEN is empty - set it in .env (see .env.example); "
            "the representative screen cannot be protected without it"
        )
    if any(origin.strip() == "*" for origin in settings.cors_origins):
        raise StartupConfigError(
            "CORS_ORIGINS must list the frontend origins exactly; '*' is not allowed (SEC-05)"
        )
    if settings.llm_timeout_seconds >= settings.agent_turn_budget_seconds:
        raise StartupConfigError(
            "LLM_TIMEOUT_SECONDS must be smaller than AGENT_TURN_BUDGET_SECONDS"
        )
    if settings.agent_turn_budget_seconds + settings.llm_timeout_seconds >= (
        settings.turn_lease_seconds
    ):
        raise StartupConfigError(
            "AGENT_TURN_BUDGET_SECONDS + LLM_TIMEOUT_SECONDS must be smaller than "
            "TURN_LEASE_SECONDS, or a slow turn loses its lease and is discarded"
        )

    warnings: list[str] = []
    if settings.rep_access_token == DEV_REP_TOKEN:
        warnings.append(
            "REP_ACCESS_TOKEN is the development default - set a real token before a pilot"
        )
    return warnings


def _database_label(database_url: str) -> str:
    url = make_url(database_url)
    return f"{url.host}:{url.port}/{url.database}"


def _migration_head() -> str | None:
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def check_database(database_url: str) -> list[str]:
    """Never raises: the app still serves its data-only endpoints without a
    database, and ``/api/health`` reports ``dbReachable``."""
    label = _database_label(database_url)
    engine = create_engine(
        database_url, connect_args={"connect_timeout": _DB_CONNECT_TIMEOUT_SECONDS}
    )
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            try:
                current = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar()
            except SQLAlchemyError:
                current = None
    except SQLAlchemyError as exc:
        return [
            f"Database {label} is unreachable ({type(exc).__name__}) - "
            "run `docker compose up -d db`, or check DATABASE_URL"
        ]
    finally:
        engine.dispose()

    head = _migration_head()
    if current != head:
        return [
            f"Database {label} schema is at revision {current or 'none'}, expected {head} - "
            "run `alembic upgrade head` from backend/ (README)"
        ]
    return []


def log_warnings(warnings: list[str]) -> None:
    for warning in warnings:
        logger.warning("startup_warning %s", warning)
