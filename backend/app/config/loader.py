"""Loads and validates config/rules.json into a RulesConfig (DATA-09)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from app.config.rules_schema import RulesConfig


class RulesConfigError(Exception):
    """Raised when the rules config is missing, malformed, or fails schema validation."""


def load_rules_config(path: str | Path) -> RulesConfig:
    file_path = Path(path)

    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RulesConfigError(f"Cannot read rules config at {file_path}: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RulesConfigError(f"Rules config at {file_path} is not valid JSON: {exc}") from exc

    try:
        return RulesConfig.model_validate(data)
    except ValidationError as exc:
        raise RulesConfigError(
            f"Rules config at {file_path} failed schema validation: {exc}"
        ) from exc
