"""MFA endpoints (AGENTS_16 §2.5 + §2.7 + §4 tests).

Hermetic: in-memory auth store + a real TOTP service + a fixed MFA encryption
key. The auth FastAPI app runs for real so the /auth/mfa/* + /auth/login/mfa
contracts are genuinely exercised, including the MFA-required login gate.
"""

from __future__ import annotations

import pyotp
import pytest

from tests.auth.conftest import (
    JWT_SECRET,
    SEED_ADMIN_EMAIL,
    SEED_ADMIN_PASSWORD,
    auth_headers,
    login_as,
)


@pytest.fixture
def mfa_settings():
    from fany_auth import AuthSettings

    return AuthSettings(
        jwt_secret=JWT_SECRET,
        mfa_encryption_key="mfa-key-32-bytes-xxxxxxxxxxxx",
        sso_encryption_key="sso-key-32-bytes-xxxxxxxxxxxx",
    )


@pytest.fixture
def mfa_client(mfa_settings):
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=mfa_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=mfa_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    return TestClient(app)


def test_enable_mfa_generates_secret_and_backup_codes(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    resp = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "secret" in body
    assert "qr_code_url" in body
    assert body["qr_code_url"].startswith("otpauth://totp/")
    assert len(body["backup_codes"]) == 8


def test_verify_mfa_code_enables_mfa(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    resp = mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["verified"] is True


def test_verify_mfa_rejects_bad_code(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    )
    resp = mfa_client.post("/auth/mfa/verify", json={"code": "000000"}, headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.json()["verified"] is False


def test_login_requires_mfa_when_enabled(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    assert mfa_client.post(
        "/auth/mfa/verify", json={"code": code}, headers=auth_headers(token)
    ).json()["verified"]

    # Login without MFA code -> mfa_required.
    resp = mfa_client.post(
        "/auth/login",
        json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD},
    )
    assert resp.status_code == 200
    assert resp.json()["mfa_required"] is True


def test_login_with_mfa_completes(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    code2 = pyotp.TOTP(setup["secret"]).now()
    resp = mfa_client.post(
        "/auth/login/mfa",
        json={
            "email": SEED_ADMIN_EMAIL,
            "password": SEED_ADMIN_PASSWORD,
            "mfa_code": code2,
        },
    )
    assert resp.status_code == 200, resp.text
    assert "access_token" in resp.json()
    assert resp.json()["user"]["email"] == SEED_ADMIN_EMAIL


def test_login_mfa_rejects_bad_code(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))
    resp = mfa_client.post(
        "/auth/login/mfa",
        json={
            "email": SEED_ADMIN_EMAIL,
            "password": SEED_ADMIN_PASSWORD,
            "mfa_code": "000000",
        },
    )
    assert resp.status_code == 401


def test_backup_code_works_as_login_fallback(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    # Use a backup code as the MFA code on login.
    backup = setup["backup_codes"][0]
    resp = mfa_client.post(
        "/auth/login/mfa",
        json={
            "email": SEED_ADMIN_EMAIL,
            "password": SEED_ADMIN_PASSWORD,
            "mfa_code": backup,
        },
    )
    assert resp.status_code == 200, resp.text
    assert "access_token" in resp.json()


def test_backup_code_is_single_use(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    backup = setup["backup_codes"][0]
    # First use succeeds.
    assert (
        mfa_client.post(
            "/auth/login/mfa",
            json={
                "email": SEED_ADMIN_EMAIL,
                "password": SEED_ADMIN_PASSWORD,
                "mfa_code": backup,
            },
        ).status_code
        == 200
    )
    # Second use fails (single-use).
    resp = mfa_client.post(
        "/auth/login/mfa",
        json={
            "email": SEED_ADMIN_EMAIL,
            "password": SEED_ADMIN_PASSWORD,
            "mfa_code": backup,
        },
    )
    assert resp.status_code == 401


def test_regenerate_backup_codes(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    resp = mfa_client.post(
        "/auth/mfa/backup-codes",
        json={"password": SEED_ADMIN_PASSWORD},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    new_codes = resp.json()["backup_codes"]
    assert len(new_codes) == 8
    assert new_codes != setup["backup_codes"]


def test_disable_mfa(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    code2 = pyotp.TOTP(setup["secret"]).now()
    resp = mfa_client.post(
        "/auth/mfa/disable",
        json={"password": SEED_ADMIN_PASSWORD, "code": code2},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    # Login no longer requires MFA.
    resp = mfa_client.post(
        "/auth/login",
        json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD},
    )
    assert "access_token" in resp.json()


def test_disable_mfa_rejects_wrong_password(mfa_client) -> None:
    token = login_as(mfa_client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    setup = mfa_client.post(
        "/auth/mfa/enable", json={"password": SEED_ADMIN_PASSWORD}, headers=auth_headers(token)
    ).json()
    code = pyotp.TOTP(setup["secret"]).now()
    mfa_client.post("/auth/mfa/verify", json={"code": code}, headers=auth_headers(token))

    code2 = pyotp.TOTP(setup["secret"]).now()
    resp = mfa_client.post(
        "/auth/mfa/disable",
        json={"password": "wrong-password", "code": code2},
        headers=auth_headers(token),
    )
    assert resp.status_code == 401


def test_mfa_endpoints_require_auth(mfa_client) -> None:
    resp = mfa_client.post("/auth/mfa/enable")
    assert resp.status_code == 401
