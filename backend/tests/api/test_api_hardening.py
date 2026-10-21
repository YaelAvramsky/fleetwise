"""SEC-05 input limits and CORS, SEC-03 token handling, and the one Hebrew
error envelope for every failure - including those no route raises itself
(unknown path or method, oversized body, database down)."""

from __future__ import annotations

import re
import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import settings
from app.startup_diagnostics import StartupConfigError
from tests.api.conftest import REP_HEADERS

_HEBREW = re.compile(r"[֐-׿]")


def _assert_envelope(response: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = response.json()["error"]
    assert error["code"] == code
    assert _HEBREW.search(error["message"]), error["message"]
    return error


def _conversation_url(suffix: str = "") -> str:
    return f"/api/conversations/{uuid.uuid4()}{suffix}"


# --- One Hebrew envelope for every failure ---------------------------------


def test_an_unknown_path_gets_the_hebrew_envelope(app_client: TestClient) -> None:
    _assert_envelope(app_client.get("/api/no-such-endpoint"), 404, "NOT_FOUND")


def test_an_unsupported_method_gets_the_hebrew_envelope(app_client: TestClient) -> None:
    response = app_client.delete("/api/catalogue")
    _assert_envelope(response, 405, "METHOD_NOT_ALLOWED")
    assert response.headers["allow"] == "GET"


def test_an_oversized_body_is_refused_before_parsing(app_client: TestClient) -> None:
    body = b'{"text": "' + b"a" * settings.max_request_body_bytes + b'"}'
    response = app_client.post(
        _conversation_url("/messages"),
        content=body,
        headers={"Content-Type": "application/json"},
    )
    error = _assert_envelope(response, 413, "PAYLOAD_TOO_LARGE")
    assert error["details"] == {"maxBytes": settings.max_request_body_bytes}


def test_a_database_outage_is_a_hebrew_503() -> None:
    down = create_app(database_url="postgresql+psycopg://fleetwise:fleetwise@127.0.0.1:1/down")
    with TestClient(down) as client:
        _assert_envelope(client.get(_conversation_url()), 503, "DATABASE_UNAVAILABLE")
        assert client.get("/api/health").json()["dbReachable"] is False


# --- SEC-05 input limits ----------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [
        {"q": "x" * 101},
        {"q": "MAZDA", "listPrice": -1},
        {"q": "MAZDA", "valueOfUse": 100_001},
        {"q": "MAZDA", "regYear": "2" * 17},
    ],
)
def test_vehicle_search_parameters_are_bounded(
    app_client: TestClient, params: dict[str, object]
) -> None:
    response = app_client.get("/api/vehicles/search", params=params)
    _assert_envelope(response, 422, "VALIDATION_ERROR")


def test_a_rep_note_is_bounded(app_client: TestClient) -> None:
    response = app_client.post(
        f"/api/rep/questions/{uuid.uuid4()}/answer",
        headers=REP_HEADERS,
        json={"kind": "free_text", "answer": {}, "note": "א" * 2001},
    )
    _assert_envelope(response, 422, "VALIDATION_ERROR")


@pytest.mark.postgres
@pytest.mark.parametrize("text", ["   \n ", "א" * 4001])
def test_a_blank_or_overlong_message_is_rejected(client: TestClient, text: str) -> None:
    conv_id = client.post("/api/conversations").json()["id"]
    response = client.post(f"/api/conversations/{conv_id}/messages", json={"text": text})
    _assert_envelope(response, 422, "VALIDATION_ERROR")
    assert client.get(f"/api/conversations/{conv_id}").json()["messages"] == []


@pytest.mark.postgres
@pytest.mark.parametrize(
    "patch",
    [
        {"profile": {"baseSalary": "1000001"}},
        {"profile": {"bonus": "-1"}},
        {"profile": {"creditPoints": "51"}},
        {"profile": {"childrenUpToMaxAge": 31}},
        {"profile": {"occupation": "א" * 101}},
        {"current": {"kind": "waiver", "maintenance": "100000"}},
        {"current": {"kind": "catalogue_car", "carId": "CAR-09", "confirmedRegYear": "2025",
                     "participation": "100000"}},
    ],
)
def test_out_of_range_profile_values_are_rejected(
    client: TestClient, patch: dict[str, object]
) -> None:
    conv_id = client.post("/api/conversations").json()["id"]
    response = client.patch(f"/api/conversations/{conv_id}/profile", json=patch)
    _assert_envelope(response, 422, "VALIDATION_ERROR")


@pytest.mark.postgres
def test_the_alternative_list_is_bounded(client: TestClient) -> None:
    conv_id = client.post("/api/conversations").json()["id"]
    alternatives = [{"choice": "waiver"}] * 26
    response = client.post(
        f"/api/conversations/{conv_id}/compare", json={"alternatives": alternatives}
    )
    _assert_envelope(response, 422, "VALIDATION_ERROR")


# --- CORS (SEC-05) ----------------------------------------------------------


def _preflight(client: TestClient, origin: str, headers: str = "content-type") -> httpx.Response:
    return client.options(
        "/api/conversations",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": headers,
        },
    )


def test_cors_allows_the_frontend_origin_and_its_headers(app_client: TestClient) -> None:
    origin = settings.cors_origins[0]
    response = _preflight(app_client, origin, "content-type,x-rep-token")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in response.headers


def test_cors_refuses_any_other_origin(app_client: TestClient) -> None:
    preflight = _preflight(app_client, "https://evil.example")
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers

    simple = app_client.get("/api/catalogue", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in simple.headers


def test_cors_refuses_headers_the_frontend_never_sends(app_client: TestClient) -> None:
    response = _preflight(app_client, settings.cors_origins[0], "x-forwarded-user")
    assert response.status_code == 400


# --- SEC-03 rep token -------------------------------------------------------


def test_test_suite_is_pinned_to_its_own_rep_token() -> None:
    # tests/conftest.py overrides whatever REP_ACCESS_TOKEN .env sets, so the
    # README setup (the developer picks their own code) keeps the suite green.
    assert settings.rep_access_token == "test-rep-token"
    assert REP_HEADERS == {"X-Rep-Token": "test-rep-token"}


@pytest.mark.parametrize("token", ["", "wrong-token"])
def test_an_empty_or_wrong_rep_token_is_refused(app_client: TestClient, token: str) -> None:
    response = app_client.get("/api/rep/questions", headers={"X-Rep-Token": token})
    error = _assert_envelope(response, 401, "UNAUTHORIZED")
    assert error["message"] == "קוד הגישה לנציג חסר או שגוי"


def test_a_blank_configured_rep_token_stops_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "rep_access_token", " ")
    with pytest.raises(StartupConfigError, match="REP_ACCESS_TOKEN"), TestClient(create_app()):
        pass
