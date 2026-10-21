"""The employee screen's component tests (Phase 6) render
``frontend/src/test/fixtures/conversations.generated.json``. That file is not
hand-written: this test rebuilds every case through the real REST API and
fails if the committed file differs, so the UI is always tested against what
the engine actually returns. Regenerate after an intended contract change with
``UPDATE_UI_FIXTURES=1 pytest tests/api/test_ui_fixtures.py`` and commit it.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.persistence.repositories import RepQuestionRepository
from tests.api.conftest import REP_HEADERS

pytestmark = pytest.mark.postgres

FIXTURE_PATH = (
    Path(__file__).resolve().parents[3]
    / "frontend"
    / "src"
    / "test"
    / "fixtures"
    / "conversations.generated.json"
)
FIXED_CREATED_AT = "2026-01-01T00:00:00Z"


def _profile(
    group: str,
    occupation: str,
    base: str,
    commissions: str,
    bonus: str,
    pension: str,
    study_fund: str,
    points: str,
    children: int,
) -> dict[str, object]:
    return {
        "group": group,
        "occupation": occupation,
        "baseSalary": base,
        "commissions": commissions,
        "bonus": bonus,
        "pensionRatePercent": pension,
        "studyFundRatePercent": study_fund,
        "creditPoints": points,
        "childrenUpToMaxAge": children,
    }


def _car(car_id: str, participation: str) -> dict[str, object]:
    return {
        "kind": "catalogue_car",
        "carId": car_id,
        "confirmedRegYear": "2025",
        "participation": participation,
    }


NOA = _profile("ג", "מנהל/ת מוצר", "18500", "0", "0", "6", "2.5", "2.75", 2)
DAVID = _profile("ב", "נציג/ת מכירות שטח", "9800", "2400", "0", "6", "0", "2.25", 5)

# (fixture key, profile, current situation, alternatives, expected (today, alt, diff) or None)
CASES: list[tuple[str, dict[str, object], dict[str, object], list[str], tuple[int, ...] | None]] = [
    ("E-001", NOA, _car("CAR-09", "300"), ["CAR-10"], (11032, 11693, 661)),
    ("E-002", DAVID, _car("CAR-05", "250"), ["CAR-19"], (8600, 5078, -3522)),
    (
        "E-003",
        _profile("ב", "מפתח/ת תוכנה", "21000", "0", "0", "6.5", "2.5", "2.75", 0),
        {"kind": "waiver", "maintenance": "1500"},
        ["CAR-06"],
        (15047, 13109, -1938),
    ),
    (
        "E-004",
        _profile("ג", "מנהל/ת אזור מכירות", "16000", "3000", "0", "6", "2.5", "2.25", 3),
        _car("CAR-12", "400"),
        ["CAR-11"],
        (10693, 11900, 1207),
    ),
    (
        "E-005",
        _profile("ג", "מנהל/ת פיתוח", "27000", "0", "0", "7", "2.5", "2.75", 1),
        _car("CAR-13", "350"),
        ["waiver"],
        (14244, 17806, 3562),
    ),
    (
        "E-006",
        _profile("ד", "מנהל/ת מחלקה", "32000", "0", "2000", "6", "2.5", "2.25", 4),
        _car("CAR-15", "500"),
        ["CAR-14"],
        (17073, 17794, 721),
    ),
    # X15: an electric car today keeps its own bonus, so the diff is +229, not +479.
    (
        "X15",
        NOA,
        {**_car("CAR-08", "250"), "confirmedRegYear": "2026"},
        ["CAR-06"],
        (11816, 12045, 229),
    ),
    ("ineligible", NOA, _car("CAR-09", "300"), ["CAR-14"], None),
    ("waiverRefused", DAVID, _car("CAR-05", "250"), ["waiver"], None),
    ("multi", NOA, _car("CAR-09", "300"), ["CAR-10", "CAR-11", "waiver", "CAR-14"], None),
]


def _normalize(
    body: dict[str, Any], index: int, *, answered_question_id: str | None = None
) -> dict[str, Any]:
    body["id"] = str(uuid.UUID(int=index + 1))
    for q_index, question in enumerate(body["openQuestions"]):
        question["id"] = str(uuid.UUID(int=1000 + index * 10 + q_index))
        question["createdAt"] = FIXED_CREATED_AT
    if answered_question_id is None:
        body["messages"] = []
        return body
    # The rep-answered case keeps its transcript (the rep's answer event and
    # the one follow-up), with every generated id/timestamp pinned.
    fixed_question_id = str(uuid.UUID(int=2000 + index))
    for m_index, message in enumerate(body["messages"]):
        message["id"] = str(uuid.UUID(int=3000 + index * 100 + m_index))
        message["createdAt"] = FIXED_CREATED_AT
        if message["continuationFor"] == answered_question_id:
            message["continuationFor"] = fixed_question_id
        if message["content"].get("questionId") == answered_question_id:
            message["content"]["questionId"] = fixed_question_id
    return body


def _create_alt_participation_question(
    pg_session_factory: sessionmaker[Session], conv_id: str
) -> str:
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
        return str(question.id)
    finally:
        session.close()


def _noa_comparing_atto3(client: TestClient) -> str:
    conv_id: str = client.post("/api/conversations").json()["id"]
    client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": NOA, "current": _car("CAR-09", "300")},
    )
    client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": "CAR-10"}]}
    )
    return conv_id


def _build(client: TestClient, pg_session_factory: sessionmaker[Session]) -> dict[str, Any]:
    fixtures: dict[str, Any] = {}
    for index, (key, profile, current, choices, expected) in enumerate(CASES):
        conv_id = client.post("/api/conversations").json()["id"]
        patch = client.patch(
            f"/api/conversations/{conv_id}/profile",
            json={"profile": profile, "current": current},
        )
        assert patch.status_code == 200, patch.json()
        compare = client.post(
            f"/api/conversations/{conv_id}/compare",
            json={"alternatives": [{"choice": c} for c in choices]},
        )
        assert compare.status_code == 200, compare.json()
        body = client.get(f"/api/conversations/{conv_id}").json()
        if expected is not None:
            alt = body["alternativeResults"][0]
            assert (body["today"]["netDisplay"], alt["netDisplay"], alt["diffDisplay"]) == expected
        fixtures[key] = _normalize(body, index)

    conv_id = _noa_comparing_atto3(client)
    _create_alt_participation_question(pg_session_factory, conv_id)
    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["alternativeResults"][0]["status"] == "pending_rep"
    fixtures["pending"] = _normalize(body, len(CASES))

    empty = client.post("/api/conversations").json()
    fixtures["empty"] = _normalize(empty, len(CASES) + 1)

    # The SPEC script's rep answer ("השתתפות 350, בתוקף מ-1/1") after the
    # pending case above: the comparison is recomputed and the transcript
    # carries the rep's answer plus exactly one follow-up.
    conv_id = _noa_comparing_atto3(client)
    question_id = _create_alt_participation_question(pg_session_factory, conv_id)
    answer = client.post(
        f"/api/rep/questions/{question_id}/answer",
        json={"kind": "participation_amount", "answer": {"amount": "350"}, "note": "בתוקף מ-1/1"},
        headers=REP_HEADERS,
    )
    assert answer.status_code == 200, answer.json()
    body = client.get(f"/api/conversations/{conv_id}").json()
    assert body["alternativeResults"][0]["facts"]["participationSource"] == "rep_answer"
    fixtures["repAnswered"] = _normalize(body, len(CASES) + 2, answered_question_id=question_id)
    return fixtures


def test_committed_ui_fixtures_match_the_live_api(
    client: TestClient, pg_session_factory: sessionmaker[Session]
) -> None:
    actual = _build(client, pg_session_factory)
    if os.environ.get("UPDATE_UI_FIXTURES") == "1":
        FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE_PATH.write_text(
            json.dumps(actual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    assert FIXTURE_PATH.exists(), "Run with UPDATE_UI_FIXTURES=1 to generate the UI fixtures"
    expected = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert actual == expected, (
        "frontend/src/test/fixtures/conversations.generated.json is out of date - "
        "regenerate with UPDATE_UI_FIXTURES=1 and commit it"
    )
