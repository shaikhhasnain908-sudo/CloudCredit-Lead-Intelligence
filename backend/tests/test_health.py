"""Tests for health and OpenAPI documentation availability."""

from fastapi.testclient import TestClient


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["database_backend"] == "sqlite"
    assert payload["app_name"] == "CloudCredit Lead Intelligence"


def test_openapi_docs_available(client: TestClient) -> None:
    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    schema_response = client.get("/openapi.json")
    assert schema_response.status_code == 200
    schema = schema_response.json()
    assert "/auth/login" in schema["paths"]
    assert "/auth/me" in schema["paths"]
    assert "/health" in schema["paths"]
