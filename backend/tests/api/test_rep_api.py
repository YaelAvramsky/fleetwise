"""Representative endpoints (UIR-01..05). ``ask_representative`` itself is
Phase 5's agent tool, so these tests create the ``RepQuestion`` row directly
through the repository (exactly as that tool will), then exercise the HTTP
answer flow the way the rep screen (Phase 7) will call it.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.persistence.repositories import RepQuestionRepository
from tests.api.conftest import REP_HEADERS
from tests.api.test_conversations_api import NOA_CURRENT, NOA_PROFILE

pytestmark = pytest.mark.postgres


def _create_conversation_with_noa_profile(client: TestClient, db_session: Session) -> str:
    conv_id = client.post("/api/conversations").json()["id"]
    client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": NOA_PROFILE, "current": {**NOA_CURRENT, "participation": None}},
    )
    return conv_id


def _create_question(
    db_session: Session,
    *,
    conversation_id: str,
    kind: str,
    target: dict[str, object] | None,
    context: dict[str, object] | None = None,
) -> str:
    question = RepQuestionRepository(db_session).create(
        conversation_id=uuid.UUID(conversation_id),
        kind=kind,
        target=target,
        context=context or {},
        question_text="?",
    )
    db_session.commit()
    return str(question.id)


def test_list_questions_requires_rep_token(client: TestClient) -> None:
    response = client.get("/api/rep/questions")
    assert response.status_code == 401


def test_list_questions_with_token_filters_by_status(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )

    open_list = client.get(
        "/api/rep/questions", params={"status": "open"}, headers=REP_HEADERS
    )
    assert open_list.status_code == 200
    assert any(q["id"] == question_id for q in open_list.json())

    answered_list = client.get(
        "/api/rep/questions",
        params={"status": "answered"},
        headers=REP_HEADERS,
    )
    assert not any(q["id"] == question_id for q in answered_list.json())


def test_participation_answer_fills_target_and_recomputes(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    before = client.get(f"/api/conversations/{conv_id}").json()
    assert "current_participation" in before["missingFields"]

    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
        context={"carId": "CAR-09", "group": "ג"},
    )

    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "300"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "answered"
    assert response.json()["repContact"] is None  # UIR-05: not one of the identifying kinds

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert "current_participation" not in after["missingFields"]
    assert after["today"]["netDisplay"] == 11032


def test_wrong_kind_payload_is_422(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "free_text", "answer": {}, "note": "לא רלוונטי"},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "WRONG_QUESTION_KIND"


def test_negative_participation_amount_is_422(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "-5"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_ANSWER"


def test_vehicle_key_not_in_csv_is_422(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="vehicle_identification",
        target={"scenario": "today", "field": "vehicle"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={
            "kind": "vehicle_identification",
            "answer": {
                "regYear": "1999",
                "vehicleTypeCode": "9",
                "manufacturerCode": "00000",
                "modelCode": "00000",
            },
        },
        headers=REP_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VEHICLE_NOT_FOUND"


def test_unknown_group_on_profile_consistency_answer_is_422(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="profile_consistency",
        target={"scenario": "profile", "field": "group_occupation"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "ה", "occupation": "מנהל/ת מוצר"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_GROUP"


def test_unknown_occupation_on_profile_consistency_answer_is_422(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="profile_consistency",
        target={"scenario": "profile", "field": "group_occupation"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "ג", "occupation": "לא קיים"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_OCCUPATION"


def test_profile_consistency_answer_updates_profile(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="profile_consistency",
        target={"scenario": "profile", "field": "group_occupation"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "ג", "occupation": "מנהל/ת מוצר"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["repContact"] is None  # not set via rep-contact endpoint in this test

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["profile"]["group"] == "ג"


def test_vehicle_identification_answer_resolves_current_car(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="vehicle_identification",
        target={"scenario": "today", "field": "vehicle"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={
            "kind": "vehicle_identification",
            "answer": {
                "regYear": "2025",
                "vehicleTypeCode": "1",
                "manufacturerCode": "00588",
                "modelCode": "00446",
            },
        },
        headers=REP_HEADERS,
    )
    assert response.status_code == 200

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["current"]["kind"] == "resolved_vehicle"
    assert after["current"]["modelCode"] == "00446"


def test_free_text_answer_never_changes_the_comparison(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    client.patch(f"/api/conversations/{conv_id}/profile", json={"current": {**NOA_CURRENT}})
    before = client.get(f"/api/conversations/{conv_id}").json()

    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="free_text",
        target=None,
        context={"carId": "CAR-09"},
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "free_text", "answer": {}, "note": "בתוקף מ-1/1"},
        headers=REP_HEADERS,
    )
    assert response.status_code == 200

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["today"] == before["today"]
    assert after["status"] == "active"


def test_empty_free_text_note_is_422(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session, conversation_id=conv_id, kind="free_text", target=None
    )
    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "free_text", "answer": {"note": ""}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422


def test_double_answer_is_409(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    first = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "300"}},
        headers=REP_HEADERS,
    )
    assert first.status_code == 200

    second = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "400"}},
        headers=REP_HEADERS,
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "REP_QUESTION_ALREADY_ANSWERED"


def test_answer_on_unknown_question_is_404(client: TestClient) -> None:
    response = client.post(
        "/api/rep/questions/00000000-0000-0000-0000-000000000000/answer",
        json={"kind": "free_text", "answer": {"note": "x"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 404


def test_rep_contact_shown_only_for_identifying_kinds(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    client.put(f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "999888777"})

    participation_question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    vehicle_question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="vehicle_identification",
        target={"scenario": "today", "field": "vehicle"},
    )

    participation_detail = client.get(
        f"/api/rep/questions/{participation_question_id}", headers=REP_HEADERS
    ).json()
    assert participation_detail["repContact"] is None

    vehicle_detail = client.get(
        f"/api/rep/questions/{vehicle_question_id}", headers=REP_HEADERS
    ).json()
    assert vehicle_detail["repContact"] == {"employeeNumber": "999888777"}


def test_list_rejects_an_unknown_status_filter(client: TestClient) -> None:
    response = client.get(
        "/api/rep/questions",
        params={"status": "whatever"},
        headers=REP_HEADERS,
    )
    assert response.status_code == 422


def test_answered_question_exposes_its_answer_note_and_scenario(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    open_detail = client.get(
        f"/api/rep/questions/{question_id}", headers=REP_HEADERS
    ).json()
    assert (open_detail["answer"], open_detail["answerNote"]) == (None, None)
    assert open_detail["scenario"] == "today"

    client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "300"}, "note": "בתוקף מ-1/1"},
        headers=REP_HEADERS,
    )
    detail = client.get(
        f"/api/rep/questions/{question_id}", headers=REP_HEADERS
    ).json()
    assert detail["status"] == "answered"
    assert detail["answer"]["amount"] == "300"
    assert detail["answerNote"] == "בתוקף מ-1/1"

    answered = client.get(
        "/api/rep/questions",
        params={"status": "answered"},
        headers=REP_HEADERS,
    ).json()
    row = next(q for q in answered if q["id"] == question_id)
    assert row["scenario"] == "today"
    assert row["answeredAt"] is not None


def test_today_participation_answer_is_labelled_rep_answer(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "300"}},
        headers=REP_HEADERS,
    )
    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["current"]["participationSource"] == "rep_answer"
    assert after["today"]["facts"]["participationSource"] == "rep_answer"

    # Re-saving the same car and amount keeps the label; a new amount is the employee's.
    same = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"current": after["current"]}
    ).json()
    assert same["current"]["participationSource"] == "rep_answer"
    changed = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"current": {**after["current"], "participation": "350"}},
    ).json()
    assert changed["current"]["participationSource"] == "employee"


def test_employee_patch_cannot_claim_a_rep_answer(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    body = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={
            "profile": {"group": "ג", "groupSource": "rep_answer"},
            "current": {**NOA_CURRENT, "participationSource": "rep_answer"},
        },
    ).json()
    assert body["profile"]["groupSource"] == "employee"
    assert body["current"]["participationSource"] == "employee"
    assert body["today"]["facts"]["participationSource"] == "employee"


def test_free_text_note_reaches_the_employee_verbatim(
    client: TestClient, db_session: Session
) -> None:
    """X20: the note is shown to the employee; comparison and status unchanged."""
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session, conversation_id=conv_id, kind="free_text", target=None
    )
    client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "free_text", "answer": {}, "note": "הרכב החדש יגיע בעוד חודש"},
        headers=REP_HEADERS,
    )
    after = client.get(f"/api/conversations/{conv_id}").json()
    events = [m for m in after["messages"] if m["content"].get("type") == "rep_answer"]
    assert len(events) == 1
    assert events[0]["role"] == "event"
    assert events[0]["content"] == {
        "type": "rep_answer",
        "questionId": question_id,
        "kind": "free_text",
        "text": "הרכב החדש יגיע בעוד חודש",
    }
    assert after["status"] == "active"
    assert after["busy"] is False  # free_text owes no LLM follow-up
    assert not any(m["continuationFor"] for m in after["messages"])


def test_a_rejected_answer_appends_no_event(client: TestClient, db_session: Session) -> None:
    conv_id = _create_conversation_with_noa_profile(client, db_session)
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "today", "field": "participation"},
    )
    headers = REP_HEADERS
    url = f"/api/rep/questions/{question_id}/answer"
    assert (
        client.post(
            url, json={"kind": "participation_amount", "answer": {"amount": "-1"}}, headers=headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            url, json={"kind": "participation_amount", "answer": {"amount": "300"}}, headers=headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            url, json={"kind": "participation_amount", "answer": {"amount": "400"}}, headers=headers
        ).status_code
        == 409
    )
    after = client.get(f"/api/conversations/{conv_id}").json()
    events = [m for m in after["messages"] if m["content"].get("type") == "rep_answer"]
    assert [e["content"]["text"] for e in events] == ["סכום ההשתתפות: 300 ₪"]


def test_groups_endpoint_lists_group_order_with_budgets(app_client: TestClient) -> None:
    response = app_client.get("/api/groups")
    assert response.status_code == 200
    assert response.json() == [
        {"name": "א", "budget": 3500},
        {"name": "ב", "budget": 3700},
        {"name": "ג", "budget": 4500},
        {"name": "ד", "budget": 5200},
    ]


def _conversation_with_profile(
    client: TestClient, profile: dict[str, object], alternatives: list[str]
) -> str:
    conv_id = client.post("/api/conversations").json()["id"]
    client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": {**NOA_PROFILE, **profile}, "current": NOA_CURRENT},
    )
    client.post(
        f"/api/conversations/{conv_id}/compare",
        json={"alternatives": [{"choice": c} for c in alternatives]},
    )
    return str(conv_id)


def test_rep_confirming_the_stated_group_resolves_the_conflict(
    client: TestClient, db_session: Session
) -> None:
    """X14: the rep keeps group א for an occupation the table puts in ג. That
    answer settles BR-13 - verdicts are computed for group א - instead of
    leaving every alternative withheld for good."""
    conv_id = _conversation_with_profile(client, {"group": "א"}, ["CAR-04", "CAR-10"])
    before = client.get(f"/api/conversations/{conv_id}").json()
    assert before["profileConsistency"]["status"] == "mismatch"
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="profile_consistency",
        target={"scenario": "profile", "field": "group_occupation"},
    )

    response = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "א"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 200

    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["profile"]["groupSource"] == "rep_answer"
    assert after["profileConsistency"] == {"status": "consistent", "tableGroup": "ג"}
    leon, atto = after["alternativeResults"]
    assert (leon["status"], leon["eligible"]) == ("ok", True)
    assert leon["netDisplay"] is not None
    assert (atto["status"], atto["eligible"], atto["netDisplay"]) == ("ineligible", False, None)

    # The confirmation covers only that pair: the employee changing the group
    # brings the table check back.
    changed = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": {"group": "ב"}}
    ).json()
    assert changed["profile"]["groupSource"] == "employee"
    assert changed["profileConsistency"]["status"] == "mismatch"


def test_occupation_not_in_table_needs_a_table_occupation_from_the_rep(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _conversation_with_profile(client, {"occupation": "שף/ית"}, ["CAR-10"])
    before = client.get(f"/api/conversations/{conv_id}").json()
    assert before["profileConsistency"]["status"] == "not_in_table"
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="profile_consistency",
        target={"scenario": "profile", "field": "group_occupation"},
    )

    group_only = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "ג"}},
        headers=REP_HEADERS,
    )
    assert group_only.status_code == 422
    assert group_only.json()["error"]["code"] == "OCCUPATION_REQUIRED"

    with_occupation = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "profile_consistency", "answer": {"group": "ג", "occupation": "מנהל/ת מוצר"}},
        headers=REP_HEADERS,
    )
    assert with_occupation.status_code == 200
    after = client.get(f"/api/conversations/{conv_id}").json()
    assert after["alternativeResults"][0]["netDisplay"] == 11693


def test_follow_up_withholds_a_scenario_whose_question_is_still_open(
    client: TestClient, db_session: Session
) -> None:
    """BR-11: two disputed cars, one answered. The follow-up states the
    answered car's recomputed net but not the other's, which the screen still
    withholds."""
    conv_id = _conversation_with_profile(client, {}, ["CAR-10", "CAR-11"])
    atto_question = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "alt:CAR-10", "field": "participation"},
    )
    _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "alt:CAR-11", "field": "participation"},
    )

    response = client.post(
        f"/api/rep/questions/{atto_question}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "350"}},
        headers=REP_HEADERS,
    )
    assert response.status_code == 200

    after = client.get(f"/api/conversations/{conv_id}").json()
    atto, ev3 = after["alternativeResults"]
    assert (atto["status"], atto["netDisplay"]) == ("ok", 11643)
    assert (ev3["status"], ev3["netDisplay"]) == ("pending_rep", None)
    follow_up_events = [
        m["content"]["text"]
        for m in after["messages"]
        if m["role"] == "event" and m["content"].get("type") != "rep_answer"
    ]
    assert len(follow_up_events) == 1
    assert "ATTO 3 (2025): נטו 11,643 ₪" in follow_up_events[0]
    assert "EV3 (2025): ממתין לתשובת הנציג/ה" in follow_up_events[0]
    assert "EV3 (2025): נטו" not in follow_up_events[0]


def test_resubmitting_alternatives_keeps_the_rep_participation(
    client: TestClient, db_session: Session
) -> None:
    conv_id = _conversation_with_profile(client, {}, ["CAR-10"])
    question_id = _create_question(
        db_session,
        conversation_id=conv_id,
        kind="participation_amount",
        target={"scenario": "alt:CAR-10", "field": "participation"},
    )
    client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "350"}},
        headers=REP_HEADERS,
    )

    body = client.post(
        f"/api/conversations/{conv_id}/compare",
        json={"alternatives": [{"choice": "CAR-10", "participationOverride": "0"}]},
    ).json()
    alt = body["alternativeResults"][0]
    assert alt["facts"]["participation"] == 350
    assert alt["facts"]["participationSource"] == "rep_answer"
