"""SEC-04: a log capture of the whole golden flow - salary chat, comparison,
escalation, the rep's answer and the follow-up - holds IDs and event types
only: no salary figure, net amount, car, occupation or message text. Errors
stay visible: a crash is logged by type, still without its message."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.agent.llm_factory import set_llm_provider_override
from tests.api.conftest import REP_HEADERS
from tests.api.faults import FaultInjectingProvider

pytestmark = pytest.mark.postgres

NOA_PROFILE = (
    "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
    "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים"
)
REP_NOTE = "בתוקף מ-1/1"

FORBIDDEN_IN_LOGS = (
    "18500", "18,500",  # base salary
    "11032", "11,032", "11693", "11,693", "11643", "11,643",  # nets
    "COROLLA", "ATTO",  # cars
    "מנהל/ת מוצר",  # occupation
    "השתתפות",  # any message text
    REP_NOTE,
)


@pytest.fixture
def provider(client: TestClient) -> Iterator[FaultInjectingProvider]:
    fake = FaultInjectingProvider(client.app.state.data)  # type: ignore[attr-defined]
    set_llm_provider_override(fake)
    yield fake
    set_llm_provider_override(None)


def _send(client: TestClient, conv_id: str, text: str) -> dict[str, object]:
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    body: dict[str, object] = response.json()
    return body


def test_the_golden_flow_logs_events_but_no_salary_data_or_text(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="app")

    conv_id = client.post("/api/conversations").json()["id"]
    _send(client, conv_id, NOA_PROFILE)
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    escalated = _send(client, conv_id, "ההשתתפות לא נכונה, זו טעות")
    [question] = escalated["openQuestions"]  # type: ignore[misc]
    answered = client.post(
        f"/api/rep/questions/{question['id']}/answer",
        headers=REP_HEADERS,
        json={"kind": "participation_amount", "answer": {"amount": "350"}, "note": REP_NOTE},
    )
    assert answered.status_code == 200

    logs = caplog.text
    for marker in FORBIDDEN_IN_LOGS:
        assert marker not in logs, marker
    assert logs.count("agent_turn ") == 4
    assert "outcome=reply" in logs
    assert f"conversation={conv_id}" in logs
    assert "tools=update_profile,compare" in logs
    assert "continuation_attempt" in logs and "outcome=reply" in logs


def test_a_crash_is_logged_by_type_without_its_message(
    client: TestClient, provider: FaultInjectingProvider, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="app")
    lenient = TestClient(client.app, raise_server_exceptions=False)
    conv_id = client.post("/api/conversations").json()["id"]
    provider.queue = [RuntimeError("could not parse base 18500")]

    response = lenient.post(f"/api/conversations/{conv_id}/messages", json={"text": NOA_PROFILE})

    assert response.status_code == 500
    assert "unhandled_error method=POST" in caplog.text
    assert "error=RuntimeError" in caplog.text
    assert "18500" not in caplog.text
