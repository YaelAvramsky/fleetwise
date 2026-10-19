from fastapi.testclient import TestClient

from app.main import app


def test_health_returns_200() -> None:
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_reports_loaded_data() -> None:
    with TestClient(app) as client:  # "with" runs the lifespan, so data is loaded
        response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["dataLoaded"] is True
    assert body["catalogueCount"] == 20
    assert body["occupationCount"] == 14
    assert body["vehicleCount"] == 77988
    assert body["warnings"] == []
