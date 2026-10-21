"""LLM-02: a misconfigured LLM provider stops app startup with a clear error
instead of silently falling back or failing on the first chat message. No
database or network is touched - the lifespan raises before either is used."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.agent.llm_factory import LLMConfigError, set_llm_provider_override
from app.main import create_app
from app.settings import settings


@pytest.fixture(autouse=True)
def _fresh_factory() -> Iterator[None]:
    set_llm_provider_override(None)
    yield
    set_llm_provider_override(None)


def test_unknown_provider_stops_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "gemeni")
    with pytest.raises(LLMConfigError, match="gemeni"), TestClient(create_app()):
        pass


def test_live_provider_without_key_stops_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "llm_model", "some-model")
    monkeypatch.setattr(settings, "groq_api_key", None)
    with pytest.raises(LLMConfigError, match="GROQ_API_KEY"), TestClient(create_app()):
        pass
