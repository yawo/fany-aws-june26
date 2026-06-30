"""Organization management endpoints (AGENTS_14 §2.3 + §7 tests)."""

from __future__ import annotations

from tests.admin.conftest import admin_headers


def test_list_organizations(client) -> None:
    resp = client.get("/admin/organizations", headers=admin_headers())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "organizations" in data
    assert "total" in data
    # Seeded org is present.
    assert any(o["name"] == "Fany" for o in data["organizations"])


def test_create_organization(client) -> None:
    resp = client.post(
        "/admin/organizations",
        json={"name": "Acme PE", "license_tier": "professional", "initial_credits": 10},
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    org_id = resp.json()["id"]
    # Verify persistence.
    orgs = client.get("/admin/organizations", headers=admin_headers()).json()["organizations"]
    assert any(o["id"] == org_id and o["name"] == "Acme PE" for o in orgs)


def test_adjust_credits(client) -> None:
    # Create an org with 10 credits, then add 5.
    create = client.post(
        "/admin/organizations",
        json={"name": "Credits Co", "license_tier": "starter", "initial_credits": 10},
        headers=admin_headers(),
    ).json()
    resp = client.put(
        f"/admin/organizations/{create['id']}/credits",
        json={"operation": "add", "amount": 5, "reason": "Promotional credit"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["previous_credits"] == 10
    assert body["new_credits"] == 15


def test_subtract_credits_clamps_at_zero(client) -> None:
    create = client.post(
        "/admin/organizations",
        json={"name": "Sub Co", "license_tier": "starter", "initial_credits": 3},
        headers=admin_headers(),
    ).json()
    resp = client.put(
        f"/admin/organizations/{create['id']}/credits",
        json={"operation": "subtract", "amount": 10, "reason": "Usage"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    assert resp.json()["new_credits"] == 0


def test_change_tier(client) -> None:
    create = client.post(
        "/admin/organizations",
        json={"name": "Tier Co", "license_tier": "starter", "initial_credits": 3},
        headers=admin_headers(),
    ).json()
    resp = client.put(
        f"/admin/organizations/{create['id']}/tier",
        json={"tier": "enterprise"},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    orgs = client.get("/admin/organizations?tier=enterprise", headers=admin_headers()).json()[
        "organizations"
    ]
    assert any(o["id"] == create["id"] and o["license_tier"] == "enterprise" for o in orgs)


def test_org_users(client) -> None:
    # Seeded org has the seeded admin user.
    orgs = client.get("/admin/organizations", headers=admin_headers()).json()["organizations"]
    seeded = next(o for o in orgs if o["name"] == "Fany")
    resp = client.get(f"/admin/organizations/{seeded['id']}/users", headers=admin_headers())
    assert resp.status_code == 200
    assert len(resp.json()["users"]) >= 1


def test_org_deals_empty_in_v1(client) -> None:
    orgs = client.get("/admin/organizations", headers=admin_headers()).json()["organizations"]
    seeded = next(o for o in orgs if o["name"] == "Fany")
    resp = client.get(f"/admin/organizations/{seeded['id']}/deals", headers=admin_headers())
    assert resp.status_code == 200
    assert resp.json() == {"deals": []}
