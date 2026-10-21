"""The comparison fields the employee screen renders (UIE-02): every
alternative carries its scenario facts (cost vs. budget, participation and
its source, value of use, maintenance, electric flag) and breakdown, a status
(BR-11/BR-13 pending/missing states withhold the net), and the conversation
carries the group budget, family-track eligibility and the Q2 rep-contact
signal. All of it comes from the engine - the frontend never derives it.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.persistence.repositories import RepQuestionRepository
from tests.api.conftest import REP_HEADERS

pytestmark = pytest.mark.postgres

NOA_PROFILE = {
    "group": "ג",
    "occupation": "מנהל/ת מוצר",
    "base_salary": "18500",
    "commissions": "0",
    "bonus": "0",
    "pension_rate_percent": "6",
    "study_fund_rate_percent": "2.5",
    "credit_points": "2.75",
    "children_up_to_max_age": 2,
}
NOA_CURRENT = {
    "kind": "catalogue_car",
    "car_id": "CAR-09",
    "confirmed_reg_year": "2025",
    "participation": "300",
}


def _create(client: TestClient) -> str:
    response = client.post("/api/conversations")
    assert response.status_code == 201
    return response.json()["id"]  # type: ignore[no-any-return]


def _noa_with(client: TestClient, *choices: str) -> str:
    conv_id = _create(client)
    response = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": NOA_PROFILE, "current": NOA_CURRENT},
    )
    assert response.status_code == 200
    response = client.post(
        f"/api/conversations/{conv_id}/compare",
        json={"alternatives": [{"choice": c} for c in choices]},
    )
    assert response.status_code == 200
    return conv_id


def test_e001_exposes_every_uie02_field_for_today_and_the_alternative(
    client: TestClient,
) -> None:
    conv_id = _noa_with(client, "CAR-10")
    body = client.get(f"/api/conversations/{conv_id}").json()

    assert body["groupBudget"] == 4500
    assert body["familyTrackEligible"] is False
    assert body["repContactRequired"] is False

    today = body["today"]
    assert today["netDisplay"] == 11032
    assert today["facts"] == {
        "kind": "car",
        "label": "COROLLA CROSS (2025)",
        "monthlyCost": 4300,
        "valueOfUse": 4070,
        "maintenance": 0,
        "participation": 300,
        "participationSource": "employee",
        "isFamilyCar": False,
        "isElectric": False,
    }

    alt = body["alternativeResults"][0]
    assert alt["status"] == "ok"
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 11693
    assert alt["diffDisplay"] == 661
    assert alt["facts"] == {
        "kind": "car",
        "label": "ATTO 3 (2025)",
        "monthlyCost": 4100,
        "valueOfUse": 3130,
        "maintenance": 0,
        "participation": 300,
        "participationSource": "catalogue_default",
        "isFamilyCar": False,
        "isElectric": True,
    }
    assert alt["breakdown"]["electricGross"]["display"] == 440
    assert alt["breakdown"]["net"]["display"] == 11693


def test_ineligible_alternative_shows_its_facts_but_no_numbers(client: TestClient) -> None:
    conv_id = _noa_with(client, "CAR-14")  # MODEL 3 is group ד; Noa is ג
    alt = client.get(f"/api/conversations/{conv_id}").json()["alternativeResults"][0]
    assert alt["status"] == "ineligible"
    assert alt["eligible"] is False
    assert alt["reason"] == "הרכב מקבוצה גבוהה מקבוצת הזכאות שלך"
    assert alt["netDisplay"] is None
    assert alt["breakdown"] is None
    assert alt["facts"]["monthlyCost"] == 5100


def test_waiver_alternative_facts_carry_the_table_maintenance(client: TestClient) -> None:
    conv_id = _noa_with(client, "waiver")
    alt = client.get(f"/api/conversations/{conv_id}").json()["alternativeResults"][0]
    assert alt["status"] == "ok"
    assert alt["facts"]["kind"] == "waiver"
    assert alt["facts"]["maintenance"] == 2000
    assert alt["facts"]["monthlyCost"] is None
    assert alt["facts"]["participationSource"] is None


def test_refused_waiver_is_not_labelled_as_a_zero_maintenance_amount(client: TestClient) -> None:
    """DATA-08: a field role has no maintenance amount ("not applicable"), never ₪0."""
    conv_id = _create(client)
    profile = {
        **NOA_PROFILE,
        "group": "ב",
        "occupation": "נציג/ת מכירות שטח",
    }
    client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": profile, "current": NOA_CURRENT}
    )
    client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": "waiver"}]}
    )
    alt = client.get(f"/api/conversations/{conv_id}").json()["alternativeResults"][0]
    assert alt["status"] == "ineligible"
    assert alt["label"] == "ויתור על הרכב"
    assert "0 ₪" not in alt["label"]


def test_open_participation_question_withholds_that_alternatives_net_until_answered(
    client: TestClient, pg_session_factory: sessionmaker[Session]
) -> None:
    """BR-11: a disputed participation makes the alternative pending_rep with
    no net shown; today stays visible. The rep's answer replaces the default
    and the source label becomes rep_answer."""
    conv_id = _noa_with(client, "CAR-10", "CAR-11")
    session = pg_session_factory()
    try:
        question = RepQuestionRepository(session).create(
            conversation_id=uuid.UUID(conv_id),
            kind="participation_amount",
            target={"scenario": "alt:CAR-10", "field": "participation"},
            context={"scenario": "alt:CAR-10", "carLabel": "ATTO 3 (2025)", "group": "ג"},
            question_text="העובד/ת מערער/ת על סכום ההשתתפות עבור ATTO 3 (2025)",
        )
        session.commit()
        question_id = question.id
    finally:
        session.close()

    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["status"] == "waiting_for_rep"
    assert body["today"]["netDisplay"] == 11032
    assert body["openQuestions"][0]["scenario"] == "alt:CAR-10"
    pending = next(a for a in body["alternativeResults"] if a["choice"] == "CAR-10")
    assert pending["status"] == "pending_rep"
    assert pending["eligible"] is True
    assert pending["netDisplay"] is None
    assert pending["diffDisplay"] is None
    assert pending["breakdown"] is None
    other = next(a for a in body["alternativeResults"] if a["choice"] == "CAR-11")
    assert other["status"] == "ok"
    assert other["netDisplay"] is not None

    answer = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "350"}},
        headers=REP_HEADERS,
    )
    assert answer.status_code == 200

    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["status"] == "active"
    resolved = next(a for a in body["alternativeResults"] if a["choice"] == "CAR-10")
    assert resolved["status"] == "ok"
    assert resolved["netDisplay"] is not None
    assert resolved["facts"]["participation"] == 350
    assert resolved["facts"]["participationSource"] == "rep_answer"


def test_escalated_profile_conflict_marks_alternatives_pending_rep(
    client: TestClient, pg_session_factory: sessionmaker[Session]
) -> None:
    conv_id = _create(client)
    client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": {**NOA_PROFILE, "group": "א"}, "current": NOA_CURRENT},
    )
    client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": "CAR-01"}]}
    )
    before = client.get(f"/api/conversations/{conv_id}").json()["alternativeResults"][0]
    assert before["status"] == "missing"

    session = pg_session_factory()
    try:
        RepQuestionRepository(session).create(
            conversation_id=uuid.UUID(conv_id),
            kind="profile_consistency",
            target={"scenario": "today", "field": "group"},
            context={"statedGroup": "א", "statedOccupation": "מנהל/ת מוצר", "tableGroup": "ג"},
            question_text="העובד/ת שמר/ה על קבוצה שאינה תואמת את טבלת העיסוקים",
        )
        session.commit()
    finally:
        session.close()

    after = client.get(f"/api/conversations/{conv_id}").json()["alternativeResults"][0]
    assert after["status"] == "pending_rep"
    assert after["eligible"] is None
    assert after["netDisplay"] is None


def _corolla_cross_equivalents(client: TestClient) -> list[dict[str, str]]:
    search = client.get(
        "/api/vehicles/search",
        params={"q": "COROLLA CROSS", "regYear": "2025", "listPrice": 182990},
    ).json()
    assert search["status"] == "equivalent_candidates"
    return [
        {
            "regYear": c["regYear"],
            "vehicleTypeCode": c["vehicleTypeCode"],
            "manufacturerCode": c["manufacturerCode"],
            "modelCode": c["modelCode"],
        }
        for c in search["candidates"]
    ]


def test_equivalent_candidates_are_all_stored_and_computed_identically(
    client: TestClient,
) -> None:
    """Q5(i): every remaining key is stored, so the "several matching
    vehicles" uncertainty survives a refresh instead of collapsing to one key."""
    keys = _corolla_cross_equivalents(client)
    assert len(keys) == 3
    conv_id = _create(client)
    response = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={
            "profile": NOA_PROFILE,
            "current": {
                "kind": "resolved_vehicle",
                **keys[0],
                "participation": "300",
                "equivalentKeys": keys[1:],
            },
        },
    )
    assert response.status_code == 200, response.json()
    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["current"]["equivalentKeys"] == keys[1:]
    assert body["today"]["facts"]["valueOfUse"] == 4070
    assert body["today"]["netDisplay"] == 11032


def test_equivalent_keys_that_differ_in_value_of_use_are_rejected(client: TestClient) -> None:
    keys = _corolla_cross_equivalents(client)
    mazda_3 = {
        "regYear": "2025",
        "vehicleTypeCode": "1",
        "manufacturerCode": "00588",
        "modelCode": "00446",
    }
    conv_id = _create(client)
    response = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={
            "current": {
                "kind": "resolved_vehicle",
                **keys[0],
                "participation": "300",
                "equivalentKeys": [mazda_3],
            }
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EQUIVALENT_KEYS_DIFFER"
    assert client.get(f"/api/conversations/{conv_id}").json()["current"] is None


def test_unknown_equivalent_key_is_rejected(client: TestClient) -> None:
    keys = _corolla_cross_equivalents(client)
    conv_id = _create(client)
    response = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={
            "current": {
                "kind": "resolved_vehicle",
                **keys[0],
                "equivalentKeys": [{**keys[1], "modelCode": "99999"}],
            }
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VEHICLE_NOT_FOUND"


def test_rep_contact_required_appears_after_a_blocked_escalation_and_clears_once_set(
    client: TestClient,
) -> None:
    """Q2: the employee-number field is requested only when the agent could
    not escalate an identifying question without it."""
    conv_id = _create(client)
    send = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={
            "text": "קבוצה א, מנהל/ת מוצר, בסיס 18500, עמלות 0, בונוס 0, פנסיה 6%, "
            "קרן השתלמות 2.5%, 2.75 נקודות זיכוי, 2 ילדים"
        },
    )
    assert send.status_code == 200
    assert send.json()["repContactRequired"] is False
    send = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"text": "היום יש לי COROLLA CROSS, שנת 2025, השתתפות 300"},
    )
    assert send.status_code == 200
    assert send.json()["profileConsistency"]["status"] == "mismatch"

    send = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"text": "זה נכון, תשאירו את הקבוצה"},
    )
    assert send.status_code == 200
    body = send.json()
    assert body["repContactRequired"] is True
    assert body["openQuestions"] == []

    put = client.put(
        f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "100001"}
    )
    assert put.status_code == 204
    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["repContactRequired"] is False
    assert "100001" not in str(body)
