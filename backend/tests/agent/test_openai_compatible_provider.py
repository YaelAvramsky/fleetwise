"""OpenAICompatibleProvider (PLAN.md Phase 11a, LLM-03..06). Every HTTP
exchange goes through ``httpx.MockTransport`` - no network, no real key."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.agent.llm_port import LLMError, LLMMessage, ToolCall, ToolSpec
from app.agent.providers.openai_compatible import OpenAICompatibleProvider

FAKE_KEY = "test-key-0123456789-not-real"
BASE_URL = "https://llm.example.test/v1/"
TOOLS = [
    ToolSpec(
        name="compare",
        description="d",
        parameters={"type": "object", "properties": {"choices": {"type": "array"}}},
    )
]
Handler = Callable[[httpx.Request], httpx.Response]


def _completion(message: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"index": 0, "message": message}]})


def _text(content: str) -> httpx.Response:
    return _completion({"role": "assistant", "content": content})


def _tool_call(
    name: str = "compare",
    arguments: Any = '{"choices": ["CAR-10"]}',
    call_id: Any = "call-1",
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
        **extra,
    }


class _Recorder:
    """Replays queued responses (or raises queued exceptions) and records
    every request the provider sends."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self._queue = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def _provider(recorder: _Recorder, sleeps: list[float] | None = None) -> OpenAICompatibleProvider:
    sleep_log = sleeps if sleeps is not None else []
    return OpenAICompatibleProvider(
        name="groq",
        base_url=BASE_URL,
        api_key=FAKE_KEY,
        model="test-model",
        timeout_seconds=5.0,
        max_tokens=321,
        transport=httpx.MockTransport(recorder),
        sleep=sleep_log.append,
    )


def _complete(provider: OpenAICompatibleProvider, tools: list[ToolSpec] | None = None) -> Any:
    return provider.complete(
        system="sys", messages=[LLMMessage(role="user", content="שלום")], tools=tools or []
    )


def test_request_shape_auth_and_every_role_mapping() -> None:
    recorder = _Recorder(_text("הנה"))
    call = ToolCall(id="call-1", name="compare", arguments={"choices": ["CAR-10"]})
    _provider(recorder).complete(
        system="מערכת",
        messages=[
            LLMMessage(role="user", content="שלום"),
            LLMMessage(role="assistant", tool_call=call),
            LLMMessage(role="tool", tool_call_id="call-1", tool_name="compare", content="{}"),
            LLMMessage(role="assistant", content="תשובה"),
            LLMMessage(role="user", content="עוד"),
        ],
        tools=TOOLS,
    )

    request = recorder.requests[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}chat/completions"
    assert request.headers["Authorization"] == f"Bearer {FAKE_KEY}"

    body = recorder.body()
    assert body["model"] == "test-model"
    assert body["max_tokens"] == 321
    assert "temperature" not in body
    assert body["messages"] == [
        {"role": "system", "content": "מערכת"},
        {"role": "user", "content": "שלום"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "compare", "arguments": '{"choices": ["CAR-10"]}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call-1", "content": "{}"},
        {"role": "assistant", "content": "תשובה"},
        {"role": "user", "content": "עוד"},
    ]
    # Groq rejects messages[].name with a 400.
    assert all("name" not in m for m in body["messages"])
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "compare",
                "description": "d",
                "parameters": {"type": "object", "properties": {"choices": {"type": "array"}}},
            },
        }
    ]


def test_hebrew_tool_arguments_are_sent_unescaped() -> None:
    recorder = _Recorder(_text("ok"))
    call = ToolCall(id="c", name="update_profile", arguments={"occupation": "מפתח/ת תוכנה"})
    _provider(recorder).complete(
        system="s", messages=[LLMMessage(role="assistant", tool_call=call)], tools=[]
    )
    sent = recorder.body()["messages"][1]["tool_calls"][0]["function"]["arguments"]
    assert "מפתח/ת תוכנה" in sent


def test_tools_are_omitted_when_empty() -> None:
    recorder = _Recorder(_text("ok"))
    _complete(_provider(recorder))
    assert "tools" not in recorder.body()


def test_text_reply() -> None:
    result = _complete(_provider(_Recorder(_text("שלום רב"))))
    assert result.text == "שלום רב"
    assert result.tool_call is None


def test_tool_call_reply_parses_json_string_arguments() -> None:
    reply = _completion({"role": "assistant", "content": None, "tool_calls": [_tool_call()]})
    result = _complete(_provider(_Recorder(reply)), TOOLS)
    expected = ToolCall(id="call-1", name="compare", arguments={"choices": ["CAR-10"]})
    assert result.tool_call == expected
    assert result.text is None


def test_tool_call_wins_over_text_and_only_the_first_call_is_used() -> None:
    reply = _completion(
        {
            "role": "assistant",
            "content": "רגע, בודקת",
            "tool_calls": [_tool_call(call_id="a"), _tool_call(name="list_catalogue", call_id="b")],
        }
    )
    result = _complete(_provider(_Recorder(reply)), TOOLS)
    assert result.tool_call is not None
    assert result.tool_call.id == "a"
    assert result.tool_call.name == "compare"


@pytest.mark.parametrize("arguments", ["", None, "{}", {}])
def test_empty_arguments_become_an_empty_object(arguments: Any) -> None:
    reply = _completion({"role": "assistant", "tool_calls": [_tool_call(arguments=arguments)]})
    result = _complete(_provider(_Recorder(reply)), TOOLS)
    assert result.tool_call is not None
    assert result.tool_call.arguments == {}


@pytest.mark.parametrize("call_id", [None, ""])
def test_missing_tool_call_id_is_generated(call_id: Any) -> None:
    reply = _completion({"role": "assistant", "tool_calls": [_tool_call(call_id=call_id)]})
    result = _complete(_provider(_Recorder(reply)), TOOLS)
    assert result.tool_call is not None
    assert result.tool_call.id.startswith("call-")
    assert len(result.tool_call.id) > len("call-")


def test_gemini_thought_signature_round_trips_within_a_turn() -> None:
    signature = {"google": {"thought_signature": "opaque-sig=="}}
    recorder = _Recorder(
        _completion({"role": "assistant", "tool_calls": [_tool_call(extra_content=signature)]}),
        _text("סיימתי"),
    )
    provider = _provider(recorder)
    messages = [LLMMessage(role="user", content="שלום")]

    first = provider.complete(system="s", messages=messages, tools=TOOLS)
    assert first.tool_call is not None
    assert first.tool_call.provider_extra == signature

    # What the orchestrator does next within the same turn (orchestrator.py).
    messages.append(LLMMessage(role="assistant", tool_call=first.tool_call))
    messages.append(
        LLMMessage(role="tool", tool_call_id=first.tool_call.id, tool_name="compare", content="{}")
    )
    provider.complete(system="s", messages=messages, tools=TOOLS)

    echoed = recorder.body(1)["messages"][2]["tool_calls"][0]
    assert echoed["extra_content"] == signature


def test_no_extra_content_is_sent_when_none_was_received() -> None:
    recorder = _Recorder(_text("ok"))
    call = ToolCall(id="c", name="compare", arguments={})
    _provider(recorder).complete(
        system="s", messages=[LLMMessage(role="assistant", tool_call=call)], tools=[]
    )
    assert "extra_content" not in recorder.body()["messages"][1]["tool_calls"][0]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"error": "x"}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"choices": [{"message": "not-an-object"}]}),
        httpx.Response(200, content=b"<html>not json</html>"),
        _completion({"role": "assistant", "content": None}),
        _completion({"role": "assistant", "content": "   "}),
        _completion({"role": "assistant", "tool_calls": [_tool_call(arguments="{not json")]}),
        _completion({"role": "assistant", "tool_calls": [_tool_call(arguments='["a"]')]}),
        _completion({"role": "assistant", "tool_calls": [_tool_call(arguments=7)]}),
        _completion({"role": "assistant", "tool_calls": [_tool_call(name="")]}),
        _completion({"role": "assistant", "tool_calls": [{"id": "x"}]}),
        _completion({"role": "assistant", "tool_calls": ["not-an-object"]}),
    ],
    ids=[
        "no-choices",
        "no-choices-key",
        "body-is-list",
        "message-not-object",
        "non-json-body",
        "null-content",
        "blank-content",
        "arguments-not-json",
        "arguments-not-object",
        "arguments-wrong-type",
        "empty-function-name",
        "no-function",
        "tool-call-not-object",
    ],
)
def test_malformed_replies_raise_llm_error(response: httpx.Response) -> None:
    recorder = _Recorder(response)
    with pytest.raises(LLMError):
        _complete(_provider(recorder), TOOLS)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_client_errors_are_not_retried(status: int) -> None:
    recorder = _Recorder(httpx.Response(status, json={"error": {"message": "bad"}}))
    sleeps: list[float] = []
    with pytest.raises(LLMError, match=f"HTTP {status}"):
        _complete(_provider(recorder, sleeps))
    assert len(recorder.requests) == 1
    assert sleeps == []


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_transient_status_is_retried_with_backoff(status: int) -> None:
    recorder = _Recorder(httpx.Response(status), httpx.Response(status), _text("ok"))
    sleeps: list[float] = []
    result = _complete(_provider(recorder, sleeps))
    assert result.text == "ok"
    assert len(recorder.requests) == 3
    assert sleeps == [0.5, 1.0]


def test_short_retry_after_is_honoured() -> None:
    recorder = _Recorder(httpx.Response(429, headers={"Retry-After": "2"}), _text("ok"))
    sleeps: list[float] = []
    assert _complete(_provider(recorder, sleeps)).text == "ok"
    assert sleeps == [2.0]


def test_long_retry_after_fails_fast() -> None:
    recorder = _Recorder(httpx.Response(429, headers={"Retry-After": "60"}))
    sleeps: list[float] = []
    with pytest.raises(LLMError, match="HTTP 429"):
        _complete(_provider(recorder, sleeps))
    assert len(recorder.requests) == 1
    assert sleeps == []


def test_unparseable_retry_after_uses_backoff() -> None:
    recorder = _Recorder(
        httpx.Response(503, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), _text("ok")
    )
    sleeps: list[float] = []
    assert _complete(_provider(recorder, sleeps)).text == "ok"
    assert sleeps == [0.5]


def test_retries_are_capped() -> None:
    recorder = _Recorder(httpx.Response(503), httpx.Response(503), httpx.Response(503))
    with pytest.raises(LLMError, match="HTTP 503"):
        _complete(_provider(recorder))
    assert len(recorder.requests) == 3


@pytest.mark.parametrize(
    "timeout", [httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"), httpx.WriteTimeout("slow")]
)
def test_timeouts_are_not_retried(timeout: Exception) -> None:
    recorder = _Recorder(timeout)
    sleeps: list[float] = []
    with pytest.raises(LLMError, match="timed out"):
        _complete(_provider(recorder, sleeps))
    assert len(recorder.requests) == 1
    assert sleeps == []


def test_connection_errors_are_retried_then_succeed() -> None:
    recorder = _Recorder(httpx.ConnectError("refused"), _text("ok"))
    sleeps: list[float] = []
    assert _complete(_provider(recorder, sleeps)).text == "ok"
    assert sleeps == [0.5]


def test_persistent_connection_errors_raise_llm_error() -> None:
    recorder = _Recorder(*(httpx.ConnectError("refused") for _ in range(3)))
    with pytest.raises(LLMError, match="ConnectError"):
        _complete(_provider(recorder))
    assert len(recorder.requests) == 3


def test_key_and_response_body_never_reach_errors_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    leaky_body = {"error": {"message": f"invalid key {FAKE_KEY} for prompt שכר 18,500"}}
    recorder = _Recorder(httpx.Response(401, json=leaky_body))
    with caplog.at_level(logging.DEBUG), pytest.raises(LLMError) as excinfo:
        _complete(_provider(recorder))

    assert FAKE_KEY not in str(excinfo.value)
    assert "18,500" not in str(excinfo.value)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert FAKE_KEY not in logged
    assert "18,500" not in logged
    assert "provider=groq model=test-model error=HTTP 401" in logged
