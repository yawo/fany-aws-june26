"""Session-management endpoints (AGENTS_15 §2.3 + §5 tests)."""

from __future__ import annotations

import time

import jwt
from fany_auth.settings import AuthSettings

from tests.auth.conftest import (
    SEED_ADMIN_EMAIL,
    SEED_ADMIN_PASSWORD,
    auth_headers,
    login_as,
)


def test_healthz_returns_200(client) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["service"] == "auth"


def test_login_success(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 900
    assert data["user"]["email"] == SEED_ADMIN_EMAIL
    assert data["user"]["role"] == "admin"
    assert "permissions" not in data["user"]  # permissions live on /auth/me


def test_login_wrong_password(client) -> None:
    resp = client.post(
        "/auth/login",
        json={"email": SEED_ADMIN_EMAIL, "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_login_unknown_user(client) -> None:
    resp = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "whatever"},
    )
    assert resp.status_code == 401


def test_refresh_token_rotates_session(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    refresh = data["refresh_token"]

    resp = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 200, resp.text
    new = resp.json()
    assert new["access_token"] != data["access_token"]
    assert new["refresh_token"] != refresh

    # The old refresh token is revoked (single-use rotation).
    again = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert again.status_code == 401


def test_logout_invalidates_session(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    access = data["access_token"]
    refresh = data["refresh_token"]

    resp = client.post(
        "/auth/logout",
        json={"refresh_token": refresh},
        headers=auth_headers(access),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"success": True}

    # Refresh should fail after logout (AGENTS_15 success criterion).
    again = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert again.status_code == 401


def test_logout_requires_auth(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    resp = client.post(
        "/auth/logout",
        json={"refresh_token": data["refresh_token"]},
    )
    assert resp.status_code == 401


def test_me_returns_permissions(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    resp = client.get("/auth/me", headers=auth_headers(data["access_token"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["email"] == SEED_ADMIN_EMAIL
    assert body["role"] == "admin"
    assert "manage:system" in body["permissions"]
    assert "read:deals" in body["permissions"]


def test_me_rejects_missing_token(client) -> None:
    resp = client.get("/auth/me")
    assert resp.status_code == 401


def test_jwt_middleware_rejects_expired_token(client, settings: AuthSettings) -> None:
    # Hand-craft an expired access token signed with the same secret.
    payload = {
        "sub": "01HK153X000000000000000008",
        "email": SEED_ADMIN_EMAIL,
        "role": "admin",
        "org_id": "01HK153X000000000000000009",
        "permissions": ["manage:system"],
        "iat": int(time.time()) - 3600,
        "exp": int(time.time()) - 60,
        "type": "access",
    }
    expired = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    resp = client.get("/auth/me", headers=auth_headers(expired))
    assert resp.status_code == 401


def test_jwt_middleware_rejects_tampered_token(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    tampered = data["access_token"][:-4] + "AAAA"
    resp = client.get("/auth/me", headers=auth_headers(tampered))
    assert resp.status_code == 401
