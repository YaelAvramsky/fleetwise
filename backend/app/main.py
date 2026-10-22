import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.agent.llm_factory import get_llm_provider
from app.agent.sweeper import sweep_once
from app.api.errors import register_error_handlers
from app.api.middleware import BodySizeLimitMiddleware
from app.api.routers import catalogue as catalogue_router
from app.api.routers import conversations as conversations_router
from app.api.routers import groups as groups_router
from app.api.routers import occupations as occupations_router
from app.api.routers import rep as rep_router
from app.api.routers import vehicles as vehicles_router
from app.app_data import AppData
from app.config.loader import load_rules_config
from app.data.catalogue import load_catalogue
from app.data.occupations import load_occupations
from app.data.startup_validation import run_startup_validation
from app.data.vou_csv import load_vou_csv
from app.logging_config import configure_logging
from app.persistence.db import make_engine, make_session_factory
from app.settings import settings
from app.startup_diagnostics import check_database, check_settings, log_warnings

logger = logging.getLogger(__name__)


def create_app(*, database_url: str | None = None) -> FastAPI:
    """``database_url`` is overridable so tests can bind the same app wiring
    to a separate test database (tests/api/conftest.py) without touching
    dev settings."""
    resolved_database_url = database_url or settings.database_url
    engine = make_engine(resolved_database_url)
    session_factory = make_session_factory(engine)

    async def _sweep_loop() -> None:
        """PER-05 §5.5 step 5: retries any continuation a background task
        failed to complete, including after a process restart. Runs once
        immediately, then every ``settings.sweep_interval_seconds``."""
        while True:
            try:
                await asyncio.to_thread(sweep_once, session_factory, app.state.data)
            except Exception:
                logger.exception("Continuation sweep iteration failed")
            await asyncio.sleep(settings.sweep_interval_seconds)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Here, not at import: uvicorn sets up its own log handlers before the
        # lifespan runs, and the redacting filter must be on those too (SEC-04).
        configure_logging(settings.log_level)
        config_warnings = check_settings(settings)

        load_started = perf_counter()
        rules = load_rules_config(settings.rules_config_path)
        vou_index = load_vou_csv(settings.vou_csv_path)
        catalogue = load_catalogue(settings.challenge_xlsx_path)
        occupations = load_occupations(settings.challenge_xlsx_path)
        warnings = run_startup_validation(catalogue, vou_index, rules, occupations)
        load_ms = round((perf_counter() - load_started) * 1000)

        app.state.data = AppData(
            rules=rules,
            vou_index=vou_index,
            catalogue=catalogue,
            occupations=occupations,
            warnings=warnings,
        )
        app.state.engine = engine
        app.state.session_factory = session_factory
        # Fail fast on a misconfigured LLM_PROVIDER/LLM_MODEL/key (LLM-02),
        # instead of on the first chat message.
        get_llm_provider(app.state.data)

        log_warnings(
            config_warnings
            + [f"{w.code}: {w.message}" for w in warnings]
            + check_database(resolved_database_url)
        )
        logger.info(
            "startup_ready rules_version=%s vehicles=%d catalogue=%d occupations=%d "
            "data_warnings=%d llm_provider=%s data_load_ms=%d",
            rules.version,
            len(vou_index),
            len(catalogue),
            len(occupations),
            len(warnings),
            settings.llm_provider.strip().lower(),
            load_ms,
        )
        sweep_task = asyncio.create_task(_sweep_loop())
        yield
        sweep_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweep_task
        engine.dispose()

    app = FastAPI(title="FleetWise API", version="0.1.0", lifespan=lifespan)

    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    # SEC-05: only the frontend origins, only the methods and headers the
    # frontend sends. Added last so it is outermost and a 413 still carries
    # CORS headers. No cookies are used, so credentials are not allowed.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT"],
        allow_headers=["Content-Type", "X-Rep-Token"],
    )

    register_error_handlers(app)

    app.include_router(conversations_router.router)
    app.include_router(catalogue_router.router)
    app.include_router(occupations_router.router)
    app.include_router(groups_router.router)
    app.include_router(vehicles_router.router)
    app.include_router(rep_router.router)

    @app.get("/api/health")
    def health() -> dict[str, object]:
        data: AppData | None = getattr(app.state, "data", None)

        db_reachable = False
        factory = getattr(app.state, "session_factory", None)
        if factory is not None:
            try:
                with factory() as session:
                    session.execute(text("SELECT 1"))
                db_reachable = True
            except Exception:
                db_reachable = False

        if data is None:
            # Lifespan has not run (e.g. a TestClient used without "with").
            return {"status": "ok", "dataLoaded": False, "dbReachable": db_reachable}
        return {
            "status": "ok",
            "dataLoaded": True,
            "dbReachable": db_reachable,
            "rulesVersion": data.rules.version,
            "vehicleCount": len(data.vou_index),
            "catalogueCount": len(data.catalogue),
            "occupationCount": len(data.occupations),
            "warnings": [{"code": w.code, "message": w.message} for w in data.warnings],
        }

    return app


app = create_app()
