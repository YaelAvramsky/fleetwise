"""The E2E suite's provider (``tests/e2e/provider.py``): it must fabricate only in
the turn that asks for it - on the guard's retry too - and otherwise behave
exactly like the ScriptedProvider, or the browser tests would prove nothing."""

from __future__ import annotations

from app.agent.guard import check_output_text
from app.agent.llm_port import LLMMessage, ToolCall
from app.agent.tools import TOOL_SPECS
from app.app_data import AppData
from tests.e2e.provider import (
    FABRICATED_REPLY,
    FABRICATION_TRIGGER,
    FabricatingScriptedProvider,
)

PROFILE_TEXT = "קבוצה ג, מנהל/ת מוצר, בסיס 18500, פנסיה 6%"


def _provider(app_data: AppData) -> FabricatingScriptedProvider:
    return FabricatingScriptedProvider(lambda: app_data)


def test_trigger_turn_gets_an_ungrounded_amount(app_data: AppData) -> None:
    messages = [LLMMessage(role="user", content=f"{FABRICATION_TRIGGER}?")]
    response = _provider(app_data).complete(system="", messages=messages, tools=TOOL_SPECS)

    assert response.text == FABRICATED_REPLY
    assert check_output_text(FABRICATED_REPLY, set())


def test_guard_retry_in_the_same_turn_fabricates_again(app_data: AppData) -> None:
    messages = [
        LLMMessage(role="user", content=f"{FABRICATION_TRIGGER}?"),
        LLMMessage(role="user", content="[מערכת: הטקסט נדחה]"),
    ]
    response = _provider(app_data).complete(system="", messages=messages, tools=TOOL_SPECS)

    assert response.text == FABRICATED_REPLY


def test_a_later_turn_is_plain_scripted_behaviour(app_data: AppData) -> None:
    messages = [
        LLMMessage(role="user", content=f"{FABRICATION_TRIGGER}?"),
        LLMMessage(role="assistant", content="תשובה קודמת"),
        LLMMessage(role="user", content=PROFILE_TEXT),
    ]
    response = _provider(app_data).complete(system="", messages=messages, tools=TOOL_SPECS)

    assert isinstance(response.tool_call, ToolCall)
    assert response.tool_call.name == "update_profile"


def test_continuation_calls_are_never_fabricated(app_data: AppData) -> None:
    messages = [LLMMessage(role="user", content=f"{FABRICATION_TRIGGER}?")]
    response = _provider(app_data).complete(system="", messages=messages, tools=[])

    assert response.text == f"{FABRICATION_TRIGGER}?"
