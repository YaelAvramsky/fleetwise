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
        "/api/rep/questions", params={"status": "open"}, headers={"X-Rep-Token": "dev-rep-token"}
    )
    assert open_list.status_code == 200
    assert any(q["id"] == question_id for q in open_list.json())

    answered_list = client.get(
        "/api/rep/questions",
        params={"status": "answered"},
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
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
        headers={"X-Rep-Token": "dev-rep-token"},
    )
    assert first.status_code == 200

    second = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "400"}},
        headers={"X-Rep-Token": "dev-rep-token"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "REP_QUESTION_ALREADY_ANSWERED"


def test_answer_on_unknown_question_is_404(client: TestClient) -> None:
    response = client.post(
        "/api/rep/questions/00000000-0000-0000-0000-000000000000/answer",
        json={"kind": "free_text", "answer": {"note": "x"}},
        headers={"X-Rep-Token": "dev-rep-token"},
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
        f"/api/rep/questions/{participation_question_id}", headers={"X-Rep-Token": "dev-rep-token"}
    ).json()
    assert participation_detail["repContact"] is None

    vehicle_detail = client.get(
        f"/api/rep/questions/{vehicle_question_id}", headers={"X-Rep-Token": "dev-rep-token"}
    ).json()
    assert vehicle_detail["repContact"] == {"employeeNumber": "999888777"}
