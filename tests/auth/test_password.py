"""Password-management endpoints (AGENTS_15 §2.3)."""

from __future__ import annotations

from tests.auth.conftest import (
    SEED_ADMIN_EMAIL,
    SEED_ADMIN_PASSWORD,
    auth_headers,
    login_as,
    random_email,
)


def _reset_token(client, email: str) -> str:
    resp = client.post("/auth/forgot-password", json={"email": email})
    assert resp.status_code == 200, resp.text
    return resp.json()["_dev_reset_token"]


def test_forgot_password_constant_response(client) -> None:
    # Known user -> token is returned (dev envelope).
    known = _reset_token(client, SEED_ADMIN_EMAIL)
    assert known
    # Unknown user -> still 200 with reset_sent=True (no enumeration).
    resp = client.post("/auth/forgot-password", json={"email": random_email()})
    assert resp.status_code == 200
    assert resp.json()["reset_sent"] is True


def test_reset_password_flow(client) -> None:
    token = _reset_token(client, SEED_ADMIN_EMAIL)
    resp = client.post(
        "/auth/reset-password",
        json={"token": token, "new_password": "new-password-123"},
    )
    assert resp.status_code == 200, resp.text

    # Old password no longer works; new password does.
    old = client.post(
        "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD}
    )
    assert old.status_code == 401
    new = client.post(
        "/auth/login",
        json={"email": SEED_ADMIN_EMAIL, "password": "new-password-123"},
    )
    assert new.status_code == 200


def test_reset_password_invalid_token(client) -> None:
    resp = client.post(
        "/auth/reset-password",
        json={"token": "not-a-real-token", "new_password": "new-password-123"},
    )
    assert resp.status_code == 400


def test_reset_token_single_use(client) -> None:
    token = _reset_token(client, SEED_ADMIN_EMAIL)
    first = client.post(
        "/auth/reset-password",
        json={"token": token, "new_password": "new-password-123"},
    )
    assert first.status_code == 200
    second = client.post(
        "/auth/reset-password",
        json={"token": token, "new_password": "another-password-456"},
    )
    assert second.status_code == 400


def test_change_password_requires_auth(client) -> None:
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "x", "new_password": "new-password-123"},
    )
    assert resp.status_code == 401


def test_change_password_wrong_current(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "wrong", "new_password": "new-password-123"},
        headers=auth_headers(data["access_token"]),
    )
    assert resp.status_code == 400


def test_change_password_success(client) -> None:
    data = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": SEED_ADMIN_PASSWORD, "new_password": "changed-pw-123"},
        headers=auth_headers(data["access_token"]),
    )
    assert resp.status_code == 200, resp.text
    # New password logs in.
    new = client.post(
        "/auth/login",
        json={"email": SEED_ADMIN_EMAIL, "password": "changed-pw-123"},
    )
    assert new.status_code == 200
