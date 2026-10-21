"""Provider selection by environment only (PLAN.md Phase 11a, LLM-01/02/06/07).
Nothing here makes a network call: building a provider only constructs an
HTTP client, and no ``complete`` is ever invoked."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from app.agent import llm_factory
from app.agent.llm_factory import (
    SUPPORTED_PROVIDERS,
    LLMConfigError,
    get_llm_provider,
    set_llm_provider_override,
)
from app.agent.providers.anthropic_provider import AnthropicProvider
from app.agent.providers.openai_compatible import OpenAICompatibleProvider
from app.agent.providers.scripted import ScriptedProvider
from app.app_data import AppData
from app.settings import Settings, settings

FAKE_KEY = "test-key-0123456789-not-real"


@pytest.fixture(autouse=True)
def _fresh_factory(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    set_llm_provider_override(None)
    monkeypatch.setattr(settings, "llm_model", None)
    for key in (
        "anthropic_api_key",
        "gemini_api_key",
        "openrouter_api_key",
        "groq_api_key",
        "openai_compatible_api_key",
        "openai_compatible_base_url",
    ):
        monkeypatch.setattr(settings, key, None)
    yield
    set_llm_provider_override(None)


def _configure(monkeypatch: pytest.MonkeyPatch, **values: object) -> None:
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value)


def test_test_suite_is_pinned_to_the_scripted_provider() -> None:
    # LLM-07: tests/conftest.py overrides whatever .env selects.
    assert settings.llm_provider == "scripted"


def test_scripted_needs_no_key(app_data: AppData) -> None:
    assert isinstance(get_llm_provider(app_data), ScriptedProvider)


@pytest.mark.parametrize(
    ("provider", "key_setting", "base_url"),
    [
        ("gemini", "gemini_api_key", "https://generativelanguage.googleapis.com/v1beta/openai/"),
        ("openrouter", "openrouter_api_key", "https://openrouter.ai/api/v1/"),
        ("groq", "groq_api_key", "https://api.groq.com/openai/v1/"),
    ],
)
def test_openai_compatible_vendor_is_selected_by_env_only(
    monkeypatch: pytest.MonkeyPatch,
    app_data: AppData,
    provider: str,
    key_setting: str,
    base_url: str,
) -> None:
    _configure(
        monkeypatch,
        llm_provider=provider,
        llm_model="some-model",
        llm_timeout_seconds=7.5,
        llm_max_tokens=2048,
        **{key_setting: SecretStr(FAKE_KEY)},
    )
    built = get_llm_provider(app_data)
    assert isinstance(built, OpenAICompatibleProvider)
    assert built.name == provider
    assert built.model == "some-model"
    assert str(built._client.base_url) == base_url
    assert built._client.headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert built._client.timeout.read == 7.5
    assert built._max_tokens == 2048


def test_provider_name_is_trimmed_and_case_insensitive(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    _configure(
        monkeypatch, llm_provider="  Groq ", llm_model="m", groq_api_key=SecretStr(FAKE_KEY)
    )
    built = get_llm_provider(app_data)
    assert isinstance(built, OpenAICompatibleProvider)
    assert built.name == "groq"


def test_unknown_provider_fails_instead_of_falling_back(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    _configure(monkeypatch, llm_provider="gemeni")
    with pytest.raises(LLMConfigError) as excinfo:
        get_llm_provider(app_data)
    message = str(excinfo.value)
    assert "gemeni" in message
    for name in SUPPORTED_PROVIDERS:
        assert name in message


@pytest.mark.parametrize(
    ("provider", "key_setting", "env_var"),
    [
        ("anthropic", "anthropic_api_key", "ANTHROPIC_API_KEY"),
        ("gemini", "gemini_api_key", "GEMINI_API_KEY"),
        ("openrouter", "openrouter_api_key", "OPENROUTER_API_KEY"),
        ("groq", "groq_api_key", "GROQ_API_KEY"),
        ("openai_compatible", "openai_compatible_api_key", "OPENAI_COMPATIBLE_API_KEY"),
    ],
)
@pytest.mark.parametrize("key_value", [None, SecretStr(""), SecretStr("   ")])
def test_missing_or_blank_key_names_the_env_var(
    monkeypatch: pytest.MonkeyPatch,
    app_data: AppData,
    provider: str,
    key_setting: str,
    env_var: str,
    key_value: SecretStr | None,
) -> None:
    _configure(
        monkeypatch,
        llm_provider=provider,
        llm_model="m",
        openai_compatible_base_url="https://llm.example.com/v1",
        **{key_setting: key_value},
    )
    with pytest.raises(LLMConfigError, match=env_var):
        get_llm_provider(app_data)


@pytest.mark.parametrize("model", [None, "", "  "])
def test_openai_compatible_vendor_requires_llm_model(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData, model: str | None
) -> None:
    _configure(
        monkeypatch, llm_provider="gemini", llm_model=model, gemini_api_key=SecretStr(FAKE_KEY)
    )
    with pytest.raises(LLMConfigError, match="LLM_MODEL"):
        get_llm_provider(app_data)


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        ("https://llm.example.com/v1", "https://llm.example.com/v1/"),
        ("  https://llm.example.com/v1/  ", "https://llm.example.com/v1/"),
        ("http://localhost:11434/v1", "http://localhost:11434/v1/"),
        ("http://127.0.0.1:8080/v1", "http://127.0.0.1:8080/v1/"),
    ],
)
def test_openai_compatible_endpoint_comes_from_env(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData, configured: str, expected: str
) -> None:
    _configure(
        monkeypatch,
        llm_provider="openai_compatible",
        llm_model="some-model",
        openai_compatible_base_url=configured,
        openai_compatible_api_key=SecretStr(FAKE_KEY),
    )
    built = get_llm_provider(app_data)
    assert isinstance(built, OpenAICompatibleProvider)
    assert built.name == "openai_compatible"
    assert built.model == "some-model"
    assert str(built._client.base_url) == expected
    assert built._client.headers["Authorization"] == f"Bearer {FAKE_KEY}"


@pytest.mark.parametrize("base_url", [None, "", "   "])
def test_openai_compatible_requires_a_base_url(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData, base_url: str | None
) -> None:
    _configure(
        monkeypatch,
        llm_provider="openai_compatible",
        llm_model="m",
        openai_compatible_base_url=base_url,
        openai_compatible_api_key=SecretStr(FAKE_KEY),
    )
    with pytest.raises(LLMConfigError, match="OPENAI_COMPATIBLE_BASE_URL"):
        get_llm_provider(app_data)


@pytest.mark.parametrize(
    "base_url",
    [
        "http://llm.example.com/v1",
        "ftp://llm.example.com/v1",
        "llm.example.com/v1",
        "https:///v1",
        "http://[::1",
    ],
)
def test_openai_compatible_refuses_an_insecure_or_invalid_base_url(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData, base_url: str
) -> None:
    _configure(
        monkeypatch,
        llm_provider="openai_compatible",
        llm_model="m",
        openai_compatible_base_url=base_url,
        openai_compatible_api_key=SecretStr(FAKE_KEY),
    )
    with pytest.raises(LLMConfigError, match="OPENAI_COMPATIBLE_BASE_URL") as excinfo:
        get_llm_provider(app_data)
    assert base_url not in str(excinfo.value)


def test_anthropic_falls_back_to_anthropic_model_when_llm_model_unset(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    _configure(
        monkeypatch,
        llm_provider="anthropic",
        anthropic_model="claude-legacy",
        anthropic_api_key=SecretStr(FAKE_KEY),
    )
    built = get_llm_provider(app_data)
    assert isinstance(built, AnthropicProvider)
    assert built._model == "claude-legacy"


def test_llm_model_overrides_anthropic_model(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    _configure(
        monkeypatch,
        llm_provider="anthropic",
        llm_model="claude-new",
        anthropic_model="claude-legacy",
        anthropic_api_key=SecretStr(FAKE_KEY),
        llm_max_tokens=512,
    )
    built = get_llm_provider(app_data)
    assert isinstance(built, AnthropicProvider)
    assert built._model == "claude-new"
    assert built._max_tokens == 512


def test_config_errors_never_echo_a_key(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    _configure(monkeypatch, llm_provider="gemini", gemini_api_key=SecretStr(FAKE_KEY))
    with pytest.raises(LLMConfigError) as excinfo:
        get_llm_provider(app_data)
    assert FAKE_KEY not in str(excinfo.value)


def test_provider_is_built_once_and_override_wins(
    monkeypatch: pytest.MonkeyPatch, app_data: AppData
) -> None:
    first = get_llm_provider(app_data)
    assert get_llm_provider(app_data) is first

    forced = ScriptedProvider(app_data)
    set_llm_provider_override(forced)
    _configure(monkeypatch, llm_provider="not-a-provider")
    assert get_llm_provider(app_data) is forced

    set_llm_provider_override(None)
    assert llm_factory._cached_provider is None


def test_settings_repr_masks_api_keys() -> None:
    configured = Settings(
        _env_file=None,
        gemini_api_key=FAKE_KEY,
        openrouter_api_key=FAKE_KEY,
        groq_api_key=FAKE_KEY,
        openai_compatible_api_key=FAKE_KEY,
        anthropic_api_key=FAKE_KEY,
    )
    assert FAKE_KEY not in repr(configured)
    assert FAKE_KEY not in str(configured.model_dump())
