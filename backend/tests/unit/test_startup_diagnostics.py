"""Startup diagnostics: unusable settings stop startup, recoverable problems
become one actionable warning each, and nothing logged carries a secret."""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

import pytest

from app.settings import Settings, settings
from app.startup_diagnostics import (
    DEV_REP_TOKEN,
    StartupConfigError,
    check_database,
    check_settings,
)
from tests.integration.db_test_support import ensure_test_database


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "rep_access_token": "a-real-token",
        "cors_origins": ["http://localhost:5173"],
        "llm_timeout_seconds": 20.0,
        "agent_turn_budget_seconds": 60.0,
        "turn_lease_seconds": 90,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_sound_settings_pass_without_warnings() -> None:
    assert check_settings(_settings()) == []


def test_the_development_rep_token_is_a_warning() -> None:
    warnings = check_settings(_settings(rep_access_token=DEV_REP_TOKEN))
    assert len(warnings) == 1
    assert "REP_ACCESS_TOKEN" in warnings[0]


@pytest.mark.parametrize(
    ("overrides", "env_var"),
    [
        ({"rep_access_token": "  "}, "REP_ACCESS_TOKEN"),
        ({"cors_origins": ["*"]}, "CORS_ORIGINS"),
        ({"llm_timeout_seconds": 60.0}, "LLM_TIMEOUT_SECONDS"),
        ({"agent_turn_budget_seconds": 75.0}, "TURN_LEASE_SECONDS"),
    ],
)
def test_unusable_settings_stop_startup_naming_the_env_var(
    overrides: dict[str, object], env_var: str
) -> None:
    with pytest.raises(StartupConfigError, match=env_var):
        check_settings(_settings(**overrides))


def test_an_unreachable_database_is_named_without_its_password() -> None:
    warnings = check_database("postgresql+psycopg://fleetwise:s3cret-pw@127.0.0.1:1/fleetwise")

    assert len(warnings) == 1
    assert "127.0.0.1:1/fleetwise" in warnings[0]
    assert "docker compose up -d db" in warnings[0]
    assert "s3cret-pw" not in warnings[0]


@pytest.mark.postgres
def test_a_migrated_database_passes(pg_engine: object) -> None:
    assert check_database(settings.test_database_url) == []


@pytest.mark.postgres
def test_an_unmigrated_database_asks_for_alembic_upgrade() -> None:
    parts = urlsplit(settings.test_database_url)
    empty_db_url = urlunsplit((parts.scheme, parts.netloc, "/fleetwise_unmigrated", "", ""))
    ensure_test_database(empty_db_url)

    warnings = check_database(empty_db_url)

    assert len(warnings) == 1
    assert "revision none" in warnings[0]
    assert "alembic upgrade head" in warnings[0]
