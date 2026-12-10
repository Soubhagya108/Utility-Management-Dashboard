from fastapi.testclient import TestClient

from app.core.config import Settings


def test_application_starts(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 200


def test_root_endpoint(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"message": "Welcome to the Utility Management Dashboard API"}


def test_existing_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_versioned_api_is_registered(client: TestClient) -> None:
    health_response = client.get("/api/v1/health")
    readiness_response = client.get("/api/v1/readiness")

    assert health_response.status_code == 200
    assert health_response.json() == {"status": "healthy"}
    assert readiness_response.status_code == 200
    assert readiness_response.json()["database"]["status"] == "not_configured"


def test_default_cors_configuration(client: TestClient) -> None:
    response = client.get(
        "/",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_origins_load_as_comma_separated_values(monkeypatch) -> None:
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://dashboard.example.com, http://127.0.0.1:5173",
    )

    test_settings = Settings()

    assert test_settings.cors_origins == [
        "https://dashboard.example.com",
        "http://127.0.0.1:5173",
    ]
