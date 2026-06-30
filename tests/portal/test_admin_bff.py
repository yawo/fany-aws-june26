"""Portal BFF /bff/admin/* routes (AGENTS_14).

The BFF resolves the bearer token to a principal, looks up the principal's
role from the admin service, and forwards it as X-User-Id / X-User-Role so
the admin service enforces RBAC server-side. Mirrors the AGENTS_12/13 BFF
tests: 401 without a token, 200 with an admin principal, the admin service is
never called with a browser-supplied role.
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import AdminClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

ADMIN_USER = "01HK153X000000000000000008"


def _admin_handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    role = request.headers.get("X-User-Role", "")
    user_id = request.headers.get("X-User-Id", "")
    # The BFF must forward X-User-Id + X-User-Role (server-side scoping).
    assert user_id, "BFF must forward X-User-Id"
    assert role, "BFF must forward X-User-Role"
    if role != "admin":
        return httpx.Response(403, json={"detail": "admin role required"})
    if url == "/admin/users" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "users": [
                    {
                        "id": ADMIN_USER,
                        "email": "admin@fany.example",
                        "name": "Fany Admin",
                        "role": "admin",
                        "organization_id": "01HK153X000000000000000009",
                        "organization_name": "Fany",
                        "auth_provider": "email",
                        "status": "active",
                        "last_login_at": None,
                        "created_at": "2026-06-28T00:00:00+00:00",
                    }
                ],
                "total": 1,
                "page": 1,
                "limit": 50,
            },
        )
    if url == "/admin/features" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "features": [
                    {
                        "id": "01HK153X000000000000000001",
                        "name": "portfolio_monitoring",
                        "description": "x",
                        "enabled_globally": False,
                        "rollout_percentage": 100,
                        "override_count": 0,
                    },
                ]
            },
        )
    if url == "/admin/system/status" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "services": [
                    {
                        "name": "ingestion",
                        "status": "healthy",
                        "last_check": "2026-06-28T00:00:00+00:00",
                        "latency_ms": 0,
                    }
                ],
                "overall": "healthy",
            },
        )
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


@pytest.fixture
def admin_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_admin_handler)


@pytest.fixture
def admin_client(admin_transport: httpx.MockTransport) -> AdminClient:
    return AdminClient("http://admin", transport=admin_transport)


@pytest.fixture
def bff(admin_client: AdminClient) -> TestClient:
    app = create_app(
        settings=PortalSettings(),
        admin_client=admin_client,
    )
    return TestClient(app)


def test_admin_bff_requires_token(bff: TestClient) -> None:
    resp = bff.get("/bff/admin/users")
    assert resp.status_code == 401


def test_admin_bff_lists_users_for_admin(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/users", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] == 1
    assert data["users"][0]["role"] == "admin"


def test_admin_bff_lists_features(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/features", headers=auth_headers(token))
    assert resp.status_code == 200
    assert len(resp.json()["features"]) == 1


def test_admin_bff_system_status(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/system/status", headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.json()["overall"] == "healthy"
