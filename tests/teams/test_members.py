"""Team membership tests (AGENTS_17 §5)."""

from __future__ import annotations

from tests.teams.conftest import (
    ADMIN_USER,
    ANALYST_USER,
    admin_headers,
    analyst_headers,
    member_headers,
)


def _create_team_with_lead(client, lead_user_id: str) -> str:
    """Create a team (admin) + add ``lead_user_id`` as a lead member."""
    create = client.post("/teams", json={"name": "Team"}, headers=admin_headers())
    team_id = create.json()["id"]
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": lead_user_id, "role": "lead"},
        headers=admin_headers(),
    )
    return team_id


def test_add_member_admin(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    resp = client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["success"] is True


def test_lead_can_add_member(client) -> None:
    lead_user = "01HK153X000000000000000020"
    team_id = _create_team_with_lead(client, lead_user)
    resp = client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=member_headers(lead_user),
    )
    assert resp.status_code == 200


def test_member_cannot_add_member(client) -> None:
    # Make ADMIN_USER a lead (so they can add the member user below).
    team_id = _create_team_with_lead(client, ADMIN_USER)
    # Add ANALYST_USER as a plain member.
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    # The member tries to add another user -> 403.
    other_user = "01HK153X000000000000000030"
    resp = client.post(
        f"/teams/{team_id}/members",
        json={"user_id": other_user, "role": "member"},
        headers=member_headers(ANALYST_USER),
    )
    assert resp.status_code == 403


def test_change_member_role(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    resp = client.put(
        f"/teams/{team_id}/members/{ANALYST_USER}",
        json={"role": "lead"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    members = client.get(f"/teams/{team_id}/members", headers=admin_headers()).json()["members"]
    member = next(m for m in members if m["user_id"] == ANALYST_USER)
    assert member["role"] == "lead"


def test_remove_member(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    resp = client.delete(f"/teams/{team_id}/members/{ANALYST_USER}", headers=admin_headers())
    assert resp.status_code == 200
    members = client.get(f"/teams/{team_id}/members", headers=admin_headers()).json()["members"]
    assert not any(m["user_id"] == ANALYST_USER for m in members)


def test_list_members(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    resp = client.get(f"/teams/{team_id}/members", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any(m["user_id"] == ADMIN_USER for m in body["members"])


def test_member_can_view_members(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    resp = client.get(f"/teams/{team_id}/members", headers=member_headers(ANALYST_USER))
    assert resp.status_code == 200


def test_non_member_cannot_view_members(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    resp = client.get(f"/teams/{team_id}/members", headers=analyst_headers())
    assert resp.status_code == 403


def test_duplicate_member_rejected(client) -> None:
    team_id = _create_team_with_lead(client, ADMIN_USER)
    resp = client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    resp = client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    assert resp.status_code == 409
