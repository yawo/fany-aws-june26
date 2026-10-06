"""SSO robustness: malformed SAML/OIDC responses return 400, not 500.

Regression for the route-layer error mapping (AGENTS_16 §2.5): a malformed
``SAMLResponse`` / missing OIDC code must surface as a 4xx, never leak as an
unhandled 500.
"""

from __future__ import annotations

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


@pytest.fixture
def sso_client(sso_settings):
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
            InMemorySessionStore(),
            refresh_token_expire_days=sso_settings.refresh_token_expire_days,
        ),
        password_service=PasswordService(),
    )
    return TestClient(app)


def _configure_saml(client, token: str) -> None:
    client.post(
        "/admin/sso",
        json={
            "organization_id": ORG_ID,
            "provider_type": "saml",
            "name": "Okta",
            "config": {
                "entry_point": "https://sso.okta.com/app/fany/sso",
                "certificate": "cert-pem",
                "issuer": "https://fany.example/sp",
            },
            "attribute_mapping": {"email": "email", "name": "name", "groups": "groups"},
        },
        headers=auth_headers(token),
    )


def test_malformed_saml_response_returns_400(sso_client) -> None:
    token = login_as(sso_client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    _configure_saml(sso_client, token)
    resp = sso_client.get(
        f"/auth/sso/{ORG_ID}/callback", params={"SAMLResponse": "!!!not-base64!!!"}
    )
    assert resp.status_code == 400, resp.text
    assert "malformed" in resp.json()["detail"].lower()


def test_missing_saml_response_returns_400(sso_client) -> None:
    token = login_as(sso_client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    _configure_saml(sso_client, token)
    resp = sso_client.get(f"/auth/sso/{ORG_ID}/callback")
    assert resp.status_code == 400, resp.text


def test_malformed_oidc_code_returns_400(sso_client) -> None:
    # Configure an OIDC provider so the callback routes into the OIDC branch
    # without a SAMLResponse.
    token = login_as(sso_client, "admin@fany.example", SEED_ADMIN_PASSWORD)["access_token"]
    sso_client.post(
        "/admin/sso",
        json={
            "organization_id": ORG_ID,
            "provider_type": "oidc",
            "name": "Google",
            "config": {
                "discovery_url": "https://accounts.google.com/.well-known/openid-configuration",
                "client_id": "client-id",
                "client_secret": "client-secret",
            },
            "attribute_mapping": {"email": "email", "name": "name", "groups": "groups"},
        },
        headers=auth_headers(token),
    )
    # Delete the SAML config so only the OIDC config resolves for this org.
    resp = sso_client.get(f"/auth/sso/{ORG_ID}/callback", params={"code": "bogus-code"})
    # The OIDC token exchange fails (no live IdP); the route must surface a
    # 4xx (400 from OidcError), never a 500.
    assert resp.status_code == 400, resp.text


def test_saml_skip_requires_the_explicit_flag_and_never_production(monkeypatch) -> None:
    """REVIEW_OPUS_OCT M2: FANY_ENV=dev alone no longer disables signature checks."""
    import pytest
    from fany_auth.services.saml_service import SamlError, SamlService

    verify = SamlService._verify_signature
    monkeypatch.setenv("FANY_ENV", "dev")
    monkeypatch.delenv("FANY_SAML_INSECURE_SKIP_VERIFY", raising=False)
    with pytest.raises(SamlError):
        verify(SamlService.__new__(SamlService), "<Response/>", "cert")
    monkeypatch.setenv("FANY_SAML_INSECURE_SKIP_VERIFY", "1")
    verify(SamlService.__new__(SamlService), "<Response/>", "cert")  # explicit dev skip
    monkeypatch.setenv("FANY_ENV", "production")
    with pytest.raises(SamlError, match="refused in production"):
        verify(SamlService.__new__(SamlService), "<Response/>", "cert")
