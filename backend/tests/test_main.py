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
    assert readiness_response.status_code == 503
    assert readiness_response.json()["status"] == "initializing"
    assert readiness_response.json()["database"]["status"] == "not_configured"


def test_readiness_returns_service_unavailable_when_database_is_unavailable(
    client: TestClient,
    monkeypatch,
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    class UnavailableEngine:
        def connect(self):
            raise SQLAlchemyError("private connection detail")

    monkeypatch.setattr(
        "app.api.v1.endpoints.health.get_engine",
        lambda: UnavailableEngine(),
    )

    response = client.get("/api/v1/readiness")

    assert response.status_code == 503
    assert response.json() == {
        "status": "initializing",
        "database": {
            "status": "unavailable",
            "detail": "The configured database is unavailable.",
        },
    }


def test_default_cors_configuration(client: TestClient) -> None:
    response = client.get(
        "/",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_restricts_methods_and_headers(client: TestClient) -> None:
    response = client.options(
        "/api/v1/electricity/readings",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "x-unapproved-header",
        },
    )

    assert response.status_code == 400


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
