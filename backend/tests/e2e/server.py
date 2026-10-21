"""Runs the real FastAPI app for the Playwright suite (``frontend/playwright.config.ts``
starts it as a web server, from the repo root, with ``PYTHONPATH=backend``).

It differs from the dev server in three ways only, so a test run can neither touch
dev data nor reach a live LLM:
- its own database (``fleetwise_e2e`` on the test server, or ``E2E_DATABASE_URL``),
  migrated to head and emptied on every start;
- the LLM is pinned to ``FabricatingScriptedProvider`` whatever ``.env`` selects;
- the rep token comes from ``E2E_REP_TOKEN``, which the Playwright tests also read.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit, urlunsplit

import uvicorn

from app.agent.llm_factory import set_llm_provider_override
from app.main import create_app
from app.persistence.db import make_engine, make_session_factory
from app.settings import settings
from tests.e2e.provider import FabricatingScriptedProvider
from tests.integration.db_test_support import (
    ensure_test_database,
    run_migrations,
    truncate_all_tables,
)

E2E_DATABASE_NAME = "fleetwise_e2e"


def e2e_database_url() -> str:
    explicit = os.environ.get("E2E_DATABASE_URL", "").strip()
    if explicit:
        return explicit
    parts = urlsplit(settings.test_database_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{E2E_DATABASE_NAME}", "", ""))


def reset_database(database_url: str) -> None:
    ensure_test_database(database_url)
    run_migrations(database_url, to="head")
    engine = make_engine(database_url)
    try:
        session = make_session_factory(engine)()
        try:
            truncate_all_tables(session)
        finally:
            session.close()
    finally:
        engine.dispose()


def main() -> None:
    rep_token = os.environ.get("E2E_REP_TOKEN", "").strip()
    if not rep_token:
        raise SystemExit("E2E_REP_TOKEN is not set (frontend/playwright.config.ts sets it)")
    port = int(os.environ.get("E2E_BACKEND_PORT", "8100"))

    database_url = e2e_database_url()
    reset_database(database_url)

    settings.llm_provider = "scripted"
    settings.rep_access_token = rep_token
    app = create_app(database_url=database_url)
    set_llm_provider_override(FabricatingScriptedProvider(lambda: app.state.data))

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
