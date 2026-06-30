"""Notifications service §15.3 endpoints (PLAN_ADDITION_1 §15).

Covers the contract surface: 401 without a principal, the closed §15.2 type
vocabulary, pagination + unread count, mark-one/read-all, preferences GET/PUT,
the admin-only ``/emit`` fan-in, and the in-app toggle (a user who turned off
in-app notifications gets no row). Mirrors the AGENTS_13/16 hermetic BFF tests.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.notifications.conftest import headers


def test_list_requires_principal(client: TestClient) -> None:
    resp = client.get("/notifications")
    assert resp.status_code == 401


def test_unread_count_requires_principal(client: TestClient) -> None:
    resp = client.get("/notifications/unread-count")
    assert resp.status_code == 401


def test_read_all_requires_principal(client: TestClient) -> None:
    resp = client.post("/notifications/read-all")
    assert resp.status_code == 401


def test_mark_read_requires_principal(client: TestClient) -> None:
    resp = client.post("/notifications/some-id/read")
    assert resp.status_code == 401


def test_preferences_get_requires_principal(client: TestClient) -> None:
    resp = client.get("/notifications/preferences")
    assert resp.status_code == 401


def test_emit_requires_admin(client: TestClient, user_id: str) -> None:
    # An analyst cannot fan a notification into another user's inbox.
    resp = client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "credit.low", "title": "t", "body": "b"},
        headers=headers(user_id, role="analyst"),
    )
    assert resp.status_code == 403


def test_emit_persists_for_admin_and_lists_newest_first(
    client: TestClient, user_id: str, admin_id: str
) -> None:
    for title in ("first", "second"):
        resp = client.post(
            "/notifications/emit",
            json={
                "user_id": user_id,
                "type": "credit.low",
                "title": title,
                "body": f"body-{title}",
                "data": {"deal_id": "01J0DEAL000000000000000001"},
            },
            headers=headers(admin_id, role="admin"),
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["persisted"] is True

    resp = client.get("/notifications", headers=headers(user_id))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 2
    assert body["unread"] == 2
    assert [n["title"] for n in body["notifications"]] == ["second", "first"]
    assert body["notifications"][0]["data"]["deal_id"] == "01J0DEAL000000000000000001"


def test_emit_rejects_unknown_type(client: TestClient, user_id: str, admin_id: str) -> None:
    resp = client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "not.a.real.type", "title": "t", "body": "b"},
        headers=headers(admin_id, role="admin"),
    )
    assert resp.status_code == 422


def test_unread_count_after_emit(client: TestClient, user_id: str, admin_id: str) -> None:
    client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "flag.detected", "title": "t", "body": "b"},
        headers=headers(admin_id, role="admin"),
    )
    resp = client.get("/notifications/unread-count", headers=headers(user_id))
    assert resp.status_code == 200
    assert resp.json()["unread"] == 1


def test_mark_read_then_unread_drops(client: TestClient, user_id: str, admin_id: str) -> None:
    emit = client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "flag.detected", "title": "t", "body": "b"},
        headers=headers(admin_id, role="admin"),
    )
    notif_id = emit.json()["id"]

    marked = client.post(f"/notifications/{notif_id}/read", headers=headers(user_id))
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None

    count = client.get("/notifications/unread-count", headers=headers(user_id))
    assert count.json()["unread"] == 0


def test_mark_read_404_for_foreign_notification(
    client: TestClient, user_id: str, admin_id: str
) -> None:
    emit = client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "flag.detected", "title": "t", "body": "b"},
        headers=headers(admin_id, role="admin"),
    )
    notif_id = emit.json()["id"]
    other = "01J0USER000000000000000099"
    resp = client.post(f"/notifications/{notif_id}/read", headers=headers(other))
    assert resp.status_code == 404


def test_read_all_marks_every_unread(client: TestClient, user_id: str, admin_id: str) -> None:
    for _ in range(3):
        client.post(
            "/notifications/emit",
            json={"user_id": user_id, "type": "credit.low", "title": "t", "body": "b"},
            headers=headers(admin_id, role="admin"),
        )
    resp = client.post("/notifications/read-all", headers=headers(user_id))
    assert resp.status_code == 200
    assert resp.json()["marked"] == 3
    assert client.get("/notifications/unread-count", headers=headers(user_id)).json()["unread"] == 0


def test_preferences_get_and_partial_update(client: TestClient, user_id: str) -> None:
    get = client.get("/notifications/preferences", headers=headers(user_id))
    assert get.status_code == 200
    assert get.json()["in_app_enabled"] is True

    updated = client.put(
        "/notifications/preferences",
        json={"in_app_enabled": False},
        headers=headers(user_id),
    )
    assert updated.status_code == 200
    assert updated.json()["in_app_enabled"] is False
    # email_enabled kept its default.
    assert updated.json()["email_enabled"] is True


def test_emit_suppressed_when_in_app_disabled(
    client: TestClient, user_id: str, admin_id: str
) -> None:
    client.put(
        "/notifications/preferences",
        json={"in_app_enabled": False},
        headers=headers(user_id),
    )
    resp = client.post(
        "/notifications/emit",
        json={"user_id": user_id, "type": "credit.low", "title": "t", "body": "b"},
        headers=headers(admin_id, role="admin"),
    )
    assert resp.status_code == 201
    assert resp.json()["persisted"] is False
    listed = client.get("/notifications", headers=headers(user_id)).json()
    assert listed["total"] == 0


def test_pagination(client: TestClient, user_id: str, admin_id: str) -> None:
    for i in range(5):
        client.post(
            "/notifications/emit",
            json={
                "user_id": user_id,
                "type": "system.maintenance",
                "title": f"t{i}",
                "body": "b",
            },
            headers=headers(admin_id, role="admin"),
        )
    page1 = client.get(
        "/notifications", params={"page": 1, "limit": 2}, headers=headers(user_id)
    ).json()
    assert page1["total"] == 5
    assert len(page1["notifications"]) == 2
    page2 = client.get(
        "/notifications", params={"page": 2, "limit": 2}, headers=headers(user_id)
    ).json()
    assert len(page2["notifications"]) == 2
    # No overlap between pages.
    ids1 = {n["id"] for n in page1["notifications"]}
    ids2 = {n["id"] for n in page2["notifications"]}
    assert ids1.isdisjoint(ids2)


def test_healthz(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["service"] == "notifications"
