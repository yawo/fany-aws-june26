"""User management endpoints (AGENTS_14 §2.3 + §7 tests)."""

from __future__ import annotations

from tests.admin.conftest import admin_headers, analyst_headers

ORG = "01HK153X000000000000000009"  # seeded org


def test_list_users_returns_paginated(client, admin_user) -> None:
    resp = client.get("/admin/users?page=1&limit=10", headers=admin_headers())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data["users"]) <= 10
    assert "total" in data
    assert data["page"] == 1
    assert data["limit"] == 10
    # The seeded admin is present.
    assert any(u["id"] == admin_user for u in data["users"])


def test_invite_user_creates_pending_user(client) -> None:
    resp = client.post(
        "/admin/users/invite",
        json={
            "email": "newuser@example.com",
            "name": "New User",
            "role": "analyst",
            "organization_id": ORG,
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["invite_sent"] is True
    assert "invite_expires_at" in body
    # The new user shows up as pending.
    users = client.get("/admin/users", headers=admin_headers()).json()["users"]
    assert any(u["email"] == "newuser@example.com" and u["status"] == "pending" for u in users)


def test_non_admin_cannot_access_users(client) -> None:
    resp = client.get("/admin/users", headers=analyst_headers())
    assert resp.status_code == 403


def test_missing_headers_returns_401(client) -> None:
    resp = client.get("/admin/users")
    assert resp.status_code == 401


def test_role_change_persists_and_emits_audit(client) -> None:
    # Invite an analyst, then promote to admin.
    invite = client.post(
        "/admin/users/invite",
        json={
            "email": "role@example.com",
            "name": "Role",
            "role": "analyst",
            "organization_id": ORG,
        },
        headers=admin_headers(),
    ).json()
    user_id = invite["id"]

    resp = client.put(
        f"/admin/users/{user_id}/role",
        json={"role": "admin"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    # Verify persistence.
    users = client.get("/admin/users", headers=admin_headers()).json()["users"]
    assert next(u["role"] for u in users if u["id"] == user_id) == "admin"
    # Verify the audit log was emitted.
    logs = client.get(
        "/admin/audit-logs?action=user.role_changed",
        headers=admin_headers(),
    ).json()["logs"]
    assert len(logs) == 1
    assert logs[0]["resource_type"] == "user"


def test_bulk_deactivate(client) -> None:
    ids = []
    for i in range(3):
        invite = client.post(
            "/admin/users/invite",
            json={
                "email": f"bulk{i}@example.com",
                "name": f"Bulk{i}",
                "role": "analyst",
                "organization_id": ORG,
            },
            headers=admin_headers(),
        ).json()
        ids.append(invite["id"])
    resp = client.post(
        "/admin/users/bulk-deactivate",
        json={"user_ids": ids},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    assert resp.json()["deactivated_count"] == 3


def test_export_users_csv(client) -> None:
    resp = client.get("/admin/users/export", headers=admin_headers())
    assert resp.status_code == 200
    assert "text/csv" in resp.headers.get(
        "content-type", ""
    ) or "application/csv" in resp.headers.get("content-type", "")
    assert "email" in resp.text  # header row


def test_reset_password(client) -> None:
    invite = client.post(
        "/admin/users/invite",
        json={
            "email": "reset@example.com",
            "name": "Reset",
            "role": "analyst",
            "organization_id": ORG,
        },
        headers=admin_headers(),
    ).json()
    resp = client.post(
        f"/admin/users/{invite['id']}/reset-password",
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    assert resp.json()["reset_sent"] is True
