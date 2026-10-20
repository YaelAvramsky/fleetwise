from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/settings.py -> parents[2] is the repo root. Data-file defaults are
# computed from this, not from the process's working directory, so they resolve
# correctly whether the app is launched from the repo root (uvicorn, check.ps1)
# or pytest is invoked with a different cwd.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_VOU_CSV_FILENAME = (
    "מאגר שווי שימוש ברכב 2026 - הקובץ המורחב של רשות המסים (CSV, 77,988 רשומות).csv"
)
_CHALLENGE_XLSX_FILENAME = (
    "נתוני האתגר - כללים, קטלוג רכבים, עיסוקים, 6 עובדים לדוגמה וחישובים (Excel).xlsx"
)


class Settings(BaseSettings):
    """Environment-driven configuration. See .env.example for all keys."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = "postgresql+psycopg://fleetwise:fleetwise@localhost:5433/fleetwise"
    # A separate database so integration/API tests never touch dev data; created
    # on demand (tests/integration/db_test_support.py) via the same server.
    test_database_url: str = "postgresql+psycopg://fleetwise:fleetwise@localhost:5433/fleetwise_test"

    # Representative access
    rep_access_token: str = "dev-rep-token"

    # LLM
    llm_provider: str = "scripted"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5"

    # Data file paths (defaults point at the supplied filenames at the repo root)
    rules_config_path: str = str(_REPO_ROOT / "config" / "rules.json")
    vou_csv_path: str = str(_REPO_ROOT / _VOU_CSV_FILENAME)
    challenge_xlsx_path: str = str(_REPO_ROOT / _CHALLENGE_XLSX_FILENAME)

    # CORS
    cors_origins: list[str] = ["http://localhost:5173"]

    # Turn lease / continuation timing (PER-05, A26)
    turn_lease_seconds: int = 90
    sweep_interval_seconds: int = 10
    max_continuation_attempts: int = 3

    # Agent (Phase 5): the per-turn tool-call step cap (AGENT-12's loop-step
    # cap) - not a business rule, so it is not read from config/rules.json.
    agent_max_tool_steps: int = 6


settings = Settings()
