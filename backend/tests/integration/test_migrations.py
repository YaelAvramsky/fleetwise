"""PER-03: ``alembic upgrade head`` from empty, then down and up again, on a
database no test has touched in this session yet."""

from __future__ import annotations

import pytest
from sqlalchemy import Engine, inspect

from app.settings import settings
from tests.integration.db_test_support import run_migrations

pytestmark = pytest.mark.postgres

EXPECTED_TABLES = {"conversations", "messages", "rep_questions", "calculations", "alembic_version"}


def test_upgrade_downgrade_upgrade_cycle(pg_engine: Engine) -> None:
    run_migrations(settings.test_database_url, to="base")
    with pg_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
    assert tables == set() or tables == {"alembic_version"}

    run_migrations(settings.test_database_url, to="head")
    with pg_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
    assert tables >= EXPECTED_TABLES

    run_migrations(settings.test_database_url, to="base")
    run_migrations(settings.test_database_url, to="head")
    with pg_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
    assert tables >= EXPECTED_TABLES
