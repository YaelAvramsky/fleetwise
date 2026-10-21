"""The live provider (A22, AGENT-09 default): maps this project's provider-
agnostic ``LLMPort`` shapes onto the Anthropic Messages API's tool-use
format. Never imported eagerly by anything that must work offline - the
scripted suite never instantiates this class (``llm_factory.py`` only builds
it when ``settings.llm_provider == "anthropic"``).
"""

from __future__ import annotations

from typing import Any

import anthropic

from app.agent.llm_port import LLMError, LLMMessage, LLMResponse, ToolCall, ToolSpec


def _to_anthropic_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "user":
            result.append({"role": "user", "content": message.content or ""})
        elif message.role == "assistant":
            if message.tool_call is not None:
                result.append(
                    {
                        "role": "assistant",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": message.tool_call.id,
                                "name": message.tool_call.name,
                                "input": message.tool_call.arguments,
                            }
                        ],
                    }
                )
            else:
                result.append({"role": "assistant", "content": message.content or ""})
        elif message.role == "tool":
            result.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": message.tool_call_id,
                            "content": message.content or "",
                        }
                    ],
                }
            )
    return result


class AnthropicProvider:
    """Implements ``LLMPort`` structurally (see ``llm_port.py``)."""

    def __init__(
        self, *, api_key: str, model: str, timeout_seconds: float = 20.0, max_tokens: int = 1024
    ) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds)
        self._model = model
        self._max_tokens = max_tokens

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": _to_anthropic_messages(messages),
        }
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]

        try:
            response = self._client.messages.create(**kwargs)
        except Exception as exc:  # SEC-06: never let a provider failure surface as a 500
            raise LLMError(f"Anthropic API call failed: {exc}") from exc

        tool_use = next((b for b in response.content if b.type == "tool_use"), None)
        if tool_use is not None:
            return LLMResponse(
                tool_call=ToolCall(
                    id=tool_use.id, name=tool_use.name, arguments=dict(tool_use.input)
                )
            )
        text_block = next((b for b in response.content if b.type == "text"), None)
        return LLMResponse(text=text_block.text if text_block is not None else "")
