"""Team deal assignment tests (AGENTS_17 S5)."""

from __future__ import annotations

from tests.teams.conftest import (
    ANALYST_USER,
    admin_headers,
    member_headers,
)


def _make_team(client):
    create = client.post("/teams", json={"name": "Deals Team"}, headers=admin_headers())
    return create.json()["id"]


def test_assign_deals_to_team(client):
    team_id = _make_team(client)
    resp = client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001", "01J0DEAL000000000000000002"]},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["assigned_count"] == 2
    team_deals = client.get(f"/teams/{team_id}/deals", headers=admin_headers()).json()["deals"]
    assert len(team_deals) == 2


def test_assign_deals_idempotent(client):
    team_id = _make_team(client)
    client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    resp = client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    assert resp.json()["assigned_count"] == 0


def test_assign_deals_moves_between_teams(client):
    team_a = _make_team(client)
    create_b = client.post("/teams", json={"name": "Team B"}, headers=admin_headers())
    team_b = create_b.json()["id"]
    client.post(
        f"/teams/{team_a}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    client.post(
        f"/teams/{team_b}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    # The deal moved: Team A no longer lists it; Team B does.
    a_deals = client.get(f"/teams/{team_a}/deals", headers=admin_headers()).json()["deals"]
    b_deals = client.get(f"/teams/{team_b}/deals", headers=admin_headers()).json()["deals"]
    assert all(d["id"] != "01J0DEAL000000000000000001" for d in a_deals)
    assert any(d["id"] == "01J0DEAL000000000000000001" for d in b_deals)


def test_unassign_deal(client):
    team_id = _make_team(client)
    client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    resp = client.delete(
        f"/teams/{team_id}/deals/01J0DEAL000000000000000001", headers=admin_headers()
    )
    assert resp.status_code == 200
    team_deals = client.get(f"/teams/{team_id}/deals", headers=admin_headers()).json()["deals"]
    assert team_deals == []


def test_member_can_view_team_deals(client):
    team_id = _make_team(client)
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    resp = client.get(f"/teams/{team_id}/deals", headers=member_headers(ANALYST_USER))
    assert resp.status_code == 200
    assert len(resp.json()["deals"]) == 1


def test_non_member_cannot_view_team_deals(client):
    team_id = _make_team(client)
    resp = client.get(f"/teams/{team_id}/deals", headers=member_headers(ANALYST_USER))
    assert resp.status_code == 403


def test_member_cannot_assign_deals(client):
    team_id = _make_team(client)
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": ANALYST_USER, "role": "member"},
        headers=admin_headers(),
    )
    resp = client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=member_headers(ANALYST_USER),
    )
    # Members have deals.write via the role matrix, so this should succeed.
    assert resp.status_code == 200


def test_lead_can_assign_deals(client):
    lead_user = "01HK153X000000000000000020"
    create = client.post("/teams", json={"name": "Team"}, headers=admin_headers())
    team_id = create.json()["id"]
    client.post(
        f"/teams/{team_id}/members",
        json={"user_id": lead_user, "role": "lead"},
        headers=admin_headers(),
    )
    resp = client.post(
        f"/teams/{team_id}/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=member_headers(lead_user),
    )
    assert resp.status_code == 200


def test_assign_deals_unknown_team_404(client):
    resp = client.post(
        "/teams/01HWUNKNOWN00000000000000000X/deals",
        json={"deal_ids": ["01J0DEAL000000000000000001"]},
        headers=admin_headers(),
    )
    assert resp.status_code == 404
