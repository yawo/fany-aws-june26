"""Real login through the BFF (P1-1/P1-2/P2-2/P3-3).

The BFF verifies credentials at the auth service and derives the principal
(user id, org, role) from the authoritative response — never from a
browser-supplied body.
"""

from __future__ import annotations

from tests.portal.conftest import auth_headers


def test_login_with_password_issues_bff_token(bff) -> None:
    resp = bff.post("/bff/auth/login", json={"email": "a@b.co", "password": "correct-horse"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]

    who = bff.get("/bff/auth/whoami", headers=auth_headers(token)).json()
    assert who["user_id"] == "user-42"
    # P2-2: org id comes from the verified login, not a self-asserted field.
    assert who["org_id"] == "org-9"
    assert who["client_id"] == "org-9"
    # P3-3: role is surfaced so the SPA can gate the Admin tab.
    assert who["role"] == "analyst"


def test_login_admin_role_is_carried(bff) -> None:
    resp = bff.post("/bff/auth/login", json={"email": "admin@b.co", "password": "correct-horse"})
    token = resp.json()["access_token"]
    assert bff.get("/bff/auth/whoami", headers=auth_headers(token)).json()["role"] == "admin"


def test_login_bad_password_is_401(bff) -> None:
    resp = bff.post("/bff/auth/login", json={"email": "a@b.co", "password": "wrong"})
    assert resp.status_code == 401


def test_dev_token_mint_disabled_outside_dev(bff, monkeypatch) -> None:
    # P1-1: the self-asserted token mint must not work in production.
    monkeypatch.setenv("FANY_ENV", "production")
    resp = bff.post("/bff/auth/token", json={"user_id": "u", "client_id": "c", "deal_ids": []})
    assert resp.status_code == 404


def test_google_login_redirects_to_consent(bff) -> None:
    resp = bff.get("/auth/google", follow_redirects=False)
    assert resp.status_code == 302
    assert "accounts.google.com" in resp.headers["location"]


def test_google_callback_sets_token_and_redirects(bff) -> None:
    resp = bff.get("/auth/google/callback", params={"code": "abc", "state": "s"})
    assert resp.status_code == 200
    # The callback hands the BFF token to the SPA via sessionStorage.
    assert "fany.bff.token" in resp.text
    assert "location.replace('/')" in resp.text


def test_google_callback_missing_code_is_400(bff) -> None:
    resp = bff.get("/auth/google/callback")
    assert resp.status_code == 400


def test_google_login_auth_unreachable_is_503_not_500(bff, monkeypatch) -> None:
    import httpx

    from fany_portal.clients import AuthClient

    def _boom(self, *, state=None):  # type: ignore[no-untyped-def]
        raise httpx.ConnectError("Name or service not known")

    monkeypatch.setattr(AuthClient, "google_authorize_location", _boom)
    resp = bff.get("/auth/google", follow_redirects=False)
    assert resp.status_code == 503
    assert resp.json()["detail"] == "auth service unavailable"
