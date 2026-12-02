"""Authentication and protected route verification tests."""

import os

from fastapi.testclient import TestClient


def test_admin_login_json_and_me(client: TestClient) -> None:
    admin_email = os.environ["ADMIN_EMAIL"]
    admin_password = os.environ["ADMIN_PASSWORD"]

    login_response = client.post(
        "/auth/login",
        json={"email": admin_email, "password": admin_password},
    )
    assert login_response.status_code == 200
    token_data = login_response.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["access_token"]

    me_response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert me_response.status_code == 200
    user = me_response.json()
    assert user["email"] == admin_email
    assert user["role"] == "admin"
    assert user["is_active"] is True


def test_admin_login_oauth2_form_for_swagger_docs(client: TestClient) -> None:
    admin_email = os.environ["ADMIN_EMAIL"]
    admin_password = os.environ["ADMIN_PASSWORD"]

    login_response = client.post(
        "/auth/login",
        data={"username": admin_email, "password": admin_password},
    )
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    protected_response = client.get(
        "/api/leads",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert protected_response.status_code == 200
    assert protected_response.json()["total"] == 0


def test_login_rejects_invalid_credentials(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        json={"email": os.environ["ADMIN_EMAIL"], "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_error"


def test_protected_routes_require_valid_jwt(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/settings").status_code == 401

    invalid_token_res = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer not-a-real-jwt"},
    )
    assert invalid_token_res.status_code == 401
