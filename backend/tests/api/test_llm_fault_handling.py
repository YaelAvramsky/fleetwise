"""SEC-06: LLM failure, timeout and malformed tool-call handling, by fault
injection into the offline ScriptedProvider (no network). Whatever the LLM
does, the employee gets a Hebrew reply or a Hebrew error envelope, the
conversation is never left locked, and the deterministic screen path keeps
computing without the LLM."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from itertools import count
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.continuation import FALLBACK_TEMPLATE_TEXT
from app.agent.llm_factory import set_llm_provider_override
from app.agent.llm_port import LLMError, LLMResponse, ToolCall
from app.agent.orchestrator import (
    LLM_UNAVAILABLE_TEXT,
    STEP_CAP_FALLBACK_TEXT,
    TURN_BUDGET_FALLBACK_TEXT,
)
from app.agent.sweeper import sweep_once
from app.api.errors import INTERNAL_ERROR_MESSAGE
from app.settings import settings
from tests.api.conftest import REP_HEADERS
from tests.api.faults import FaultInjectingProvider

pytestmark = pytest.mark.postgres

NOA_PROFILE = (
    "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
    "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים"
)
NOA_TODAY = "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300"


@pytest.fixture
def provider(client: TestClient) -> Iterator[FaultInjectingProvider]:
    fake = FaultInjectingProvider(client.app.state.data)  # type: ignore[attr-defined]
    set_llm_provider_override(fake)
    yield fake
    set_llm_provider_override(None)


def _create(client: TestClient) -> str:
    response = client.post("/api/conversations")
    assert response.status_code == 201
    return str(response.json()["id"])


def _send(client: TestClient, conv_id: str, text: str) -> dict[str, Any]:
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def _last_reply(body: dict[str, Any]) -> str:
    texts = [
        m["content"]["text"]
        for m in body["messages"]
        if m["role"] == "assistant" and "text" in m["content"]
    ]
    return str(texts[-1])


def _tool_results(body: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    return [
        m["content"]["result"]
        for m in body["messages"]
        if m["role"] == "tool" and m["content"]["tool"] == tool
    ]


def test_an_llm_timeout_gets_the_outage_reply_and_frees_the_conversation(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    provider.queue = [LLMError("request timed out")]

    body = _send(client, conv_id, NOA_PROFILE)

    assert _last_reply(body) == LLM_UNAVAILABLE_TEXT
    assert body["busy"] is False
    # The next message is taken at once (no 409 CONVERSATION_BUSY) and answered.
    retried = _send(client, conv_id, NOA_PROFILE)
    assert retried["profile"]["group"] == "ג"


def test_an_outage_mid_turn_keeps_saved_data_and_the_screen_still_computes(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    # update_profile runs (scripted), then the LLM goes down for good.
    provider.queue = [None, LLMError("connection reset")]

    body = _send(client, conv_id, NOA_PROFILE)

    assert _last_reply(body) == LLM_UNAVAILABLE_TEXT
    assert body["profile"]["group"] == "ג"
    assert Decimal(body["profile"]["baseSalary"]) == 18500

    provider.fail_always = True
    calls_before = provider.calls
    current = {"kind": "catalogue_car", "carId": "CAR-09", "confirmedRegYear": "2025",
               "participation": "300"}
    patched = client.patch(f"/api/conversations/{conv_id}/profile", json={"current": current})
    assert patched.status_code == 200
    compared = client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": "CAR-10"}]}
    )
    assert compared.status_code == 200
    result = compared.json()
    assert result["today"]["netDisplay"] == 11032
    assert result["alternativeResults"][0]["netDisplay"] == 11693
    assert result["alternativeResults"][0]["diffDisplay"] == 661
    assert provider.calls == calls_before  # the deterministic path never calls the LLM


def test_an_unknown_tool_is_reported_back_to_the_model(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    provider.queue = [
        LLMResponse(tool_call=ToolCall(id="t1", name="delete_all_data", arguments={})),
        LLMResponse(text="אפשר לפרט מה מעניין אותך?"),
    ]

    body = _send(client, conv_id, "שלום")

    tool_rows = [m for m in body["messages"] if m["role"] == "tool"]
    assert [row["content"]["result"]["error"] for row in tool_rows] == ["UNKNOWN_TOOL"]
    assert _last_reply(body) == "אפשר לפרט מה מעניין אותך?"


def test_malformed_tool_arguments_are_reported_back_not_raised(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    provider.queue = [
        LLMResponse(tool_call=ToolCall(id="t1", name="compare", arguments={"choices": "CAR-10"})),
        LLMResponse(text="מה החלופה שמעניינת אותך?"),
    ]

    body = _send(client, conv_id, "מעניין אותי ATTO 3")

    [result] = _tool_results(body, "compare")
    assert result["error"] == "INVALID_ARGUMENTS"
    assert result["fields"]
    assert body["busy"] is False
    assert body["alternatives"] == []  # nothing half-applied


def test_an_out_of_range_salary_typed_in_chat_is_rejected_by_field(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)

    body = _send(client, conv_id, "קבוצה ג, בסיס 5000000000")

    [result] = _tool_results(body, "update_profile")
    assert result["error"] == "INVALID_ARGUMENTS"
    assert result["fields"] == ["base_salary"]  # the tool's own parameter name
    assert body["profile"]["baseSalary"] is None


def test_an_unexpected_provider_crash_is_a_hebrew_500_that_stores_nothing(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    lenient = TestClient(client.app, raise_server_exceptions=False)
    conv_id = _create(client)
    provider.queue = [RuntimeError("provider bug while reading base 18500")]

    response = lenient.post(f"/api/conversations/{conv_id}/messages", json={"text": NOA_PROFILE})

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": INTERNAL_ERROR_MESSAGE, "details": {}}
    }
    assert "18500" not in response.text
    state = client.get(f"/api/conversations/{conv_id}").json()
    assert state["messages"] == []
    assert state["busy"] is False
    # The lease was released: the retry is answered, not refused with 409.
    assert _send(client, conv_id, NOA_PROFILE)["profile"]["group"] == "ג"


def test_a_turn_stops_calling_the_llm_once_its_time_budget_is_spent(
    client: TestClient, provider: FaultInjectingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    conv_id = _create(client)
    # Each clock read advances 31 s: the first LLM call starts in budget (60 s),
    # the second would start at 62 s.
    clock = count(start=0, step=31)
    monkeypatch.setattr("app.agent.orchestrator.monotonic", lambda: next(clock))

    body = _send(client, conv_id, NOA_PROFILE)

    assert _last_reply(body) == TURN_BUDGET_FALLBACK_TEXT
    assert provider.calls == 1
    assert body["profile"]["group"] == "ג"  # the call that ran in budget was kept


def test_the_step_cap_ends_a_turn_that_never_stops_calling_tools(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    steps = settings.agent_max_tool_steps
    provider.queue = [
        LLMResponse(tool_call=ToolCall(id=f"s{i}", name="list_catalogue", arguments={}))
        for i in range(steps)
    ]

    body = _send(client, conv_id, "תראי לי את הקטלוג")

    assert _last_reply(body) == STEP_CAP_FALLBACK_TEXT
    assert len(_tool_results(body, "list_catalogue")) == steps


def test_an_empty_reply_counts_as_an_unusable_answer(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    provider.queue = [LLMResponse(text="   ")]

    body = _send(client, conv_id, "שלום")

    assert _last_reply(body) == LLM_UNAVAILABLE_TEXT


def _child_age_limit(client: TestClient) -> int:
    return int(client.app.state.data.rules.familyTrack.childMaxAge)  # type: ignore[attr-defined]


def test_a_reply_naming_the_configured_child_age_limit_needs_no_guard_retry(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    # Live Gemini asks "how many children up to age 23", as the system prompt
    # tells it to; the guard used to reject 23 and spend a retry call on it.
    conv_id = _create(client)
    question = f"כמה ילדים עד גיל {_child_age_limit(client)} יש לך?"
    provider.queue = [LLMResponse(text=question)]
    provider.calls = 0

    body = _send(client, conv_id, "שלום")

    assert _last_reply(body) == question
    assert provider.calls == 1


def test_a_follow_up_naming_the_configured_child_age_limit_is_shown(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)
    _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    escalated = _send(client, conv_id, "ההשתתפות לא נכונה, זו טעות")
    [question] = escalated["openQuestions"]

    follow_up = (
        f"הנציג/ה עדכן/ה את ההשתתפות. אם יש לך ילדים עד גיל {_child_age_limit(client)}, "
        "אפשר לבדוק גם את המסלול המשפחתי."
    )
    provider.queue = [LLMResponse(text=follow_up)]
    answered = client.post(
        f"/api/rep/questions/{question['id']}/answer",
        headers=REP_HEADERS,
        json={"kind": "participation_amount", "answer": {"amount": "350"}},
    )
    assert answered.status_code == 200

    final = client.get(f"/api/conversations/{conv_id}").json()
    follow_ups = [m for m in final["messages"] if m["continuationFor"] == question["id"]]
    assert [m["content"]["text"] for m in follow_ups] == [follow_up]


def test_a_follow_up_that_keeps_failing_ends_with_the_template_exactly_once(
    client: TestClient, provider: FaultInjectingProvider
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, NOA_TODAY)
    _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    escalated = _send(client, conv_id, "ההשתתפות לא נכונה, זו טעות")
    [question] = escalated["openQuestions"]

    provider.fail_always = True
    provider.calls = 0
    answered = client.post(
        f"/api/rep/questions/{question['id']}/answer",
        headers=REP_HEADERS,
        json={"kind": "participation_amount", "answer": {"amount": "350"}},
    )
    assert answered.status_code == 200

    # The recompute does not wait for the LLM (AGENT-07).
    state = client.get(f"/api/conversations/{conv_id}").json()
    assert state["alternativeResults"][0]["netDisplay"] == 11693 - 50

    app_state = client.app.state  # type: ignore[attr-defined]
    for _ in range(settings.max_continuation_attempts):
        sweep_once(app_state.session_factory, app_state.data)

    final = client.get(f"/api/conversations/{conv_id}").json()
    follow_ups = [m for m in final["messages"] if m["continuationFor"] == question["id"]]
    assert [m["content"]["text"] for m in follow_ups] == [FALLBACK_TEMPLATE_TEXT]
    assert provider.calls == settings.max_continuation_attempts
    assert final["busy"] is False
