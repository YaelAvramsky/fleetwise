"""Builds the configured ``LLMPort`` once per process (AGENT-09). Kept out of
``orchestrator.py`` so tests can override it (``app.main.create_app``) without
the orchestrator needing to know providers exist at all.
"""

from __future__ import annotations

from app.agent.llm_port import LLMPort
from app.agent.providers.scripted import ScriptedProvider
from app.app_data import AppData
from app.settings import settings

_cached_provider: LLMPort | None = None
_override: LLMPort | None = None


def set_llm_provider_override(provider: LLMPort | None) -> None:
    """Test/demo hook: force a specific provider regardless of settings."""
    global _override, _cached_provider
    _override = provider
    _cached_provider = None


def get_llm_provider(app_data: AppData) -> LLMPort:
    global _cached_provider
    if _override is not None:
        return _override
    if _cached_provider is not None:
        return _cached_provider

    if settings.llm_provider == "anthropic":
        from app.agent.providers.anthropic_provider import AnthropicProvider

        if not settings.anthropic_api_key:
            raise RuntimeError(
                "LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set (see .env.example)"
            )
        _cached_provider = AnthropicProvider(
            api_key=settings.anthropic_api_key, model=settings.anthropic_model
        )
    else:
        _cached_provider = ScriptedProvider(app_data)
    return _cached_provider
