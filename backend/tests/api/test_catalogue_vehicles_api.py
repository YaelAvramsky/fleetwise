"""Catalogue/occupations/vehicle endpoints (UIE-07, DATA-01..12, §4.1). None
of these touch the database, so they run without ``docker compose up -d db``
(see the ``app_client`` fixture)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_catalogue_full_list_has_20_cars(app_client: TestClient) -> None:
    response = app_client.get("/api/catalogue")
    assert response.status_code == 200
    assert len(response.json()) == 20


def test_catalogue_filtered_by_group_excludes_higher_groups(app_client: TestClient) -> None:
    response = app_client.get("/api/catalogue", params={"group": "ב"})
    assert response.status_code == 200
    groups = {car["group"] for car in response.json()}
    assert groups == {"א", "ב"}


def test_catalogue_family_cars_only_with_family_eligible(app_client: TestClient) -> None:
    without = app_client.get("/api/catalogue", params={"group": "ד"}).json()
    assert not any(c["isFamilyCar"] for c in without)

    with_family = app_client.get(
        "/api/catalogue", params={"group": "ד", "familyEligible": "true"}
    ).json()
    assert any(c["isFamilyCar"] for c in with_family)


def test_occupations_has_14_rows_with_waiver_fields(app_client: TestClient) -> None:
    response = app_client.get("/api/occupations")
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 14
    field_role = next(r for r in rows if r["name"] == "נציג/ת מכירות שטח")
    assert field_role["waiverAllowed"] is False
    assert field_role["maintenanceAmount"] is None
    developer = next(r for r in rows if r["name"] == "מפתח/ת תוכנה")
    assert developer["waiverAllowed"] is True
    assert developer["maintenanceAmount"] == 1500


def test_value_of_use_exact_lookup_matches_atto3(app_client: TestClient) -> None:
    response = app_client.get(
        "/api/vehicles/value-of-use",
        params={
            "regYear": "2025",
            "typeCode": "1",
            "manufacturerCode": "01014",
            "modelCode": "00003",
        },
    )
    assert response.status_code == 200
    assert response.json()["valueOfUse"] == 3130


def test_value_of_use_unknown_key_is_404(app_client: TestClient) -> None:
    response = app_client.get(
        "/api/vehicles/value-of-use",
        params={
            "regYear": "1999",
            "typeCode": "9",
            "manufacturerCode": "00000",
            "modelCode": "00000",
        },
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "VEHICLE_NOT_FOUND"


def test_vehicle_search_narrows_mazda3_to_one_resolved_row(app_client: TestClient) -> None:
    """DATA-11: a name alone is ambiguous; narrowing by list price resolves it."""
    ambiguous = app_client.get(
        "/api/vehicles/search", params={"q": "MAZDA 3", "regYear": "2025"}
    ).json()
    assert ambiguous["status"] == "ambiguous"
    assert len(ambiguous["candidates"]) > 1

    resolved = app_client.get(
        "/api/vehicles/search",
        params={"q": "MAZDA 3", "regYear": "2025", "listPrice": 179900},
    ).json()
    assert resolved["status"] == "resolved"
    assert resolved["candidates"][0]["valueOfUse"] == 4570


def test_vehicle_search_equivalent_candidates_for_corolla_cross(app_client: TestClient) -> None:
    """Q5(i): several CSV rows, but identical value of use and drive code."""
    response = app_client.get(
        "/api/vehicles/search",
        params={"q": "COROLLA CROSS", "regYear": "2025", "listPrice": 182990},
    ).json()
    assert response["status"] == "equivalent_candidates"
    assert len({c["valueOfUse"] for c in response["candidates"]}) == 1


def test_vehicle_search_unknown_name_is_not_found(app_client: TestClient) -> None:
    response = app_client.get("/api/vehicles/search", params={"q": "NOT-A-REAL-CAR-XYZ"}).json()
    assert response["status"] == "not_found"


def test_vehicle_search_lists_at_most_200_rows_but_counts_them_all(
    app_client: TestClient,
) -> None:
    """SEC-05: an unfiltered search matches the whole CSV; the verdict covers
    every row, the response lists only the first 200."""
    body = app_client.get("/api/vehicles/search").json()
    assert body["status"] == "ambiguous"
    assert body["candidateCount"] == 77988
    assert len(body["candidates"]) == 200


def test_vehicle_search_ignores_case(app_client: TestClient) -> None:
    upper = app_client.get("/api/vehicles/search", params={"q": "MAZDA 3", "regYear": "2025"})
    lower = app_client.get("/api/vehicles/search", params={"q": "mazda 3", "regYear": "2025"})
    assert upper.json() == lower.json()
    assert lower.json()["candidateCount"] == len(lower.json()["candidates"]) > 0
