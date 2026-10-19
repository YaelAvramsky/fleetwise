from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.loader import load_rules_config
from app.config.rules_schema import RulesConfig
from app.data.catalogue import CatalogueCar, load_catalogue
from app.data.occupations import Occupation, load_occupations
from app.data.startup_validation import DataWarning, run_startup_validation
from app.data.vou_csv import VouCsvIndex, load_vou_csv
from app.settings import settings


@dataclass
class AppData:
    """Everything loaded once at startup (Phase 2) and read-only from then on."""

    rules: RulesConfig
    vou_index: VouCsvIndex
    catalogue: list[CatalogueCar]
    occupations: list[Occupation]
    warnings: list[DataWarning]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    rules = load_rules_config(settings.rules_config_path)
    vou_index = load_vou_csv(settings.vou_csv_path)
    catalogue = load_catalogue(settings.challenge_xlsx_path)
    occupations = load_occupations(settings.challenge_xlsx_path)
    warnings = run_startup_validation(catalogue, vou_index, rules)

    app.state.data = AppData(
        rules=rules,
        vou_index=vou_index,
        catalogue=catalogue,
        occupations=occupations,
        warnings=warnings,
    )
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="FleetWise API", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, object]:
        data: AppData | None = getattr(app.state, "data", None)
        if data is None:
            # Lifespan has not run (e.g. a TestClient used without "with"). Phase 4
            # adds DB reachability to this payload.
            return {"status": "ok", "dataLoaded": False}
        return {
            "status": "ok",
            "dataLoaded": True,
            "rulesVersion": data.rules.version,
            "vehicleCount": len(data.vou_index),
            "catalogueCount": len(data.catalogue),
            "occupationCount": len(data.occupations),
            "warnings": [{"code": w.code, "message": w.message} for w in data.warnings],
        }

    return app


app = create_app()
