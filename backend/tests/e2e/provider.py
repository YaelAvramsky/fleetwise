"""The LLM provider behind the browser E2E suite (``frontend/e2e``): the offline
ScriptedProvider, plus one deliberate misbehaviour. When the employee's message
in the current turn contains ``FABRICATION_TRIGGER``, it answers with an amount
no tool ever produced - every time, including the guard's regeneration attempt -
so the suite can prove in the browser that SEC-07 replaces it with the Hebrew
template before the employee sees it. Test-only: the shipped ScriptedProvider
never fabricates.
"""

from __future__ import annotations

from collections.abc import Callable

from app.agent.llm_port import LLMMessage, LLMResponse, ToolSpec
from app.agent.providers.scripted import ScriptedProvider
from app.app_data import AppData

FABRICATION_TRIGGER = "כמה זה יוצא בשנה"
FABRICATED_AMOUNT = "7,932"
FABRICATED_REPLY = f"בשנה זה יוצא לך בערך {FABRICATED_AMOUNT} ₪ יותר בנטו."


def _current_turn(messages: list[LLMMessage]) -> list[LLMMessage]:
    """Everything after the previous turn's final reply: the employee's message,
    this turn's tool rows, and any guard correction appended to them."""
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if message.role == "assistant" and message.tool_call is None:
            return messages[i + 1 :]
    return messages


class FabricatingScriptedProvider:
    """Implements ``LLMPort`` structurally. ``app_data`` is a callable because
    the app loads its data in the lifespan, after this provider is installed."""

    def __init__(self, app_data: Callable[[], AppData]) -> None:
        self._app_data = app_data
        self._scripted: ScriptedProvider | None = None

    def complete(
        self, *, system: str, messages: list[LLMMessage], tools: list[ToolSpec]
    ) -> LLMResponse:
        turn = _current_turn(messages)
        if tools and any(
            m.role == "user" and FABRICATION_TRIGGER in (m.content or "") for m in turn
        ):
            return LLMResponse(text=FABRICATED_REPLY)
        if self._scripted is None:
            self._scripted = ScriptedProvider(self._app_data())
        return self._scripted.complete(system=system, messages=messages, tools=tools)
