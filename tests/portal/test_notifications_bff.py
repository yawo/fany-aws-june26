"""Portal BFF /bff/notifications/* routes (PLAN_ADDITION_1 §15).

Mirrors the AGENTS_13/16/17 BFF tests: 401 without a token, 200 with, and
the notifications service is never called with a browser-supplied user id (the
BFF derives it from the bearer token and forwards it as ``X-User-Id`` /
``X-User-Role`` server-side).
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import NotificationsClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

USER = "analyst-1"
CLIENT = "client-7"


def _notifications_handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    user_id = request.headers.get("X-User-Id", "")
    role = request.headers.get("X-User-Role", "")
    assert user_id, "BFF must forward X-User-Id"
    assert role, "BFF must forward X-User-Role"
    if url == "/notifications" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "notifications": [
                    {
                        "id": "01J0NOT0000000000000000001",
                        "user_id": user_id,
                        "type": "credit.low",
                        "title": "Credits running low",
                        "body": "You have 1 deal credit remaining.",
                        "data": {},
                        "read_at": None,
                        "emailed_at": None,
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ],
                "total": 1,
                "unread": 1,
                "page": 1,
                "limit": 20,
            },
        )
    if url == "/notifications/unread-count" and request.method == "GET":
        return httpx.Response(200, json={"unread": 1})
    if url == "/notifications/read-all" and request.method == "POST":
        return httpx.Response(200, json={"success": True, "marked": 1})
    if url.startswith("/notifications/") and url.endswith("/read") and request.method == "POST":
        return httpx.Response(
            200,
            json={
                "id": url.split("/")[2],
                "user_id": user_id,
                "type": "credit.low",
                "title": "Credits running low",
                "body": "You have 1 deal credit remaining.",
                "data": {},
                "read_at": "2026-01-01T00:00:01Z",
                "emailed_at": None,
                "created_at": "2026-01-01T00:00:00Z",
            },
        )
    if url == "/notifications/preferences" and request.method == "GET":
        return httpx.Response(
            200,
            json={"email_enabled": True, "in_app_enabled": True, "preferences": {}},
        )
    if url == "/notifications/preferences" and request.method == "PUT":
        body = request.read()
        import json

        payload = json.loads(body or b"{}")
        return httpx.Response(
            200,
            json={
                "email_enabled": payload.get("email_enabled", True),
                "in_app_enabled": payload.get("in_app_enabled", True),
                "preferences": {},
            },
        )
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


@pytest.fixture
def notifications_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_notifications_handler)


@pytest.fixture
def notifications_client(
    notifications_transport: httpx.MockTransport,
) -> NotificationsClient:
    return NotificationsClient("http://notifications", transport=notifications_transport)


@pytest.fixture
def bff(notifications_client: NotificationsClient) -> TestClient:
    app = create_app(
        settings=PortalSettings(),
        notifications_client=notifications_client,
    )
    return TestClient(app)


def test_notifications_routes_require_auth(bff: TestClient) -> None:
    for path in (
        "/bff/notifications",
        "/bff/notifications/unread-count",
        "/bff/notifications/preferences",
    ):
        resp = bff.get(path)
        assert resp.status_code == 401, f"{path}: {resp.status_code}"
    for path in ("/bff/notifications/read-all", "/bff/notifications/some-id/read"):
        resp = bff.post(path)
        assert resp.status_code == 401, f"{path}: {resp.status_code}"


def test_list_returns_principal_from_token(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/notifications", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    assert body["unread"] == 1
    assert body["notifications"][0]["type"] == "credit.low"


def test_unread_count_returns_count(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/notifications/unread-count", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["unread"] == 1


def test_mark_read_returns_notification(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.post(
        "/bff/notifications/01J0NOT0000000000000000001/read",
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["read_at"] is not None


def test_read_all_returns_marked(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.post("/bff/notifications/read-all", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["marked"] == 1


def test_preferences_get_and_update(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    get = bff.get("/bff/notifications/preferences", headers=auth_headers(token))
    assert get.status_code == 200, get.text
    assert get.json()["in_app_enabled"] is True

    put = bff.put(
        "/bff/notifications/preferences",
        json={"in_app_enabled": False},
        headers=auth_headers(token),
    )
    assert put.status_code == 200, put.text
    assert put.json()["in_app_enabled"] is False


def test_bff_forwards_server_side_user_not_browser_supplied(
    bff: TestClient,
) -> None:
    """The BFF must derive X-User-Id server-side; a browser-supplied id is
    never trusted (mirrors the AGENTS_16 §5 scoping posture)."""
    seen: dict[str, str] = {}

    def spy(request: httpx.Request) -> httpx.Response:
        seen["user_id"] = request.headers.get("X-User-Id", "")
        seen["role"] = request.headers.get("X-User-Role", "")
        return _notifications_handler(request)

    bff.app.state.notifications_client = NotificationsClient(
        "http://notifications", transport=httpx.MockTransport(spy)
    )
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get(
        "/bff/notifications",
        headers={**auth_headers(token), "X-User-Id": "attacker"},
    )
    assert resp.status_code == 200, resp.text
    assert seen["user_id"] == USER
    assert seen["role"] in {"analyst", "admin"}
