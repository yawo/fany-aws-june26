"""Audit log endpoints + SSE + emission (AGENTS_14 §2.3 + §4 + §6 + §7)."""

from __future__ import annotations

from fany_admin import InMemoryAdminStore
from fany_admin.auth import AdminPrincipal

from tests.admin.conftest import ADMIN_USER, admin_headers, analyst_headers


def test_audit_log_emitted_on_user_creation(client) -> None:
    # Invite a user (the AGENTS_14 §7 test shape).
    invite = client.post(
        "/admin/users/invite",
        json={
            "email": "audited@example.com",
            "name": "Audited",
            "role": "analyst",
            "organization_id": "01HK153X000000000000000009",
        },
        headers=admin_headers(),
    ).json()
    # The audit log was emitted.
    logs = client.get(
        "/admin/audit-logs?action=user.invited",
        headers=admin_headers(),
    ).json()["logs"]
    assert len(logs) == 1
    assert logs[0]["resource_type"] == "user"
    assert logs[0]["resource_id"] == invite["id"]


def test_audit_log_filters_by_action(client) -> None:
    # Emit two distinct actions.
    client.post(
        "/admin/users/invite",
        json={
            "email": "a@example.com",
            "name": "A",
            "role": "analyst",
            "organization_id": "01HK153X000000000000000009",
        },
        headers=admin_headers(),
    )
    client.post(
        "/admin/users/invite",
        json={
            "email": "b@example.com",
            "name": "B",
            "role": "analyst",
            "organization_id": "01HK153X000000000000000009",
        },
        headers=admin_headers(),
    )
    invited = client.get(
        "/admin/audit-logs?action=user.invited",
        headers=admin_headers(),
    ).json()["logs"]
    assert len(invited) == 2
    all_logs = client.get("/admin/audit-logs", headers=admin_headers()).json()["logs"]
    assert len(all_logs) >= 2


def test_audit_log_export_csv(client) -> None:
    # Emit at least one action.
    client.post(
        "/admin/users/invite",
        json={
            "email": "exp@example.com",
            "name": "Exp",
            "role": "analyst",
            "organization_id": "01HK153X000000000000000009",
        },
        headers=admin_headers(),
    )
    resp = client.get("/admin/audit-logs/export", headers=admin_headers())
    assert resp.status_code == 200
    assert "action" in resp.text  # header row


def test_audit_log_non_admin_forbidden(client) -> None:
    resp = client.get("/admin/audit-logs", headers=analyst_headers())
    assert resp.status_code == 403


def test_audit_event_published_to_agents08_sink() -> None:
    """AGENTS_14 §4: every admin action also emits an AGENTS_08 AuditEvent."""
    from fany_admin.services.audit_emitter import emit_audit

    class CapturingSink:
        def __init__(self) -> None:
            self.published: list = []

        def publish(self, event) -> None:
            self.published.append(event)

    store = InMemoryAdminStore()
    sink = CapturingSink()
    principal = AdminPrincipal(user_id=ADMIN_USER, role="admin", ip_address="10.0.0.1")
    emit_audit(
        store,
        sink,
        action="user.invited",
        resource_type="user",
        resource_id="01HK153X000000000000000099",
        details={"email": "x@example.com"},
        principal=principal,
        actor_email="admin@fany.example",
    )
    assert len(sink.published) == 1
    event = sink.published[0]
    assert event.event == "user.invited"
    assert event.actor == ADMIN_USER
    assert event.extra["ip_address"] == "10.0.0.1"
    # The local audit_logs row was also written.
    logs, _ = store.list_audit_logs(action="user.invited")
    assert len(logs) == 1


def test_audit_log_actions_cover_seeded_admin_actions(client) -> None:
    """The AGENTS_14 §4 action vocabulary is exercisable end-to-end."""
    # user.invited (above), organization.created, organization.credits_adjusted,
    # feature.enabled, system.maintenance_enabled.
    org = client.post(
        "/admin/organizations",
        json={"name": "Audit Org", "license_tier": "starter", "initial_credits": 1},
        headers=admin_headers(),
    ).json()
    client.put(
        f"/admin/organizations/{org['id']}/credits",
        json={"operation": "add", "amount": 1, "reason": "test"},
        headers=admin_headers(),
    )
    features = client.get("/admin/features", headers=admin_headers()).json()["features"]
    portfolio = next(f for f in features if f["name"] == "portfolio_monitoring")
    client.put(
        f"/admin/features/{portfolio['id']}",
        json={"enabled_globally": True, "rollout_percentage": 100},
        headers=admin_headers(),
    )
    client.put(
        "/admin/system/maintenance",
        json={"enabled": True, "message": "test", "estimated_duration_minutes": 5},
        headers=admin_headers(),
    )
    actions = {
        log["action"]
        for log in client.get("/admin/audit-logs", headers=admin_headers()).json()["logs"]
    }
    assert "organization.created" in actions
    assert "organization.credits_adjusted" in actions
    assert "feature.enabled" in actions
    assert "system.maintenance_enabled" in actions
