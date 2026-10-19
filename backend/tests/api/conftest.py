from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.main import create_app
from app.settings import settings
from tests.integration.db_test_support import truncate_all_tables


@pytest.fixture
def client(
    pg_engine: Engine, pg_session_factory: sessionmaker[Session]
) -> Iterator[TestClient]:
    """A TestClient bound to the test database (not dev). ``pg_engine`` is
    only a dependency for ordering - it guarantees the schema is migrated
    before the app's own (separate) engine connects."""
    test_app = create_app(database_url=settings.test_database_url)
    with TestClient(test_app) as c:
        yield c
    cleanup = pg_session_factory()
    try:
        truncate_all_tables(cleanup)
    finally:
        cleanup.close()


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    """A TestClient for the data-only endpoints (catalogue/occupations/
    vehicles) that never touch the database, so these tests run even without
    `docker compose up -d db`. Builds against the default (dev) settings -
    harmless, since nothing here opens a DB connection."""
    with TestClient(create_app()) as c:
        yield c


REP_HEADERS = {"X-Rep-Token": settings.rep_access_token}
