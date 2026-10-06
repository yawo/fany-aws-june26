"""Shared fixtures for auth-service tests (AGENTS_15).

Hermetic: in-memory user + session stores + a fixed JWT secret. The auth
FastAPI app runs for real so the /auth/* contracts are genuinely exercised,
including the RBAC seam (401 without a token, 403 for missing permission).
"""

from __future__ import annotations

import os

os.environ.setdefault("FANY_ENV", "dev")
# Hermetic SAML fixtures are unsigned; the skip is explicit (REVIEW_OPUS_OCT M2).
os.environ.setdefault("FANY_SAML_INSECURE_SKIP_VERIFY", "1")
os.environ.setdefault("FANY_ENABLE_SAML", "1")  # SAML is deferred (off) by default

import secrets

import fany_auth.middleware.rate_limit as _rl
import pytest
from fany_auth import (
    AuthSettings,
    GoogleOAuthService,
    InMemoryAuthStore,
    InMemorySessionStore,
    PasswordService,
    SessionService,
    create_app,
)
from fany_auth.storage.repository import (
    SEED_ADMIN_EMAIL,
    SEED_ADMIN_PASSWORD,
    SEED_ANALYST_EMAIL,
    SEED_ANALYST_PASSWORD,
)
from fastapi.testclient import TestClient

_rl._ENABLED = False

JWT_SECRET = "test-auth-jwt-secret-min-32-chars-xx"


@pytest.fixture
def settings() -> AuthSettings:
    return AuthSettings(
        jwt_secret=JWT_SECRET,
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        google_client_id="google-client-id-test",
        google_client_secret="google-client-secret-test",
        google_redirect_uri="http://localhost:8093/auth/google/callback",
    )


@pytest.fixture
def password_service() -> PasswordService:
    return PasswordService()


@pytest.fixture
def store(password_service: PasswordService) -> InMemoryAuthStore:
    return InMemoryAuthStore(password_service=password_service)


@pytest.fixture
def sessions(settings: AuthSettings) -> SessionService:
    return SessionService(
        InMemorySessionStore(),
        refresh_token_expire_days=settings.refresh_token_expire_days,
    )


@pytest.fixture
def google(settings: AuthSettings) -> GoogleOAuthService:
    return GoogleOAuthService(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_redirect_uri,
    )


@pytest.fixture
def client(
    settings: AuthSettings,
    store: InMemoryAuthStore,
    sessions: SessionService,
    google: GoogleOAuthService,
    password_service: PasswordService,
) -> TestClient:
    app = create_app(
        settings=settings,
        store=store,
        sessions=sessions,
        google=google,
        password_service=password_service,
    )
    return TestClient(app)


def login_as(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def admin_token(client: TestClient) -> str:
    return login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]


def analyst_token(client: TestClient) -> str:
    return login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def random_email() -> str:
    return f"newuser-{secrets.token_hex(4)}@example.com"
