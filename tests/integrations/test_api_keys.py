"""API key management tests (AGENTS_18 §5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.integrations.conftest import (
    admin_headers,
    analyst_headers,
)


def test_create_api_key_returns_full_key_once(client: TestClient) -> None:
    resp = client.post(
        "/settings/api-keys",
        json={
            "name": "Integration key",
            "scopes": ["read:deals", "read:analyses"],
            "expires_at": None,
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["key"].startswith("fany_")
    assert body["key_prefix"]
    assert body["id"]
    # The full key is not returned on list.
    listed = client.get("/settings/api-keys", headers=admin_headers()).json()
    assert listed["api_keys"][0]["name"] == "Integration key"
    assert "key" not in listed["api_keys"][0]
    assert listed["api_keys"][0]["key_prefix"] == body["key_prefix"]


def test_create_api_key_unknown_scope_rejected(client: TestClient) -> None:
    resp = client.post(
        "/settings/api-keys",
        json={"name": "k", "scopes": ["unknown:scope"]},
        headers=admin_headers(),
    )
    assert resp.status_code == 400


def test_api_key_auth_works(client: TestClient) -> None:
    created = client.post(
        "/settings/api-keys",
        json={"name": "k", "scopes": ["read:deals", "read:analyses"]},
        headers=admin_headers(),
    ).json()
    raw_key = created["key"]
    resp = client.get("/api/v1/whoami", headers={"Authorization": f"Bearer {raw_key}"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["authenticated"] is True
    assert body["key_prefix"] == created["key_prefix"]
    assert "read:deals" in body["scopes"]


def test_api_key_missing_bearer_rejected(client: TestClient) -> None:
    resp = client.get("/api/v1/whoami")
    assert resp.status_code == 401
    resp = client.get("/api/v1/whoami", headers={"Authorization": "not-a-bearer"})
    assert resp.status_code == 401


def test_api_key_invalid_rejected(client: TestClient) -> None:
    resp = client.get("/api/v1/whoami", headers={"Authorization": "Bearer fany_invalid"})
    assert resp.status_code == 401


def test_api_key_wrong_scope_forbidden(client: TestClient) -> None:
    created = client.post(
        "/settings/api-keys",
        json={"name": "readonly", "scopes": ["read:deals"]},
        headers=admin_headers(),
    ).json()
    raw_key = created["key"]
    # write:deals is required for POST /api/v1/deals.
    resp = client.post("/api/v1/deals", headers={"Authorization": f"Bearer {raw_key}"})
    assert resp.status_code == 403


def test_api_key_correct_scope_allowed(client: TestClient) -> None:
    created = client.post(
        "/settings/api-keys",
        json={"name": "write", "scopes": ["write:deals"]},
        headers=admin_headers(),
    ).json()
    raw_key = created["key"]
    resp = client.post("/api/v1/deals", headers={"Authorization": f"Bearer {raw_key}"})
    assert resp.status_code == 200


def test_api_key_usage_logging(client: TestClient) -> None:
    created = client.post(
        "/settings/api-keys",
        json={"name": "k", "scopes": ["read:deals"]},
        headers=admin_headers(),
    ).json()
    api_key_id = created["id"]
    raw_key = created["key"]
    # Make a request that logs usage.
    client.get("/api/v1/deals", headers={"Authorization": f"Bearer {raw_key}"})
    usage = client.get(f"/settings/api-keys/{api_key_id}/usage", headers=admin_headers()).json()
    assert usage["summary"]["total_requests"] >= 1
    assert "/api/v1/deals" in usage["summary"]["by_endpoint"]
    assert any(u["endpoint"] == "/api/v1/deals" for u in usage["usage"])


def test_delete_api_key(client: TestClient) -> None:
    created = client.post(
        "/settings/api-keys",
        json={"name": "k", "scopes": ["read:deals"]},
        headers=admin_headers(),
    ).json()
    api_key_id = created["id"]
    raw_key = created["key"]
    resp = client.delete(f"/settings/api-keys/{api_key_id}", headers=admin_headers())
    assert resp.status_code == 200
    # The key no longer authenticates.
    assert (
        client.get("/api/v1/whoami", headers={"Authorization": f"Bearer {raw_key}"}).status_code
        == 401
    )


def test_api_key_isolated_per_user(client: TestClient) -> None:
    # Admin creates a key.
    created = client.post(
        "/settings/api-keys",
        json={"name": "admin key", "scopes": ["read:deals"]},
        headers=admin_headers(),
    ).json()
    # Analyst cannot see the admin's keys.
    listed = client.get("/settings/api-keys", headers=analyst_headers()).json()
    assert listed["api_keys"] == []
    # Analyst cannot delete the admin's key.
    resp = client.delete(f"/settings/api-keys/{created['id']}", headers=analyst_headers())
    assert resp.status_code == 403


def test_api_key_validation_round_trip() -> None:
    """The stored key hash is never compared in plaintext."""
    from fany_integrations import APIKeyService, InMemoryIntegrationsStore

    store = InMemoryIntegrationsStore()
    service = APIKeyService(store)
    api_key, raw_key = service.create_key(
        user_id="01HK153X000000000000000010",
        name="k",
        scopes=["read:deals"],
        expires_at=None,
    )
    # The stored row carries the hash, not the raw key.
    assert api_key.key_hash != raw_key
    assert "fany_" not in api_key.key_hash
    # Validation succeeds.
    validated = service.validate(raw_key)
    assert validated is not None
    assert validated.id == api_key.id
    # Validation fails for a tampered key.
    assert service.validate(raw_key + "x") is None
