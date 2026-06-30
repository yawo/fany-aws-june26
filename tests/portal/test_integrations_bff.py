"""Portal BFF /bff/integrations/* routes (AGENTS_18).

Mirrors the AGENTS_13/14/16/17 BFF tests: 401 without a token, 200 with, and
the integrations service is never called with a browser-supplied role (the BFF
derives ``X-User-Role`` from the admin store and stamps it server-side).
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import IntegrationsClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

USER = "analyst-1"
CLIENT = "client-7"
ADMIN_USER = "01HK153X000000000000000008"


def _integrations_handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    user_id = request.headers.get("X-User-Id", "")
    role = request.headers.get("X-User-Role", "")
    assert user_id, "BFF must forward X-User-Id"
    assert role, "BFF must forward X-User-Role"
    if url == "/settings/webhooks" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "webhooks": [
                    {
                        "id": "01KW8BFF000000000000000001",
                        "name": "Slack",
                        "url": "https://hooks.slack.com/x",
                        "events": ["analysis.completed"],
                        "enabled": True,
                        "last_triggered_at": None,
                        "last_status": None,
                        "failure_count": 0,
                    }
                ]
            },
        )
    if url == "/settings/webhooks" and request.method == "POST":
        return httpx.Response(
            201,
            json={"id": "01KW8BFF000000000000000002", "name": "New", "secret": "s3cr3t"},
        )
    if url == "/settings/data-rooms" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "connections": [
                    {
                        "id": "01KW8BFF000000000000000003",
                        "provider": "datasite",
                        "name": "Deal Room A",
                        "last_sync_at": None,
                        "sync_status": "never",
                        "document_count": 0,
                        "enabled": True,
                    }
                ]
            },
        )
    if url == "/settings/api-keys" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "api_keys": [
                    {
                        "id": "01KW8BFF000000000000000004",
                        "name": "Integration key",
                        "key_prefix": "fany_abcd",
                        "scopes": ["read:deals"],
                        "expires_at": None,
                        "last_used_at": None,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            },
        )
    if url == "/settings/api-keys" and request.method == "POST":
        return httpx.Response(
            201,
            json={
                "id": "01KW8BFF000000000000000005",
                "name": "k",
                "key": "fany_supersecretkey",
                "key_prefix": "fany_abcd",
            },
        )
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


def _settings() -> PortalSettings:
    return PortalSettings()


@pytest.fixture
def transport() -> httpx.MockTransport:
    return httpx.MockTransport(_integrations_handler)


def _transport() -> httpx.MockTransport:
    return httpx.MockTransport(_integrations_handler)


@pytest.fixture
def integrations(transport: httpx.MockTransport) -> IntegrationsClient:
    return IntegrationsClient("http://integrations", transport=transport)


@pytest.fixture
def bff(integrations: IntegrationsClient) -> TestClient:
    app = create_app(integrations_client=integrations)
    return TestClient(app)


def test_integrations_webhooks_require_auth(bff: TestClient) -> None:
    resp = bff.get("/bff/integrations/webhooks")
    assert resp.status_code == 401


def test_integrations_list_webhooks(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.get("/bff/integrations/webhooks", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["webhooks"][0]["name"] == "Slack"


def test_integrations_create_webhook(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.post(
        "/bff/integrations/webhooks",
        json={
            "name": "New",
            "url": "https://hooks.slack.com/x",
            "events": ["analysis.completed"],
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["secret"] == "s3cr3t"


def test_integrations_list_data_rooms(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.get("/bff/integrations/data-rooms", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["connections"][0]["provider"] == "datasite"


def test_integrations_list_api_keys(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.get("/bff/integrations/api-keys", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["api_keys"][0]["name"] == "Integration key"


def test_integrations_create_api_key(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.post(
        "/bff/integrations/api-keys",
        json={"name": "k", "scopes": ["read:deals"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["key"].startswith("fany_")
