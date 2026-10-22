"""Session-scoped fixtures over the real supplied data files.

Loaded once per test run (not once per test module) because the CSV is
77,988 rows: re-parsing it for every test file would make the suite
noticeably slower without adding coverage.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.app_data import AppData
from app.config.loader import load_rules_config
from app.config.rules_schema import RulesConfig
from app.data.catalogue import CatalogueCar, load_catalogue
from app.data.occupations import Occupation, load_occupations
from app.data.startup_validation import run_startup_validation
from app.data.vou_csv import VouCsvIndex, load_vou_csv
from app.settings import settings
from tests.integration.db_test_support import (
    build_test_engine,
    build_test_session_factory,
    postgres_available,
    truncate_all_tables,
)

# LLM-07 / SEC-08(5): the suite never calls a live LLM, whatever the developer's
# .env selects. Safe to set here: the provider is built lazily from this field
# (app.agent.llm_factory), never at import time.
settings.llm_provider = "scripted"
# Likewise for the rep token: README setup has the developer choose their own
# REP_ACCESS_TOKEN in .env, and the rep API tests must not depend on that value.
settings.rep_access_token = "test-rep-token"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests marked ``postgres`` (PLAN.md §14 Phase 4 gate) need a real
    database. On a machine without `docker compose up -d db` running, skip
    just those with one clear reason instead of a wall of connection-refused
    tracebacks - every other test (including the DB-independent parts of
    tests/api/test_health.py) keeps running."""
    if postgres_available():
        return
    skip_marker = pytest.mark.skip(
        reason=(
            f"Postgres is not reachable at {settings.test_database_url}. "
            "Run `docker compose up -d db` (see README) to exercise the "
            "Phase 4 persistence/API suites."
        )
    )
    for item in items:
        if "postgres" in item.keywords:
            item.add_marker(skip_marker)


@pytest.fixture(scope="session")
def rules_config() -> RulesConfig:
    return load_rules_config(settings.rules_config_path)


@pytest.fixture(scope="session")
def vou_index() -> VouCsvIndex:
    return load_vou_csv(settings.vou_csv_path)


@pytest.fixture(scope="session")
def catalogue() -> list[CatalogueCar]:
    return load_catalogue(settings.challenge_xlsx_path)


@pytest.fixture(scope="session")
def occupations() -> list[Occupation]:
    return load_occupations(settings.challenge_xlsx_path)


@pytest.fixture
def app_data(
    rules_config: RulesConfig,
    vou_index: VouCsvIndex,
    catalogue: list[CatalogueCar],
    occupations: list[Occupation],
) -> AppData:
    """The same startup-loaded shape every router sees (``app/main.py``),
    built once per test from the session-scoped loaders above - used by the
    agent-layer tests (no DB, no LLM) and by the continuation sweeper tests."""
    warnings = run_startup_validation(catalogue, vou_index, rules_config, occupations)
    return AppData(
        rules=rules_config,
        vou_index=vou_index,
        catalogue=catalogue,
        occupations=occupations,
        warnings=warnings,
    )


@pytest.fixture(scope="session")
def pg_engine() -> Iterator[Engine]:
    """Ensures ``fleetwise_test`` exists and is migrated to head (PER-03),
    once per test run. Tests marked ``postgres`` are skipped entirely (see
    ``pytest_collection_modifyitems`` above) when this would fail."""
    engine = build_test_engine()
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def pg_session_factory(pg_engine: Engine) -> sessionmaker[Session]:
    return build_test_session_factory(pg_engine)


@pytest.fixture
def db_session(pg_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """A clean-table session for repository-level tests. Truncated *after*
    the test (not before), so a failed test's rows stay inspectable until
    the next test starts."""
    session = pg_session_factory()
    try:
        yield session
    finally:
        session.close()
        cleanup = pg_session_factory()
        try:
            truncate_all_tables(cleanup)
        finally:
            cleanup.close()
