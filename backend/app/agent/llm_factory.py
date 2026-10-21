"""Builds the configured ``LLMPort`` once per process (AGENT-09). Kept out of
``orchestrator.py`` so tests can override it (``app.main.create_app``) without
the orchestrator needing to know providers exist at all.

Switching vendor is configuration only: ``LLM_PROVIDER``, ``LLM_MODEL`` and
that vendor's API key (PLAN.md Phase 11a). A misconfigured or unknown provider
raises ``LLMConfigError`` - it never silently falls back to the scripted one.
``app.main``'s lifespan calls :func:`get_llm_provider` eagerly, so this
surfaces at startup rather than on the first chat message.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from pydantic import SecretStr

from app.agent.llm_port import LLMPort
from app.agent.providers.scripted import ScriptedProvider
from app.app_data import AppData
from app.settings import settings

logger = logging.getLogger(__name__)


class LLMConfigError(RuntimeError):
    """The LLM env configuration is unusable. The message names the env var
    to fix and never contains a key value."""


@dataclass(frozen=True, slots=True)
class _OpenAICompatibleVendor:
    key_setting: str
    key_env_var: str
    # None: the endpoint is not a known vendor, so it comes from OPENAI_COMPATIBLE_BASE_URL.
    base_url: str | None = None


# Adding another OpenAI-compatible vendor is one entry here.
_OPENAI_COMPATIBLE_VENDORS: dict[str, _OpenAICompatibleVendor] = {
    "gemini": _OpenAICompatibleVendor(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_setting="gemini_api_key",
        key_env_var="GEMINI_API_KEY",
    ),
    "openrouter": _OpenAICompatibleVendor(
        base_url="https://openrouter.ai/api/v1/",
        key_setting="openrouter_api_key",
        key_env_var="OPENROUTER_API_KEY",
    ),
    "groq": _OpenAICompatibleVendor(
        base_url="https://api.groq.com/openai/v1/",
        key_setting="groq_api_key",
        key_env_var="GROQ_API_KEY",
    ),
    "openai_compatible": _OpenAICompatibleVendor(
        key_setting="openai_compatible_api_key",
        key_env_var="OPENAI_COMPATIBLE_API_KEY",
    ),
}

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

SUPPORTED_PROVIDERS: tuple[str, ...] = ("scripted", "anthropic", *_OPENAI_COMPATIBLE_VENDORS)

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
    if _cached_provider is None:
        _cached_provider = _build_provider(app_data)
    return _cached_provider


def _require_key(value: SecretStr | None, env_var: str, provider: str) -> str:
    key = value.get_secret_value().strip() if value is not None else ""
    if not key:
        raise LLMConfigError(f"LLM_PROVIDER={provider} but {env_var} is not set (see .env.example)")
    return key


def _configured_base_url(provider: str) -> str:
    raw = (settings.openai_compatible_base_url or "").strip()
    if not raw:
        raise LLMConfigError(
            f"LLM_PROVIDER={provider} requires OPENAI_COMPATIBLE_BASE_URL (see .env.example)"
        )
    # The URL itself is never echoed: a proxy URL can embed a token.
    try:
        url = httpx.URL(raw)
    except httpx.InvalidURL as exc:
        raise LLMConfigError("OPENAI_COMPATIBLE_BASE_URL is not a valid URL") from exc
    # The API key travels in a header, so it must not cross the network in clear text;
    # plain http is allowed only for a model server on this machine.
    if not url.host or not (
        url.scheme == "https" or (url.scheme == "http" and url.host in _LOOPBACK_HOSTS)
    ):
        raise LLMConfigError(
            "OPENAI_COMPATIBLE_BASE_URL must be an https:// URL (http:// only for localhost)"
        )
    return raw


def _configured_model() -> str | None:
    model = (settings.llm_model or "").strip()
    return model or None


def _build_provider(app_data: AppData) -> LLMPort:
    provider_name = settings.llm_provider.strip().lower()

    if provider_name == "scripted":
        logger.info("LLM provider=scripted (offline, no external calls)")
        return ScriptedProvider(app_data)

    if provider_name == "anthropic":
        from app.agent.providers.anthropic_provider import AnthropicProvider

        api_key = _require_key(settings.anthropic_api_key, "ANTHROPIC_API_KEY", provider_name)
        model = _configured_model() or settings.anthropic_model
        logger.info("LLM provider=anthropic model=%s", model)
        return AnthropicProvider(
            api_key=api_key,
            model=model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_tokens,
        )

    vendor = _OPENAI_COMPATIBLE_VENDORS.get(provider_name)
    if vendor is None:
        raise LLMConfigError(
            f"Unknown LLM_PROVIDER={settings.llm_provider!r}; "
            f"expected one of: {', '.join(SUPPORTED_PROVIDERS)}"
        )

    from app.agent.providers.openai_compatible import OpenAICompatibleProvider

    api_key = _require_key(getattr(settings, vendor.key_setting), vendor.key_env_var, provider_name)
    base_url = vendor.base_url or _configured_base_url(provider_name)
    vendor_model = _configured_model()
    if vendor_model is None:
        raise LLMConfigError(
            f"LLM_PROVIDER={provider_name} requires LLM_MODEL (a tool-calling model id; "
            "see .env.example)"
        )
    logger.info("LLM provider=%s model=%s", provider_name, vendor_model)
    return OpenAICompatibleProvider(
        name=provider_name,
        base_url=base_url,
        api_key=api_key,
        model=vendor_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_tokens=settings.llm_max_tokens,
    )
