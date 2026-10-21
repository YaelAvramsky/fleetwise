"""ScriptedProvider final replies (AGENT-09): the reply must describe what the
current turn did. Regression for a bug found by the browser E2E suite: after an
escalation the reply was built from an *older* compare result, so it repeated
the alternative's net that BR-11 withholds while the rep question is open (X9),
and never said the rep was asked."""

from __future__ import annotations

import json

from app.agent.llm_port import LLMMessage, ToolCall
from app.agent.providers.scripted import ScriptedProvider
from app.agent.tools import TOOL_SPECS
from app.app_data import AppData

EARLIER_COMPARE = {
    "missingFields": [],
    "profileConsistency": "consistent",
    "todayNetDisplay": 11032,
    "alternatives": [
        {
            "choice": "CAR-10",
            "label": "ATTO 3 (2025)",
            "eligible": True,
            "netDisplay": 11693,
            "diffDisplay": 661,
            "explanation": "",
        }
    ],
}


def _tool_turn(
    call_id: str, name: str, args: dict[str, object], result: dict[str, object]
) -> list[LLMMessage]:
    return [
        LLMMessage(role="assistant", tool_call=ToolCall(id=call_id, name=name, arguments=args)),
        LLMMessage(
            role="tool",
            tool_call_id=call_id,
            tool_name=name,
            content=json.dumps(result, ensure_ascii=False),
        ),
    ]


def _history_with_compare(compare_result: dict[str, object]) -> list[LLMMessage]:
    return [
        LLMMessage(role="user", content="מעניין אותי ATTO 3"),
        *_tool_turn("c1", "compare", {"choices": ["CAR-10"]}, compare_result),
        LLMMessage(role="assistant", content="תשובה קודמת"),
    ]


def _reply(app_data: AppData, messages: list[LLMMessage]) -> str:
    response = ScriptedProvider(app_data).complete(system="", messages=messages, tools=TOOL_SPECS)
    assert response.tool_call is None
    return response.text or ""


def test_after_an_escalation_the_reply_says_the_rep_was_asked(app_data: AppData) -> None:
    messages = [
        *_history_with_compare(EARLIER_COMPARE),
        LLMMessage(role="user", content="ההשתתפות לא נכונה, זו טעות"),
        *_tool_turn(
            "c2",
            "ask_representative",
            {"kind": "participation_amount", "target": {"scenario": "alt:CAR-10"}},
            {"status": "created", "kind": "participation_amount", "blocking": True},
        ),
    ]

    text = _reply(app_data, messages)

    assert "שאלתי את הנציג" in text
    assert "11693" not in text  # BR-11: the disputed alternative's net stays withheld


def test_missing_employee_number_points_to_the_field(app_data: AppData) -> None:
    messages = [
        *_history_with_compare({**EARLIER_COMPARE, "missingFields": ["current_situation"]}),
        LLMMessage(role="user", content="לא יודע את הפרטים האלה"),
        *_tool_turn(
            "c2",
            "ask_representative",
            {"kind": "vehicle_identification"},
            {"error": "MISSING_REP_CONTACT", "message": "חסר מספר עובד/ת"},
        ),
    ]

    assert "מספר העובד" in _reply(app_data, messages)


def test_an_ambiguous_search_asks_to_narrow_in_hebrew(app_data: AppData) -> None:
    messages = [
        *_history_with_compare({**EARLIER_COMPARE, "missingFields": ["current_situation"]}),
        LLMMessage(role="user", content="הרכב שלי לא מהקטלוג, MAZDA שנת 2025"),
        *_tool_turn(
            "c2",
            "resolve_current_vehicle",
            {"commercialName": "MAZDA", "regYear": "2025"},
            {"status": "ambiguous", "distinguishingAttributes": ["listPrice", "valueOfUse"]},
        ),
    ]

    text = _reply(app_data, messages)

    assert "יש כמה רכבים תואמים" in text
    assert "מחיר המחירון" in text and "שווי השימוש מהתלוש" in text
    assert "listPrice" not in text and "valueOfUse" not in text


def test_a_turn_without_tool_calls_still_answers_from_the_last_comparison(
    app_data: AppData,
) -> None:
    messages = [
        *_history_with_compare({**EARLIER_COMPARE, "missingFields": ["base_salary"]}),
        LLMMessage(role="user", content="שלום"),
    ]

    assert _reply(app_data, messages) == "מה שכר הבסיס החודשי שלך?"
