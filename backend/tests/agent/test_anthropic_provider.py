"""AnthropicProvider (A22, AGENT-09's default live provider). No network call
is made anywhere here - the Anthropic SDK client is monkeypatched so this
runs offline like every other test in the suite."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from app.agent.llm_port import LLMError, LLMMessage, ToolCall, ToolSpec
from app.agent.providers.anthropic_provider import AnthropicProvider, _to_anthropic_messages


@dataclass
class _FakeBlock:
    type: str
    text: str | None = None
    id: str | None = None
    name: str | None = None
    input: dict[str, Any] | None = None


@dataclass
class _FakeResponse:
    content: list[_FakeBlock]


class _FakeMessages:
    def __init__(self, response: _FakeResponse | Exception) -> None:
        self._response = response

    def create(self, **kwargs: Any) -> _FakeResponse:
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class _FakeClient:
    def __init__(self, response: _FakeResponse | Exception) -> None:
        self.messages = _FakeMessages(response)


def _provider_with(response: _FakeResponse | Exception) -> AnthropicProvider:
    provider = AnthropicProvider(api_key="test-key", model="claude-sonnet-5")
    provider._client = _FakeClient(response)  # type: ignore[attr-defined]
    return provider


def test_to_anthropic_messages_converts_every_role() -> None:
    call = ToolCall(id="call-1", name="compare", arguments={"choices": ["CAR-10"]})
    messages = [
        LLMMessage(role="user", content="שלום"),
        LLMMessage(role="assistant", tool_call=call),
        LLMMessage(role="tool", tool_call_id="call-1", tool_name="compare", content="{}"),
        LLMMessage(role="assistant", content="הנה התשובה"),
    ]
    converted = _to_anthropic_messages(messages)
    assert converted[0] == {"role": "user", "content": "שלום"}
    assert converted[1]["content"][0]["type"] == "tool_use"
    assert converted[1]["content"][0]["name"] == "compare"
    assert converted[2]["role"] == "user"
    assert converted[2]["content"][0]["type"] == "tool_result"
    assert converted[3] == {"role": "assistant", "content": "הנה התשובה"}


def test_complete_returns_text_response() -> None:
    provider = _provider_with(_FakeResponse(content=[_FakeBlock(type="text", text="שלום רב")]))
    result = provider.complete(
        system="sys", messages=[LLMMessage(role="user", content="hi")], tools=[]
    )
    assert result.text == "שלום רב"
    assert result.tool_call is None


def test_complete_returns_tool_call_response() -> None:
    block = _FakeBlock(type="tool_use", id="call-7", name="compare", input={"choices": ["CAR-10"]})
    provider = _provider_with(_FakeResponse(content=[block]))
    result = provider.complete(
        system="sys",
        messages=[LLMMessage(role="user", content="hi")],
        tools=[ToolSpec(name="compare", description="d", parameters={})],
    )
    assert result.tool_call is not None
    assert result.tool_call.name == "compare"
    assert result.tool_call.arguments == {"choices": ["CAR-10"]}


def test_provider_failure_is_wrapped_as_llm_error() -> None:
    provider = _provider_with(RuntimeError("boom"))
    with pytest.raises(LLMError):
        provider.complete(system="sys", messages=[LLMMessage(role="user", content="hi")], tools=[])
