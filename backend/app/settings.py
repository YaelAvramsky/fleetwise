from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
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

    # LLM. llm_provider is validated by app.agent.llm_factory (not here), so
    # a typo there blocks app startup but not Alembic or other imports.
    llm_provider: str = "scripted"
    llm_model: str | None = None
    llm_timeout_seconds: float = Field(default=20.0, gt=0)
    llm_max_tokens: int = Field(default=1024, gt=0)
    anthropic_api_key: SecretStr | None = None
    # Used only when LLM_PROVIDER=anthropic and LLM_MODEL is unset (pre-LLM_MODEL .env files).
    anthropic_model: str = "claude-sonnet-5"
    gemini_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    # LLM_PROVIDER=openai_compatible: any other Chat Completions endpoint with tool calling.
    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: SecretStr | None = None

    # Data file paths (defaults point at the supplied filenames at the repo root)
    rules_config_path: str = str(_REPO_ROOT / "config" / "rules.json")
    vou_csv_path: str = str(_REPO_ROOT / _VOU_CSV_FILENAME)
    challenge_xlsx_path: str = str(_REPO_ROOT / _CHALLENGE_XLSX_FILENAME)

    # CORS (SEC-05): exact frontend origins; a wildcard is refused at startup.
    cors_origins: list[str] = ["http://localhost:5173"]

    # SEC-05: requests with a larger declared body are refused with 413
    # before any parsing. The largest legitimate body is a 4,000-character
    # chat message.
    max_request_body_bytes: int = Field(default=65_536, gt=0)

    # SEC-04: level of the app's own log lines (IDs and event types only).
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Turn lease / continuation timing (PER-05, A26)
    turn_lease_seconds: int = 90
    sweep_interval_seconds: int = 10
    max_continuation_attempts: int = 3

    # Agent (Phase 5): the per-turn tool-call step cap (AGENT-12's loop-step
    # cap) - not a business rule, so it is not read from config/rules.json.
    agent_max_tool_steps: int = 6
    # AGENT-12: no new LLM call starts after this many seconds of one turn.
    # Startup checks that the budget plus one LLM timeout fits in the lease.
    agent_turn_budget_seconds: float = Field(default=60.0, gt=0)


settings = Settings()
