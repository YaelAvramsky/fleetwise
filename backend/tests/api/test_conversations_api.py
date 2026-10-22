"""API tests for the conversation endpoints (PER-01, API-01/02, UIR-04,
AGENT-07's deterministic part, DATA-12). Each profile matches a §10
reference employee so the computed net can be checked exactly, not just
"some number came back".
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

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


def _patch(
    client: TestClient,
    conv_id: str,
    *,
    profile: dict[str, object],
    current: dict[str, object],
) -> dict:
    response = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": profile, "current": current}
    )
    assert response.status_code == 200
    return response.json()  # type: ignore[no-any-return]


def _compare(client: TestClient, conv_id: str, choice: str) -> object:
    return client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": choice}]}
    )


def test_create_conversation_starts_empty_and_asks_for_everything(client: TestClient) -> None:
    conv_id = _create(client)
    response = client.get(f"/api/conversations/{conv_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["stateVersion"] == 0
    assert body["today"] is None
    assert "current_situation" in body["missingFields"]
    assert "occupation" in body["missingFields"]


def test_get_unknown_conversation_is_404(client: TestClient) -> None:
    response = client.get("/api/conversations/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"


def test_refresh_returns_identical_state(client: TestClient) -> None:
    conv_id = _create(client)
    _patch(client, conv_id, profile=NOA_PROFILE, current=NOA_CURRENT)

    first = client.get(f"/api/conversations/{conv_id}").json()
    second = client.get(f"/api/conversations/{conv_id}").json()
    assert first == second


def test_patch_profile_then_compare_reproduces_e001(client: TestClient) -> None:
    """E-001: COROLLA CROSS -> ATTO 3, net 11,032 -> 11,693 (+661), 440 electric gross."""
    conv_id = _create(client)

    body = _patch(client, conv_id, profile=NOA_PROFILE, current=NOA_CURRENT)
    assert body["missingFields"] == []
    assert body["today"]["netDisplay"] == 11032
    assert body["today"]["breakdown"]["electricGross"]["display"] == 0

    compared = _compare(client, conv_id, "CAR-10")
    assert compared.status_code == 200
    alt = compared.json()["alternativeResults"][0]
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 11693
    assert alt["diffDisplay"] == 661
    assert "250" in alt["explanation"]


def test_compare_with_unknown_catalogue_car_is_422(client: TestClient) -> None:
    conv_id = _create(client)
    _patch(client, conv_id, profile=NOA_PROFILE, current=NOA_CURRENT)
    response = _compare(client, conv_id, "CAR-99")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_CATALOGUE_CAR"


def test_compare_rejects_a_higher_group_car_as_ineligible_not_as_an_error(
    client: TestClient,
) -> None:
    """BR-02/16: a real catalogue car outside the employee's reach is a
    normal ``eligible: false`` result, not a request error. Uses a group-ב
    occupation (consistent with the stated group, unlike NOA_PROFILE's ג) so
    this exercises the plain BR-02 group check, not BR-13's consistency gate."""
    conv_id = _create(client)
    profile = {**NOA_PROFILE, "group": "ב", "occupation": "מפתח/ת תוכנה"}
    _patch(client, conv_id, profile=profile, current=NOA_CURRENT)
    response = _compare(client, conv_id, "CAR-14")
    assert response.status_code == 200
    body = response.json()
    assert body["profileConsistency"]["status"] == "consistent"
    alt = body["alternativeResults"][0]
    assert alt["eligible"] is False
    assert alt["netDisplay"] is None


def test_family_track_reproduces_e002(client: TestClient) -> None:
    """E-002: NIRO -> CARNIVAL (family), net 8,600 -> 5,078 (-3,522), family share 1,150."""
    conv_id = _create(client)
    profile = {
        "group": "ב",
        "occupation": "נציג/ת מכירות שטח",
        "base_salary": "9800",
        "commissions": "2400",
        "bonus": "0",
        "pension_rate_percent": "6",
        "study_fund_rate_percent": "0",
        "credit_points": "2.25",
        "children_up_to_max_age": 5,
    }
    current = {
        "kind": "catalogue_car",
        "car_id": "CAR-05",
        "confirmed_reg_year": "2025",
        "participation": "250",
    }
    body = _patch(client, conv_id, profile=profile, current=current)
    assert body["today"]["netDisplay"] == 8600

    response = _compare(client, conv_id, "CAR-19")
    assert response.status_code == 200
    alt = response.json()["alternativeResults"][0]
    assert alt["eligible"] is True
    assert alt["netDisplay"] == 5078
    assert alt["diffDisplay"] == -3522
    assert "1,150" in alt["explanation"]


def test_waiver_today_to_car_reproduces_e003(client: TestClient) -> None:
    """E-003: waiver (1,500) -> MG4, net 15,047 -> 13,109 (-1,938)."""
    conv_id = _create(client)
    profile = {
        "group": "ב",
        "occupation": "מפתח/ת תוכנה",
        "base_salary": "21000",
        "commissions": "0",
        "bonus": "0",
        "pension_rate_percent": "6.5",
        "study_fund_rate_percent": "2.5",
        "credit_points": "2.75",
        "children_up_to_max_age": 0,
    }
    current = {"kind": "waiver", "maintenance": "1500"}
    body = _patch(client, conv_id, profile=profile, current=current)
    assert body["today"]["netDisplay"] == 15047

    response = _compare(client, conv_id, "CAR-06")
    assert response.status_code == 200
    alt = response.json()["alternativeResults"][0]
    assert alt["netDisplay"] == 13109
    assert alt["diffDisplay"] == -1938


def test_profile_consistency_mismatch_blocks_alternatives_but_shows_today(
    client: TestClient,
) -> None:
    """BR-13: a stated group that conflicts with the occupation table
    withholds every alternative's eligibility verdict, but today is still
    shown (it needs no eligibility verdict)."""
    conv_id = _create(client)
    profile = {**NOA_PROFILE, "group": "א"}  # the table says מנהל/ת מוצר is group ג
    _patch(client, conv_id, profile=profile, current=NOA_CURRENT)
    response = _compare(client, conv_id, "CAR-01")
    assert response.status_code == 200
    body = response.json()
    assert body["profileConsistency"]["status"] == "mismatch"
    assert body["profileConsistency"]["tableGroup"] == "ג"
    assert body["today"] is not None
    alt = body["alternativeResults"][0]
    # No verdict at all (not "ineligible") until the employee confirms or the rep answers.
    assert alt["eligible"] is None
    assert alt["status"] == "missing"
    assert alt["netDisplay"] is None


def test_rep_contact_is_write_only_and_never_echoed(client: TestClient) -> None:
    conv_id = _create(client)
    put_response = client.put(
        f"/api/conversations/{conv_id}/rep-contact", json={"employeeNumber": "123456789"}
    )
    assert put_response.status_code == 204

    get_response = client.get(f"/api/conversations/{conv_id}")
    assert "repContact" not in get_response.json()
    assert "rep_contact" not in get_response.json()


def test_patch_profile_on_unknown_conversation_is_404(client: TestClient) -> None:
    response = client.patch(
        "/api/conversations/00000000-0000-0000-0000-000000000000/profile",
        json={"profile": NOA_PROFILE},
    )
    assert response.status_code == 404


def test_unknown_group_is_refused_and_nothing_is_saved(client: TestClient) -> None:
    conv_id = _create(client)
    response = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": {"group": "קבוצה ג"}}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_GROUP"
    assert client.get(f"/api/conversations/{conv_id}").json()["profile"]["group"] is None


def test_compare_ignores_a_client_sent_participation_override(client: TestClient) -> None:
    """UIR-02: only a stored rep answer may replace the catalogue participation;
    an employee-side request cannot plant one labelled as the rep's."""
    conv_id = _create(client)
    client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={"profile": NOA_PROFILE, "current": NOA_CURRENT},
    )
    body = client.post(
        f"/api/conversations/{conv_id}/compare",
        json={"alternatives": [{"choice": "CAR-10", "participationOverride": "0"}]},
    ).json()
    assert body["alternatives"] == [{"choice": "CAR-10", "participationOverride": None}]
    alt = body["alternativeResults"][0]
    assert alt["facts"]["participation"] == 300
    assert alt["facts"]["participationSource"] == "catalogue_default"
    assert alt["netDisplay"] == 11693


def test_compare_refuses_a_repeated_choice(client: TestClient) -> None:
    conv_id = _create(client)
    response = client.post(
        f"/api/conversations/{conv_id}/compare",
        json={"alternatives": [{"choice": "CAR-10"}, {"choice": "CAR-10"}]},
    )
    assert response.status_code == 422


def test_family_car_today_is_withheld_while_the_group_is_unconfirmed(
    client: TestClient,
) -> None:
    """BR-13: a family car's share today is a gap over the group budget, so
    today's net waits for the group too - and nothing crashes."""
    conv_id = _create(client)
    body = client.patch(
        f"/api/conversations/{conv_id}/profile",
        json={
            "profile": {**NOA_PROFILE, "group": "ב", "children_up_to_max_age": 5},
            "current": {**NOA_CURRENT, "car_id": "CAR-19", "participation": "500"},
        },
    ).json()
    assert body["profileConsistency"] == {"status": "mismatch", "tableGroup": "ג"}
    assert body["missingFields"] == []
    assert body["today"] is None

    compared = client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": [{"choice": "CAR-10"}]}
    ).json()
    alt = compared["alternativeResults"][0]
    assert (alt["status"], alt["eligible"], alt["netDisplay"]) == ("missing", None, None)

    fixed = client.patch(
        f"/api/conversations/{conv_id}/profile", json={"profile": {"group": "ג"}}
    ).json()
    assert fixed["today"]["breakdown"]["familyShare"]["display"] == 750
