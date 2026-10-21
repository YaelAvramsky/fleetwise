"""Provider-agnostic LLM boundary (AGENT-09, D1). The orchestrator, tools and
guard modules depend only on this protocol - swapping ``ScriptedProvider`` for
``AnthropicProvider`` or ``OpenAICompatibleProvider`` (Gemini, OpenRouter,
Groq or a custom endpoint) touches no other file in ``app/agent``.

A turn is modelled as a strict alternation: the model either returns final
text, or exactly one tool call that the orchestrator must execute before
calling the model again. This is simpler than parallel/multi tool calls and
is enough for every tool in this project (AGENT-03).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema object (type: object, properties, required)


@dataclass(frozen=True, slots=True)
class ToolCall:
    """``provider_extra`` is opaque provider data that must be echoed back
    with this call later in the same turn (Gemini's thought signature, sent
    as ``extra_content``). It is never persisted: the orchestrator re-sends
    this same object within a turn, and Gemini validates signatures for the
    current turn only."""

    id: str
    name: str
    arguments: dict[str, Any]
    provider_extra: dict[str, Any] | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class LLMMessage:
    """One turn in the conversation as the provider sees it.

    - ``role="user"``: ``content`` is the employee's (already redacted) text,
      or a deterministic system-generated event description (continuation).
    - ``role="assistant"``: either ``content`` (final text) or ``tool_call``
      (never both).
    - ``role="tool"``: the result of executing ``tool_call_id``/``tool_name``,
      serialised as a JSON string in ``content``.
    """

    role: Role
    content: str | None = None
    tool_call: ToolCall | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str | None = None
    tool_call: ToolCall | None = None


class LLMError(Exception):
    """Raised by a provider on a timeout, transport failure or malformed
    reply (SEC-06) - the orchestrator catches this and falls back to a
    deterministic template, never lets it reach the employee as a 500."""


class LLMPort(Protocol):
    """Structural interface - a concrete provider needs no inheritance, only
    a matching ``complete`` method (``providers/scripted.py``,
    ``providers/anthropic_provider.py``, ``providers/openai_compatible.py``)."""

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse: ...
