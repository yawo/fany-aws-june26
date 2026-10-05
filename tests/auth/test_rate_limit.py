"""Test rate limiting fires 429 and account lockout fires 423 (D4, S1, S2)."""

from __future__ import annotations

import os

os.environ.setdefault("FANY_ENV", "dev")

import fany_auth.middleware.rate_limit as rl
import pytest
from fany_auth import (
    AuthSettings,
    InMemoryAuthStore,
    InMemorySessionStore,
    PasswordService,
    SessionService,
    create_app,
)
from fany_auth.storage.repository import SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _enable_and_reset_rate_limit():
    """Enable rate limiting and reset state between tests."""
    old = rl._ENABLED
    rl._ENABLED = True
    rl.reset()
    yield
    rl._ENABLED = old
    rl.reset()


@pytest.fixture
def app_client():
    settings = AuthSettings(
        jwt_secret="test-auth-jwt-secret-min-32-chars-xx",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
    )
    ps = PasswordService()
    store = InMemoryAuthStore(password_service=ps)
    sessions = SessionService(InMemorySessionStore(), refresh_token_expire_days=7)
    app = create_app(settings=settings, store=store, sessions=sessions, password_service=ps)
    return TestClient(app)


class TestPerIpRateLimit:
    def test_allows_under_threshold(self, app_client: TestClient):
        for _ in range(int(rl._MAX_ATTEMPTS) - 1):
            resp = app_client.post(
                "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD}
            )
            assert resp.status_code == 200

    def test_rejects_over_threshold(self, app_client: TestClient):
        for _ in range(int(rl._MAX_ATTEMPTS)):
            app_client.post("/auth/login", json={"email": "x@x.com", "password": "wrong"})
        resp = app_client.post(
            "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD}
        )
        assert resp.status_code == 429


class TestPerAccountLockout:
    def test_locks_after_threshold(self, app_client: TestClient):
        # Override thresholds for test speed
        old_threshold = rl._ACCOUNT_LOCKOUT_THRESHOLD
        rl._ACCOUNT_LOCKOUT_THRESHOLD = 3
        try:
            email = "locktest@example.com"
            # Fail enough times to trigger lockout
            for _ in range(3):
                rl.record_failed_login(email)
            assert rl.is_account_locked(email) is True
        finally:
            rl._ACCOUNT_LOCKOUT_THRESHOLD = old_threshold

    def test_login_rejected_when_locked(self, app_client: TestClient):
        old_threshold = rl._ACCOUNT_LOCKOUT_THRESHOLD
        rl._ACCOUNT_LOCKOUT_THRESHOLD = 3
        try:
            # Fail 3 times with wrong password
            for _ in range(3):
                app_client.post(
                    "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": "wrong"}
                )
            # Now even correct password should get 423
            resp = app_client.post(
                "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD}
            )
            assert resp.status_code == 423
        finally:
            rl._ACCOUNT_LOCKOUT_THRESHOLD = old_threshold

    def test_clears_on_success(self, app_client: TestClient):
        old_threshold = rl._ACCOUNT_LOCKOUT_THRESHOLD
        rl._ACCOUNT_LOCKOUT_THRESHOLD = 5
        try:
            # 2 failures then a success should reset counter
            for _ in range(2):
                app_client.post(
                    "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": "wrong"}
                )
            resp = app_client.post(
                "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": SEED_ADMIN_PASSWORD}
            )
            assert resp.status_code == 200
            # Counter is cleared — 2 more failures should NOT lock
            for _ in range(2):
                app_client.post(
                    "/auth/login", json={"email": SEED_ADMIN_EMAIL, "password": "wrong"}
                )
            assert rl.is_account_locked(SEED_ADMIN_EMAIL) is False
        finally:
            rl._ACCOUNT_LOCKOUT_THRESHOLD = old_threshold
