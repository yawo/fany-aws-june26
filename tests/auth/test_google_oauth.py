"""Google OAuth flow (AGENTS_15 §3 + §5 tests).

The Google client is exercised against an httpx MockTransport returning canned
token + userinfo responses, so the full find-or-create-user + token-issuance
flow runs without network. The id-token verification path (mobile) is covered
via the tokeninfo endpoint mock.
"""

from __future__ import annotations

import httpx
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
from fastapi.testclient import TestClient

from tests.auth.conftest import random_email

CLIENT_ID = "google-client-id-test.apps.googleusercontent.com"
CLIENT_SECRET = "google-client-secret-test"
REDIRECT_URI = "http://localhost:8093/auth/google/callback"


def _google_transport(
    *,
    user_sub: str = "google-123",
    email: str | None = None,
    name: str = "New Google User",
    picture: str | None = "https://example.com/avatar.jpg",
    issuer: str = "accounts.google.com",
    aud: str = CLIENT_ID,
) -> httpx.MockTransport:
    email = email or random_email()
    userinfo = {
        "sub": user_sub,
        "email": email,
        "name": name,
        "picture": picture,
        "iss": issuer,
        "aud": aud,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token" and request.method == "POST":
            # Return an access_token only; the userinfo endpoint supplies the
            # claims (keeps the test independent of JWT signing behaviour).
            return httpx.Response(
                200,
                json={
                    "access_token": "google-access-token",
                    "token_type": "Bearer",
                },
            )
        if url == "https://openidconnect.googleapis.com/v1/userinfo":
            return httpx.Response(200, json=userinfo)
        if url.startswith("https://oauth2.googleapis.com/tokeninfo"):
            return httpx.Response(200, json=userinfo)
        return httpx.Response(404, text=f"unexpected {url}")

    return httpx.MockTransport(handler)


@pytest.fixture
def google_client() -> TestClient:
    settings = AuthSettings(
        jwt_secret="test-auth-jwt-secret-min-32-chars-xx",
        google_client_id=CLIENT_ID,
        google_client_secret=CLIENT_SECRET,
        google_redirect_uri=REDIRECT_URI,
    )
    store = InMemoryAuthStore(password_service=PasswordService())
    sessions = SessionService(
        InMemorySessionStore(),
        refresh_token_expire_days=settings.refresh_token_expire_days,
    )
    google = GoogleOAuthService(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=_google_transport(),
    )
    app = create_app(
        settings=settings,
        store=store,
        sessions=sessions,
        google=google,
        password_service=PasswordService(),
    )
    return TestClient(app)


def test_google_login_redirects_to_consent(google_client: TestClient) -> None:
    resp = google_client.get("/auth/google", params={"state": "xyz"}, follow_redirects=False)
    assert resp.status_code == 302
    assert "accounts.google.com/o/oauth2/v2/auth" in resp.headers["location"]
    assert "state=xyz" in resp.headers["location"]


def test_google_callback_creates_new_user(google_client: TestClient) -> None:
    resp = google_client.get(
        "/auth/google/callback", params={"code": "test-code", "state": "test-state"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_new_user"] is True
    assert "access_token" in body
    assert body["user"]["email"].endswith("@example.com")


def test_google_callback_logs_in_existing_user(google_client: TestClient) -> None:
    first = google_client.get("/auth/google/callback", params={"code": "code-1", "state": "s"})
    assert first.status_code == 200
    assert first.json()["is_new_user"] is True

    # Second callback with the same Google identity must reuse the user.
    second = google_client.get("/auth/google/callback", params={"code": "code-2", "state": "s"})
    assert second.status_code == 200
    assert second.json()["is_new_user"] is False
    assert second.json()["user"]["id"] == first.json()["user"]["id"]


def test_google_callback_rejects_bad_audience(google_client: TestClient) -> None:
    # Build a transport that returns a wrong audience.
    from fany_auth import GoogleOAuthService
    from fany_auth.api.app import create_app as _create

    settings = AuthSettings(
        jwt_secret="test-auth-jwt-secret-min-32-chars-xx",
        google_client_id=CLIENT_ID,
        google_client_secret=CLIENT_SECRET,
        google_redirect_uri=REDIRECT_URI,
    )
    store = InMemoryAuthStore(password_service=PasswordService())
    sessions = SessionService(
        InMemorySessionStore(),
        refresh_token_expire_days=settings.refresh_token_expire_days,
    )
    google = GoogleOAuthService(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=_google_transport(aud="someone-else-client-id"),
    )
    app = _create(
        settings=settings,
        store=store,
        sessions=sessions,
        google=google,
        password_service=PasswordService(),
    )
    client = TestClient(app)
    resp = client.get("/auth/google/callback", params={"code": "code-bad", "state": "s"})
    assert resp.status_code == 400
    assert "invalid audience" in resp.json()["detail"]


def test_google_mobile_flow(google_client: TestClient) -> None:
    # The mobile flow posts an id_token; the tokeninfo mock returns the claims.
    resp = google_client.post(
        "/auth/google/mobile",
        json={"id_token": "any-id-token"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body
    assert body["user"]["email"].endswith("@example.com")


def test_google_callback_missing_code(google_client: TestClient) -> None:
    resp = google_client.get("/auth/google/callback", params={"state": "s"})
    assert resp.status_code == 400


def test_google_mobile_rejects_id_token_missing_claims() -> None:
    # P2-6: the tokeninfo id-token path must fail closed when iss/aud are
    # absent (a non-Google-shaped tokeninfo response could omit them).
    import httpx
    from fany_auth import GoogleOAuthService
    from fany_auth.api.app import create_app as _create

    settings = AuthSettings(
        jwt_secret="test-auth-jwt-secret-min-32-chars-xx",
        google_client_id=CLIENT_ID,
        google_client_secret=CLIENT_SECRET,
        google_redirect_uri=REDIRECT_URI,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        # tokeninfo response deliberately omits iss + aud.
        return httpx.Response(200, json={"sub": "g-1", "email": "x@example.com", "name": "X"})

    google = GoogleOAuthService(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=httpx.MockTransport(handler),
    )
    app = _create(
        settings=settings,
        store=InMemoryAuthStore(password_service=PasswordService()),
        sessions=SessionService(
            InMemorySessionStore(), refresh_token_expire_days=settings.refresh_token_expire_days
        ),
        google=google,
        password_service=PasswordService(),
    )
    resp = TestClient(app).post("/auth/google/mobile", json={"id_token": "tok"})
    assert resp.status_code == 400
    assert "iss/aud" in resp.json()["detail"]


def test_google_callback_provider_error(google_client: TestClient) -> None:
    resp = google_client.get(
        "/auth/google/callback",
        params={"error": "access_denied", "state": "s"},
    )
    assert resp.status_code == 400
    assert "access_denied" in resp.json()["detail"]
