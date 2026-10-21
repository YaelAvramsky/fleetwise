"""Representative screen continuity (UIR-01..05, UIE-06, AGENT-07): for each
structured question kind, the question is created by the real agent turn
(scripted provider, no network), answered through the rep API exactly as the
rep screen calls it, and the employee's ``GET /conversations/{id}`` then shows
the recomputed comparison, the ``rep_answer`` source label, the rep's own
answer in the transcript, and exactly one follow-up - identically on a refresh.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import REP_CONTACT_SENT_TEXT
from tests.api.conftest import REP_HEADERS

pytestmark = pytest.mark.postgres

NOA_PROFILE_TEXT = (
    "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
    "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים"
)
SALARY_MARKERS = ("18500", "18,500", "baseSalary", "pensionRatePercent", "creditPoints")


def _create(client: TestClient) -> str:
    response = client.post("/api/conversations")
    assert response.status_code == 201
    return str(response.json()["id"])


def _send(client: TestClient, conv_id: str, text: str) -> dict[str, Any]:
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def _single_open_question(body: dict[str, Any], kind: str) -> str:
    assert body["status"] == "waiting_for_rep"
    questions = [q for q in body["openQuestions"] if q["kind"] == kind]
    assert len(questions) == 1, body["openQuestions"]
    return str(questions[0]["id"])


def _rep_detail(client: TestClient, question_id: str) -> dict[str, Any]:
    listed = client.get("/api/rep/questions", headers=REP_HEADERS)
    assert listed.status_code == 200
    assert any(q["id"] == question_id for q in listed.json())
    detail = client.get(f"/api/rep/questions/{question_id}", headers=REP_HEADERS)
    assert detail.status_code == 200
    body: dict[str, Any] = detail.json()
    serialized = json.dumps(body, ensure_ascii=False)
    for marker in SALARY_MARKERS:
        assert marker not in serialized, marker  # UIR-05 / SEC-02
    return body


def _answer(client: TestClient, question_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"/api/rep/questions/{question_id}/answer", json=payload, headers=REP_HEADERS
    )
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    assert body["status"] == "answered"
    assert body["answeredAt"] is not None
    return body


def _assert_resumed_once(client: TestClient, conv_id: str, question_id: str) -> dict[str, Any]:
    final: dict[str, Any] = client.get(f"/api/conversations/{conv_id}").json()
    assert final["busy"] is False
    assert [q for q in final["openQuestions"] if q["id"] == question_id] == []

    rep_events = [
        m
        for m in final["messages"]
        if m["role"] == "event" and m["content"].get("type") == "rep_answer"
    ]
    assert [e["content"]["questionId"] for e in rep_events] == [question_id]
    follow_ups = [m for m in final["messages"] if m["continuationFor"] == question_id]
    assert len(follow_ups) == 1
    assert follow_ups[0]["role"] == "assistant"

    again = client.get(f"/api/conversations/{conv_id}").json()
    assert again == final  # UIR-04: a refresh returns identical state
    return final


def test_disputed_alternative_participation_resumes_with_the_rep_amount(
    client: TestClient,
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT)
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    before = _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    assert before["alternativeResults"][0]["netDisplay"] == 11693

    escalated = _send(client, conv_id, "ההשתתפות לא נכונה, זו טעות")
    question_id = _single_open_question(escalated, "participation_amount")
    pending = escalated["alternativeResults"][0]
    assert pending["status"] == "pending_rep"
    assert pending["netDisplay"] is None
    assert escalated["today"]["netDisplay"] == 11032  # today stays visible (AGENT-06)

    detail = _rep_detail(client, question_id)
    assert detail["context"] == {
        "scenario": "alt:CAR-10",
        "carLabel": "ATTO 3 (2025)",
        "group": "ג",
    }
    # The rep reads the car's name; the internal id stays in the machine-readable scenario.
    assert detail["questionText"] == "העובד/ת מערער/ת על סכום ההשתתפות עבור ATTO 3 (2025)"
    assert detail["repContact"] is None

    answered = _answer(
        client,
        question_id,
        {"kind": "participation_amount", "answer": {"amount": "350"}, "note": "בתוקף מ-1/1"},
    )
    assert answered["answer"]["amount"] == "350"
    assert answered["answerNote"] == "בתוקף מ-1/1"

    final = _assert_resumed_once(client, conv_id, question_id)
    assert final["status"] == "active"
    alt = final["alternativeResults"][0]
    assert alt["status"] == "ok"
    # Participation is a net-only deduction: 50 more than the catalogue default.
    assert alt["netDisplay"] == 11693 - 50
    assert alt["diffDisplay"] == 661 - 50
    assert alt["facts"]["participation"] == 350
    assert alt["facts"]["participationSource"] == "rep_answer"
    rep_event = next(m for m in final["messages"] if m["content"].get("type") == "rep_answer")
    assert rep_event["content"]["text"] == "סכום ההשתתפות: 350 ₪ · הערה: בתוקף מ-1/1"


def test_re_asking_about_a_car_keeps_the_rep_answered_participation(
    client: TestClient,
) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT)
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    escalated = _send(client, conv_id, "ההשתתפות לא נכונה, זו טעות")
    question_id = _single_open_question(escalated, "participation_amount")
    _answer(client, question_id, {"kind": "participation_amount", "answer": {"amount": "350"}})
    _assert_resumed_once(client, conv_id, question_id)

    again = _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")

    assert again["alternatives"] == [{"choice": "CAR-10", "participationOverride": "350"}]
    alt = again["alternativeResults"][0]
    assert alt["netDisplay"] == 11693 - 50
    assert alt["facts"]["participationSource"] == "rep_answer"


def test_unidentified_current_car_resumes_with_the_rep_vehicle_key(client: TestClient) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT)
    client.put(f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "100001"})

    searched = _send(client, conv_id, "הרכב שלי לא מהקטלוג, MAZDA שנת 2025")
    resolution = next(
        m["content"]["result"]
        for m in reversed(searched["messages"])
        if m["role"] == "tool" and m["content"].get("tool") == "resolve_current_vehicle"
    )
    assert resolution["status"] == "ambiguous"
    assert "current_situation" in searched["missingFields"]

    # The escalation comes in a *later* turn than the failed search.
    escalated = _send(client, conv_id, "לא יודע את הפרטים האלה")
    question_id = _single_open_question(escalated, "vehicle_identification")

    detail = _rep_detail(client, question_id)
    context = detail["context"]
    assert set(context) == {
        "scenario",
        "statedName",
        "statedRegYear",
        "candidateCount",
        "candidates",
    }
    assert (context["statedName"], context["statedRegYear"]) == ("MAZDA", "2025")
    assert context["candidateCount"] >= len(context["candidates"]) > 1
    assert any(
        (c["manufacturerCode"], c["modelCode"]) == ("00588", "00446") for c in context["candidates"]
    )
    assert detail["repContact"] == {"employeeNumber": "100001"}  # Q2: identifying kind

    _answer(
        client,
        question_id,
        {
            "kind": "vehicle_identification",
            "answer": {
                "regYear": "2025",
                "vehicleTypeCode": "1",
                "manufacturerCode": "00588",
                "modelCode": "00446",
            },
        },
    )

    final = _assert_resumed_once(client, conv_id, question_id)
    assert final["status"] == "active"
    assert final["current"]["kind"] == "resolved_vehicle"
    assert final["current"]["modelCode"] == "00446"
    assert final["current"]["identificationSource"] == "rep_answer"
    assert "current_situation" not in final["missingFields"]
    assert "current_participation" in final["missingFields"]  # never guessed

    # The employee then supplies the participation for the same car: the rep's
    # identification label stays, and today is computed from that CSV row.
    patched = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"current": {**final["current"], "participation": "350"}},
    ).json()
    assert patched["current"]["identificationSource"] == "rep_answer"
    assert patched["current"]["participationSource"] == "employee"
    assert patched["today"]["facts"]["valueOfUse"] == 4570


def test_kept_group_conflict_resumes_with_the_rep_group(client: TestClient) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT.replace("קבוצה ג", "קבוצה א"))
    client.put(f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "100001"})
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    compared = _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    assert compared["profileConsistency"] == {"status": "mismatch", "tableGroup": "ג"}
    assert compared["alternativeResults"][0]["eligible"] is None  # no verdict (BR-13)

    escalated = _send(client, conv_id, "זה נכון, תשאירו את הקבוצה")
    question_id = _single_open_question(escalated, "profile_consistency")
    assert escalated["alternativeResults"][0]["status"] == "pending_rep"

    detail = _rep_detail(client, question_id)
    assert detail["context"] == {
        "statedGroup": "א",
        "statedOccupation": "מנהל/ת מוצר",
        "tableGroup": "ג",
    }
    assert detail["repContact"] == {"employeeNumber": "100001"}

    _answer(client, question_id, {"kind": "profile_consistency", "answer": {"group": "ג"}})

    final = _assert_resumed_once(client, conv_id, question_id)
    assert final["status"] == "active"
    assert final["profile"]["group"] == "ג"
    assert final["profile"]["groupSource"] == "rep_answer"
    assert final["profileConsistency"]["status"] == "consistent"
    alt = final["alternativeResults"][0]
    assert (alt["status"], alt["netDisplay"], alt["diffDisplay"]) == ("ok", 11693, 661)


# --- Q2: the employee number sends the question that was waiting for it -----


def _kept_conflict_waiting_for_the_number(client: TestClient) -> str:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT.replace("קבוצה ג", "קבוצה א"))
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")
    held = _send(client, conv_id, "זה נכון, תשאירו את הקבוצה")
    assert held["repContactRequired"] is True
    assert held["openQuestions"] == []
    return conv_id


def _put_number(client: TestClient, conv_id: str) -> None:
    response = client.put(
        f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "100001"}
    )
    assert response.status_code == 204


def test_the_employee_number_sends_the_waiting_question_without_another_message(
    client: TestClient,
) -> None:
    conv_id = _kept_conflict_waiting_for_the_number(client)

    _put_number(client, conv_id)

    sent = client.get(f"/api/conversations/{conv_id}").json()
    question_id = _single_open_question(sent, "profile_consistency")
    assert sent["repContactRequired"] is False
    assert sent["busy"] is False
    assert sent["messages"][-1]["role"] == "assistant"
    assert sent["messages"][-1]["content"]["text"] == REP_CONTACT_SENT_TEXT
    assert sent["alternativeResults"][0]["status"] == "pending_rep"
    assert _rep_detail(client, question_id)["repContact"] == {"employeeNumber": "100001"}

    # Asking again in the chat never sends a second copy.
    again = _send(client, conv_id, "זה נכון, תשאירו את הקבוצה")
    assert [q["id"] for q in again["openQuestions"]] == [question_id]

    _answer(client, question_id, {"kind": "profile_consistency", "answer": {"group": "ג"}})
    final = _assert_resumed_once(client, conv_id, question_id)
    alt = final["alternativeResults"][0]
    assert (alt["status"], alt["netDisplay"], alt["diffDisplay"]) == ("ok", 11693, 661)


def test_the_employee_number_alone_sends_nothing(client: TestClient) -> None:
    conv_id = _create(client)
    _send(client, conv_id, NOA_PROFILE_TEXT)
    before = client.get(f"/api/conversations/{conv_id}").json()

    _put_number(client, conv_id)

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["openQuestions"] == []
    assert after["messages"] == before["messages"]


def test_a_conflict_fixed_before_the_number_arrives_is_not_sent(client: TestClient) -> None:
    conv_id = _kept_conflict_waiting_for_the_number(client)
    fixed = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": {"group": "ג"}}
    )
    assert fixed.status_code == 200
    before = fixed.json()

    _put_number(client, conv_id)

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["openQuestions"] == []
    assert after["messages"] == before["messages"]
    assert after["repContactRequired"] is False
