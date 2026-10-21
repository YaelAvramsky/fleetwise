"""One live provider for every vendor that exposes an OpenAI-compatible Chat
Completions endpoint with function calling - Gemini, OpenRouter and Groq
(PLAN.md Phase 11a), or any endpoint set in ``OPENAI_COMPATIBLE_BASE_URL``.
Which vendor it talks to is pure configuration (base URL, key, model), chosen
in ``llm_factory.py``.

Talks plain HTTP through ``httpx`` rather than the ``openai`` SDK so Gemini's
non-standard ``tool_calls[i].extra_content`` (its thought signature) survives
the round trip, and so no new dependency is needed.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx

from app.agent.llm_port import LLMError, LLMMessage, LLMResponse, ToolCall, ToolSpec

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_BACKOFF_SECONDS = (0.5, 1.0)
_MAX_RETRIES = len(_BACKOFF_SECONDS)
# A longer Retry-After (typically a free-tier quota window) fails fast to the
# Hebrew fallback instead of holding the turn lease (AGENT-12, PER-05).
_MAX_RETRY_AFTER_SECONDS = 5.0


def _to_openai_messages(system: str, messages: list[LLMMessage]) -> list[dict[str, Any]]:
    # No message carries a "name" field: Groq rejects messages[].name with a 400.
    result: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in messages:
        if message.role == "user":
            result.append({"role": "user", "content": message.content or ""})
        elif message.role == "assistant":
            if message.tool_call is not None:
                call = message.tool_call
                entry: dict[str, Any] = {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                if call.provider_extra is not None:
                    entry["extra_content"] = call.provider_extra
                result.append({"role": "assistant", "content": None, "tool_calls": [entry]})
            else:
                result.append({"role": "assistant", "content": message.content or ""})
        elif message.role == "tool":
            result.append(
                {
                    "role": "tool",
                    "tool_call_id": message.tool_call_id or "",
                    "content": message.content or "",
                }
            )
    return result


def _to_openai_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
        }
        for t in tools
    ]


class OpenAICompatibleProvider:
    """Implements ``LLMPort`` structurally (see ``llm_port.py``). Errors never
    carry the response body, headers or API key - only the vendor name, the
    HTTP status or exception type (SEC-04, SEC-06)."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_tokens: int,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.name = name
        self.model = model
        self._max_tokens = max_tokens
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_seconds,
            transport=transport,
        )

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "messages": _to_openai_messages(system, messages),
        }
        if tools:
            payload["tools"] = _to_openai_tools(tools)
        return self._parse_response(self._post(payload))

    def _post(self, payload: dict[str, Any]) -> Any:
        for attempt in range(_MAX_RETRIES + 1):
            try:
                response = self._client.post("chat/completions", json=payload)
            except httpx.TimeoutException as exc:
                # Not retried: a timeout has already spent the whole per-call budget.
                self._log_failure(type(exc).__name__, attempt)
                raise LLMError(f"{self.name} request timed out") from exc
            except httpx.TransportError as exc:
                self._log_failure(type(exc).__name__, attempt)
                if attempt < _MAX_RETRIES:
                    self._sleep(_BACKOFF_SECONDS[attempt])
                    continue
                raise LLMError(f"{self.name} transport error: {type(exc).__name__}") from exc

            if response.is_success:
                try:
                    return response.json()
                except ValueError as exc:
                    self._log_failure("invalid JSON body", attempt)
                    raise LLMError(f"{self.name} returned a non-JSON body") from exc

            self._log_failure(f"HTTP {response.status_code}", attempt)
            if response.status_code in _RETRYABLE_STATUS and attempt < _MAX_RETRIES:
                delay = self._retry_delay(response, attempt)
                if delay is not None:
                    self._sleep(delay)
                    continue
            raise LLMError(f"{self.name} HTTP {response.status_code}")
        raise AssertionError("unreachable")  # pragma: no cover

    @staticmethod
    def _retry_delay(response: httpx.Response, attempt: int) -> float | None:
        retry_after = response.headers.get("retry-after")
        if retry_after is None:
            return _BACKOFF_SECONDS[attempt]
        try:
            seconds = float(retry_after)
        except ValueError:
            return _BACKOFF_SECONDS[attempt]
        if seconds > _MAX_RETRY_AFTER_SECONDS:
            return None
        return max(seconds, 0.0)

    def _log_failure(self, error: str, attempt: int) -> None:
        logger.warning(
            "LLM call failed: provider=%s model=%s error=%s attempt=%d/%d",
            self.name,
            self.model,
            error,
            attempt + 1,
            _MAX_RETRIES + 1,
        )

    def _parse_response(self, body: Any) -> LLMResponse:
        try:
            message = body["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.name} returned a response with no message") from exc
        if not isinstance(message, dict):
            raise LLMError(f"{self.name} returned a malformed message")

        tool_calls = message.get("tool_calls") or []
        if tool_calls:
            # Strict alternation (llm_port.py, AGENT-03): one call per step,
            # same as the Anthropic adapter - any further parallel calls are dropped.
            return LLMResponse(tool_call=self._parse_tool_call(tool_calls[0]))

        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return LLMResponse(text=content)
        raise LLMError(f"{self.name} returned neither text nor a tool call")

    def _parse_tool_call(self, raw: Any) -> ToolCall:
        function = raw.get("function") if isinstance(raw, dict) else None
        if not isinstance(function, dict):
            raise LLMError(f"{self.name} returned a tool call with no function")
        name = function.get("name")
        if not isinstance(name, str) or not name:
            raise LLMError(f"{self.name} returned a tool call with no function name")

        raw_arguments = function.get("arguments")
        if raw_arguments is None or raw_arguments == "":
            arguments: Any = {}
        elif isinstance(raw_arguments, str):
            try:
                arguments = json.loads(raw_arguments)
            except json.JSONDecodeError as exc:
                raise LLMError(f"{self.name} returned tool arguments that are not JSON") from exc
        else:
            arguments = raw_arguments
        if not isinstance(arguments, dict):
            raise LLMError(f"{self.name} returned tool arguments that are not an object")

        call_id = raw.get("id")
        if not isinstance(call_id, str) or not call_id:
            call_id = f"call-{uuid.uuid4().hex}"
        extra = raw.get("extra_content")
        return ToolCall(
            id=call_id,
            name=name,
            arguments=arguments,
            provider_extra=extra if isinstance(extra, dict) else None,
        )
