from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven configuration. See .env.example for all keys."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = "postgresql+psycopg://fleetwise:fleetwise@localhost:5433/fleetwise"

    # Representative access
    rep_access_token: str = "dev-rep-token"

    # LLM
    llm_provider: str = "scripted"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5"

    # Data file paths (defaults point at the supplied filenames at the repo root)
    rules_config_path: str = "../config/rules.json"
    vou_csv_path: str = (
        "../מאגר שווי שימוש ברכב 2026 - הקובץ המורחב של רשות המסים (CSV, 77,988 רשומות).csv"
    )
    challenge_xlsx_path: str = (
        "../נתוני האתגר - כללים, קטלוג רכבים, עיסוקים, 6 עובדים לדוגמה וחישובים (Excel).xlsx"
    )

    # CORS
    cors_origins: list[str] = ["http://localhost:5173"]

    # Turn lease / continuation timing (PER-05, A26)
    turn_lease_seconds: int = 90
    sweep_interval_seconds: int = 10
    max_continuation_attempts: int = 3


settings = Settings()
