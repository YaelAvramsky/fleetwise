from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.settings import settings


def create_app() -> FastAPI:
    app = FastAPI(title="FleetWise API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, object]:
        # Static for Phase 1 (PLAN.md Phase 1, task 3). Phase 2 adds dataLoaded
        # and startup-validation warnings; Phase 4 adds DB reachability.
        return {"status": "ok"}

    return app


app = create_app()
