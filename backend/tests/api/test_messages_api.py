"""POST /api/conversations/{id}/messages (AGENT-01..11, Phase 5), driven by
the offline ScriptedProvider (LLM_PROVIDER=scripted - the default, so no
network call happens anywhere in this file). Each scripted conversation
reproduces one of the six §10 reference employees end to end: free-text
messages in, the same net/diff the domain engine's own golden tests assert,
out - proving the agent layer adds no drift on top of Phase 3's numbers.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import REP_HEADERS

pytestmark = pytest.mark.postgres


def _create(client: TestClient) -> str:
    response = client.post("/api/conversations")
    assert response.status_code == 201
    return response.json()["id"]  # type: ignore[no-any-return]


def _send(client: TestClient, conv_id: str, text: str) -> dict:
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    assert response.status_code == 200, response.json()
    return response.json()  # type: ignore[no-any-return]


def _last_assistant_text(body: dict) -> str:
    assistant_texts = [
        m["content"]["text"]
        for m in body["messages"]
        if m["role"] == "assistant" and "text" in m["content"]
    ]
    assert assistant_texts, body["messages"]
    return assistant_texts[-1]  # type: ignore[no-any-return]


def _alt(body: dict, choice: str) -> dict:
    alt = next(a for a in body["alternativeResults"] if a["choice"] == choice)
    return alt  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# E-001..E-006: the six §10 reference employees, driven purely by chat.
# ---------------------------------------------------------------------------


def test_e001_noa_levi_corolla_cross_to_atto3(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים",
    )
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    body = _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")

    assert body["today"]["netDisplay"] == 11032
    alt = _alt(body, "CAR-10")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 11693
    assert alt["diffDisplay"] == 661
    assert body["status"] == "active"
    assert body["busy"] is False
    # The chat reply formats amounts like the table, and the guard accepts them.
    reply = _last_assistant_text(body)
    assert "היום: נטו 11,032 ₪" in reply
    assert "ATTO 3 (2025): נטו 11,693 ₪ (הפרש +661 ₪)" in reply


def test_an_occupation_written_in_one_gender_goes_straight_to_the_comparison(
    client: TestClient,
) -> None:
    # A live run: "מנהלת מוצר" was stored as typed, judged "not in the table",
    # and the employee was asked about her group and escalated to the rep.
    conv_id = _create(client)
    profile = _send(
        client,
        conv_id,
        "קבוצה ג, מנהלת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים",
    )
    assert profile["profile"]["occupation"] == "מנהל/ת מוצר"
    assert profile["profileConsistency"]["status"] == "consistent"
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300")
    body = _send(client, conv_id, "מעניין אותי ATTO 3, מה ישתנה בנטו?")

    alt = _alt(body, "CAR-10")
    assert (alt["status"], alt["netDisplay"], alt["diffDisplay"]) == ("ok", 11693, 661)
    assert body["openQuestions"] == []


def test_e002_david_cohen_niro_to_carnival_family_track(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 0%, 2.25 נקודות זיכוי, 5 ילדים",
    )
    _send(client, conv_id, "היום יש לי NIRO, שנת 2025, השתתפות 250")
    body = _send(client, conv_id, "אני רוצה לבדוק CARNIVAL במסלול ברוכת ילדים")

    assert body["today"]["netDisplay"] == 8600
    alt = _alt(body, "CAR-19")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 5078
    assert alt["diffDisplay"] == -3522
    reply = _last_assistant_text(body)
    assert "היום: נטו 8,600 ₪" in reply
    assert "נטו 5,078 ₪ (הפרש -3,522 ₪)" in reply


def test_e003_rachel_friedman_waiver_to_mg4(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ב, מפתח/ת תוכנה, בסיס 21000, עמלות 0, בונוס 0, פנסיה 6.5%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 0 ילדים",
    )
    _send(client, conv_id, "היום אני בויתור, אחזקת רכב 1500")
    body = _send(client, conv_id, "מעניין אותי MG4 החשמלי")

    assert body["today"]["netDisplay"] == 15047
    alt = _alt(body, "CAR-06")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 13109
    assert alt["diffDisplay"] == -1938


def test_e004_yossi_mizrahi_tucson_to_ev3(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ג, מנהל/ת אזור מכירות, בסיס 16000, עמלות 3000, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 3 ילדים",
    )
    _send(client, conv_id, "היום יש לי TUCSON, שנת 2025, השתתפות 400")
    body = _send(client, conv_id, "מעניין אותי EV3 החשמלי")

    assert body["today"]["netDisplay"] == 10693
    alt = _alt(body, "CAR-11")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 11900
    assert alt["diffDisplay"] == 1207
    assert "נטו 11,900 ₪ (הפרש +1,207 ₪)" in _last_assistant_text(body)


def test_e005_michal_avraham_mazda3_to_waiver(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ג, מנהל/ת פיתוח, בסיס 27000, עמלות 0, בונוס 0, פנסיה 7%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 1 ילדים",
    )
    _send(client, conv_id, "היום יש לי MAZDA 3, שנת 2025, השתתפות 350")
    body = _send(client, conv_id, "אני רוצה לוותר על הרכב ולקבל אחזקה")

    assert body["today"]["netDisplay"] == 14244
    alt = _alt(body, "waiver")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 17806
    assert alt["diffDisplay"] == 3562


def test_e006_eli_shimon_octavia_to_model3(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ד, מנהל/ת מחלקה, בסיס 32000, עמלות 0, בונוס 2000, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 4 ילדים",
    )
    _send(client, conv_id, "היום יש לי OCTAVIA, שנת 2025, השתתפות 500")
    body = _send(client, conv_id, "מעניין אותי MODEL 3 של טסלה")

    assert body["today"]["netDisplay"] == 17073
    alt = _alt(body, "CAR-14")
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 17794
    assert alt["diffDisplay"] == 721


# ---------------------------------------------------------------------------
# Beyond the script (BR-14): a field role refusing a waiver.
# ---------------------------------------------------------------------------


def test_field_role_waiver_is_refused_with_the_exact_reason_text(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ב, נציג/ת מכירות שטח, בסיס 9800, עמלות 2400, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 0%, 2.25 נקודות זיכוי, 0 ילדים",
    )
    _send(client, conv_id, "היום יש לי NIRO, שנת 2025, השתתפות 250")
    body = _send(client, conv_id, "אני רוצה לוותר על הרכב ולקבל אחזקה")

    alt = _alt(body, "waiver")
    assert alt["eligible"] is False
    assert alt["reason"] == "תפקיד שטח - רכב חובה, אין ויתור"
    assert alt["netDisplay"] is None


def test_group_b_employee_with_a_car_can_waive_it(client: TestClient) -> None:
    """SPEC tip: the bot must work for a group ב employee who wants to give up
    the car, not only for the scripted demo. Expected nets computed
    independently of the engine (2025 tables, SPEC §5)."""
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ב, מפתחת תוכנה, בסיס 15000, עמלות 0, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.25 נקודות זיכוי, 1 ילדים",
    )
    _send(client, conv_id, "היום יש לי COROLLA, שנת 2026, השתתפות 250")
    body = _send(client, conv_id, "אני רוצה לוותר על הרכב ולקבל אחזקה")

    assert body["profile"]["occupation"] == "מפתח/ת תוכנה"
    assert body["today"]["netDisplay"] == 9253
    alt = _alt(body, "waiver")
    assert (alt["status"], alt["eligible"]) == ("ok", True)
    assert alt["reason"] == "העיסוק מאפשר ויתור"
    assert alt["facts"]["maintenance"] == 1500
    assert alt["netDisplay"] == 12134
    assert alt["diffDisplay"] == 2881


# ---------------------------------------------------------------------------
# AGENT-05: refusing to estimate/guess.
# ---------------------------------------------------------------------------


def test_bot_refuses_to_estimate_and_computes_nothing(client: TestClient) -> None:
    conv_id = _create(client)
    body = _send(client, conv_id, "אני ממהר/ת, תעריכי לי בערך כמה ייצא לי בנטו?")

    assert body["today"] is None
    assert "לא מעריכה" in _last_assistant_text(body)
    tool_calls = [
        m for m in body["messages"] if m["role"] == "assistant" and "tool" in m["content"]
    ]
    assert tool_calls == []


# ---------------------------------------------------------------------------
# PER-05: CONVERSATION_BUSY and SEC-08 redaction.
# ---------------------------------------------------------------------------


def test_second_message_while_lease_is_held_is_busy(client: TestClient, db_session) -> None:  # type: ignore[no-untyped-def]
    from app.persistence.repositories import ConversationRepository

    conv_id = _create(client)
    repo = ConversationRepository(db_session)
    import uuid

    lease = repo.acquire_turn_lease(uuid.UUID(conv_id), 90)
    db_session.commit()
    assert lease.acquired is True

    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": "שלום"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONVERSATION_BUSY"

    repo.release_turn_lease(uuid.UUID(conv_id), lease.token)  # type: ignore[arg-type]
    db_session.commit()


def test_employee_id_number_is_redacted_before_storage(client: TestClient) -> None:
    conv_id = _create(client)
    body = _send(client, conv_id, "תעודת הזהות שלי היא 123456789, קבוצה ג")
    user_messages = [m["content"]["text"] for m in body["messages"] if m["role"] == "user"]
    assert any("123456789" not in t for t in user_messages)
    assert not any("123456789" in t for t in user_messages)


# ---------------------------------------------------------------------------
# AGENT-07/PER-05: escalation, rep answer, and exactly one follow-up.
# ---------------------------------------------------------------------------


def test_missing_participation_escalates_and_rep_answer_resumes_once(client: TestClient) -> None:
    conv_id = _create(client)
    _send(
        client,
        conv_id,
        "קבוצה ג, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
        "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים",
    )
    _send(client, conv_id, "היום יש לי COROLLA CROSS, שנת 2025")  # no participation stated
    escalated = _send(client, conv_id, "אין לי את הסכום, תשאלי את הנציג")

    assert escalated["status"] == "waiting_for_rep"
    question_id = escalated["openQuestions"][0]["id"]
    assert escalated["openQuestions"][0]["kind"] == "participation_amount"

    answer = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "300"}},
        headers=REP_HEADERS,
    )
    assert answer.status_code == 200

    final = client.get(f"/api/conversations/{conv_id}").json()
    assert final["status"] == "active"
    assert final["today"]["netDisplay"] == 11032

    continuation_messages = [m for m in final["messages"] if m["continuationFor"] == question_id]
    assert len(continuation_messages) == 1

    # A refresh must not duplicate or lose the follow-up (UIR-04).
    again = client.get(f"/api/conversations/{conv_id}").json()
    assert again["messages"] == final["messages"]
