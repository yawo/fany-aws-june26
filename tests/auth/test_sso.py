"""SSO endpoints (AGENTS_16 §2.5 + §2.8 + §4 tests).

Hermetic: in-memory auth store + a deterministic SAML service that parses a
hand-crafted SAML response (no live IdP). The OIDC flow uses an httpx
MockTransport so the token + userinfo calls are exercisable.
"""

from __future__ import annotations

import base64

import httpx
import pytest

from tests.auth.conftest import JWT_SECRET, SEED_ADMIN_PASSWORD, auth_headers, login_as

ORG_ID = "01HK153X000000000000000009"


@pytest.fixture
def sso_settings():
    from fany_auth import AuthSettings

    return AuthSettings(
        jwt_secret=JWT_SECRET,
        mfa_encryption_key="mfa-key-32-bytes-xxxxxxxxxxxx",
        sso_encryption_key="sso-key-32-bytes-xxxxxxxxxxxx",
    )


def _saml_response_xml(name_id: str = "user1@sso.example") -> str:
    return (
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol">'
        '<saml:NameID xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion">'
        f"{name_id}</saml:NameID>"
        '<saml:AttributeStatement xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion">'
        '<saml:Attribute Name="email">'
        f"<saml:AttributeValue>{name_id}</saml:AttributeValue>"
        "</saml:Attribute>"
        '<saml:Attribute Name="name"><saml:AttributeValue>SSO User</saml:AttributeValue></saml:Attribute>'
        "</saml:AttributeStatement></samlp:Response>"
    )


def _saml_b64(name_id: str = "user1@sso.example") -> str:
    return base64.b64encode(_saml_response_xml(name_id).encode("utf-8")).decode("ascii")


def _configure_saml(client, token: str, org_id: str = ORG_ID) -> str:
    return client.post(
        "/admin/sso",
        json={
            "organization_id": org_id,
            "provider_type": "saml",
            "name": "Okta",
            "config": {
                "entry_point": "https://sso.okta.com/app/fany/sso",
                "certificate": "cert-pem",
                "issuer": "https://fany.example/sp",
            },
            "attribute_mapping": {
                "email": "email",
                "name": "name",
                "groups": "groups",
            },
        },
        headers=auth_headers(token),
    )


def test_saml_login_redirects_to_idp(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=sso_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    client = TestClient(app)
    token = login_as(client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    assert _configure_saml(client, token).status_code == 200

    resp = client.get(f"/auth/sso/{ORG_ID}", follow_redirects=False)
    assert resp.status_code == 302
    assert "sso.okta.com" in resp.headers["location"]


def test_sso_callback_creates_session(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=sso_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    client = TestClient(app)
    token = login_as(client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    _configure_saml(client, token)

    resp = client.get(f"/auth/sso/{ORG_ID}/callback", params={"SAMLResponse": _saml_b64()})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body
    assert body["is_new_user"] is True
    assert body["user"]["email"] == "user1@sso.example"

    # Second login: same subject -> not a new user.
    resp2 = client.get(f"/auth/sso/{ORG_ID}/callback", params={"SAMLResponse": _saml_b64()})
    assert resp2.json()["is_new_user"] is False


def test_sso_callback_unknown_org_404(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=sso_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    client = TestClient(app)
    resp = client.get(
        "/auth/sso/01HK153X000000000000000099/callback",
        params={"SAMLResponse": _saml_b64()},
    )
    assert resp.status_code == 404


def test_oidc_callback_creates_session(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
    )
    from fany_auth.services.oidc_service import OidcService
    from fastapi.testclient import TestClient

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "oidc-at"})
        if path.endswith("/userinfo"):
            return httpx.Response(
                200,
                json={"sub": "oidc-sub-1", "email": "oidc@example.com", "name": "OIDC User"},
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    oidc = OidcService(client=httpx.Client(transport=transport))

    # Build the app with a custom AuthService so the OIDC mock is wired in.
    # ``create_app`` builds the AuthService internally with a real OidcService,
    # so for the OIDC mock we re-register the routes on a fresh health app with
    # an AuthService that carries the mock OIDC client.
    from fany_auth.routes import register_routes
    from fany_auth.services.auth_service import AuthService
    from fany_auth.services.google_oauth import GoogleOAuthService
    from fany_auth.services.saml_service import SamlService
    from fany_auth.services.totp_service import TotpService
    from fany_obs import build_health_app

    base = build_health_app("auth", ready_fn=lambda: True)
    base.state.auth_settings = sso_settings
    store = InMemoryAuthStore(password_service=PasswordService())
    sessions = SessionService(
        InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
    )
    service = AuthService(
        store=store,
        sessions=sessions,
        settings=sso_settings,
        password_service=PasswordService(),
        totp_service=TotpService(),
        saml_service=SamlService(),
        oidc_service=oidc,
    )
    google = GoogleOAuthService(client_id="", client_secret="", redirect_uri="")
    register_routes(base, service=service, google=google)
    client = TestClient(base)

    token = login_as(client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    client.post(
        "/admin/sso",
        json={
            "organization_id": ORG_ID,
            "provider_type": "oidc",
            "name": "Google",
            "config": {
                "discovery_url": "https://accounts.example.com/token",
                "client_id": "cid",
                "client_secret": "sec",
            },
            "attribute_mapping": {"email": "email", "name": "name", "groups": "groups"},
        },
        headers=auth_headers(token),
    )

    resp = client.get(f"/auth/sso/{ORG_ID}/callback", params={"code": "authcode123"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body
    assert body["user"]["email"] == "oidc@example.com"


def test_admin_sso_crud(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=sso_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    client = TestClient(app)
    token = login_as(client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    headers = auth_headers(token)

    # Create.
    resp = client.post(
        "/admin/sso",
        json={
            "organization_id": ORG_ID,
            "provider_type": "saml",
            "name": "Okta",
            "config": {
                "entry_point": "https://sso.okta.com",
                "certificate": "cert",
                "issuer": "iss",
            },
            "attribute_mapping": {"email": "email", "name": "name", "groups": "groups"},
        },
        headers=headers,
    )
    assert resp.status_code == 200
    sso_id = resp.json()["id"]

    # Update.
    resp = client.put(
        f"/admin/sso/{sso_id}",
        json={"name": "Okta Renamed", "enabled": False},
        headers=headers,
    )
    assert resp.status_code == 200

    # Delete.
    resp = client.delete(f"/admin/sso/{sso_id}", headers=headers)
    assert resp.status_code == 200
    # Second delete -> 404.
    resp = client.delete(f"/admin/sso/{sso_id}", headers=headers)
    assert resp.status_code == 404


def test_admin_sso_requires_admin(sso_settings) -> None:
    from fany_auth import (
        InMemoryAuthStore,
        InMemorySessionStore,
        PasswordService,
        SessionService,
        create_app,
    )
    from fastapi.testclient import TestClient

    app = create_app(
        settings=sso_settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=sso_settings.refresh_token_expire_days
        ),
        password_service=PasswordService(),
    )
    client = TestClient(app)
    # Analyst token (the seeded analyst).
    token = login_as(client, "analyst@fany.example", "fany-analyst-dev-password")["access_token"]
    resp = client.post(
        "/admin/sso",
        json={
            "organization_id": ORG_ID,
            "provider_type": "saml",
            "name": "Okta",
            "config": {"entry_point": "https://x", "certificate": "c", "issuer": "i"},
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 403
