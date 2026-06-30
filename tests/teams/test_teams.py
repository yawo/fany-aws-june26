"""Team CRUD + listing tests (AGENTS_17 §5)."""

from __future__ import annotations

from tests.teams.conftest import (
    ADMIN_USER,
    ANALYST_USER,
    SEED_ORG_ID,
    admin_headers,
    analyst_headers,
)


def test_healthz(client) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["service"] == "teams"


def test_create_team_admin(client) -> None:
    resp = client.post(
        "/teams",
        json={"name": "M&A Team", "description": "Mergers and acquisitions focus"},
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "M&A Team"
    assert body["id"]


def test_only_admin_can_create_team(client) -> None:
    resp = client.post(
        "/teams",
        json={"name": "New Team"},
        headers=analyst_headers(),
    )
    assert resp.status_code == 403


def test_create_team_requires_principal(client) -> None:
    resp = client.post("/teams", json={"name": "New Team"})
    assert resp.status_code == 401


def test_create_team_duplicate_name_rejected(client) -> None:
    resp = client.post("/teams", json={"name": "M&A Team"}, headers=admin_headers())
    assert resp.status_code == 201
    resp = client.post("/teams", json={"name": "M&A Team"}, headers=admin_headers())
    assert resp.status_code == 409


def test_list_teams_admin_sees_all(client) -> None:
    client.post("/teams", json={"name": "Team A"}, headers=admin_headers())
    client.post("/teams", json={"name": "Team B"}, headers=admin_headers())
    resp = client.get("/teams", headers=admin_headers())
    assert resp.status_code == 200
    teams = resp.json()["teams"]
    assert {t["name"] for t in teams} == {"Team A", "Team B"}


def test_list_teams_analyst_sees_only_their_teams(client) -> None:
    create = client.post("/teams", json={"name": "Team A"}, headers=admin_headers())
    team_id = create.json()["id"]
    # Add the analyst as a member of Team A only.
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    client.post("/teams", json={"name": "Team B"}, headers=admin_headers())
    resp = client.get("/teams", headers=analyst_headers())
    assert resp.status_code == 200
    teams = resp.json()["teams"]
    assert {t["name"] for t in teams} == {"Team A"}
    # The analyst's role on their team is surfaced.
    assert teams[0]["my_role"] == "member"


def test_get_team_detail_includes_members_and_permissions(client) -> None:
    create = client.post("/teams", json={"name": "M&A Team"}, headers=admin_headers())
    team_id = create.json()["id"]
    resp = client.get(f"/teams/{team_id}", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "M&A Team"
    assert body["organization_id"] == SEED_ORG_ID
    # The creator (admin) is a lead member.
    assert any(m["user_id"] == ADMIN_USER for m in body["members"])
    assert "deals.read" in body["my_permissions"]


def test_update_team(client) -> None:
    create = client.post("/teams", json={"name": "Old Name"}, headers=admin_headers())
    team_id = create.json()["id"]
    resp = client.put(
        f"/teams/{team_id}",
        json={"name": "New Name", "description": "Renamed"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    detail = client.get(f"/teams/{team_id}", headers=admin_headers()).json()
    assert detail["name"] == "New Name"
    assert detail["description"] == "Renamed"


def test_delete_team_admin(client) -> None:
    create = client.post("/teams", json={"name": "Bye"}, headers=admin_headers())
    team_id = create.json()["id"]
    resp = client.delete(f"/teams/{team_id}", headers=admin_headers())
    assert resp.status_code == 200
    assert client.get(f"/teams/{team_id}", headers=admin_headers()).status_code == 404


def test_delete_team_non_admin_forbidden(client) -> None:
    create = client.post("/teams", json={"name": "Bye"}, headers=admin_headers())
    team_id = create.json()["id"]
    resp = client.delete(f"/teams/{team_id}", headers=analyst_headers())
    assert resp.status_code == 403


def test_get_team_non_member_forbidden(client) -> None:
    create = client.post("/teams", json={"name": "Private"}, headers=admin_headers())
    team_id = create.json()["id"]
    resp = client.get(f"/teams/{team_id}", headers=analyst_headers())
    assert resp.status_code == 403


def test_get_team_unknown_returns_404(client) -> None:
    resp = client.get("/teams/01HWUNKNOWN00000000000000000X", headers=admin_headers())
    assert resp.status_code == 404
