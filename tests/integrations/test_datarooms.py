"""Data room connector tests (AGENTS_18 §5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.integrations.conftest import (
    DEAL_ID,
    admin_headers,
)


def test_list_data_rooms_empty(client: TestClient) -> None:
    resp = client.get("/settings/data-rooms", headers=admin_headers())
    assert resp.status_code == 200
    assert resp.json() == {"connections": []}


def test_create_datasite_connection(client: TestClient) -> None:
    resp = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Deal Room A",
            "credentials": {"access_token": "test-token"},
            "config": {},
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["id"]
    assert body["authorization_url"] is None
    # Visible on list.
    listed = client.get("/settings/data-rooms", headers=admin_headers()).json()
    assert listed["connections"][0]["name"] == "Deal Room A"
    assert listed["connections"][0]["provider"] == "datasite"
    assert listed["connections"][0]["sync_status"] == "never"


def test_create_google_drive_connection_returns_auth_url(client: TestClient) -> None:
    resp = client.post(
        "/settings/data-rooms",
        json={
            "provider": "google_drive",
            "name": "GD",
            "credentials": {
                "client_id": "gd-client-id",
                "client_secret": "gd-secret",
                "redirect_uri": "https://portal.example/oauth",
            },
            "config": {"redirect_uri": "https://portal.example/oauth"},
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["authorization_url"] is not None
    assert "accounts.google.com" in body["authorization_url"]


def test_create_connection_duplicate_name_rejected(client: TestClient) -> None:
    client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Dup",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    )
    resp = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Dup",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 409


def test_sync_documents_pulls_documents(client: TestClient) -> None:
    created = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Sync Room",
            "credentials": {"access_token": "test-token"},
        },
        headers=admin_headers(),
    ).json()
    cid = created["id"]
    resp = client.post(f"/settings/data-rooms/{cid}/sync", headers=admin_headers())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["sync_started"] is True
    assert body["estimated_documents"] > 0
    docs = client.get(f"/settings/data-rooms/{cid}/documents", headers=admin_headers()).json()
    assert len(docs["documents"]) > 0
    assert docs["total"] > 0
    # Connection status updated.
    detail = client.get(f"/settings/data-rooms/{cid}", headers=admin_headers()).json()
    assert detail["sync_status"] == "completed"
    assert detail["last_sync_at"] is not None


def test_sync_documents_with_folder_filter(client: TestClient) -> None:
    created = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Folder Room",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    ).json()
    cid = created["id"]
    client.post(
        f"/settings/data-rooms/{cid}/sync",
        headers=admin_headers(),
        params={"folder": "/Financials"},
    )
    docs = client.get(
        f"/settings/data-rooms/{cid}/documents",
        headers=admin_headers(),
        params={"folder": "/Financials"},
    ).json()
    # Datasite mock returns 2 docs under /Financials (Annual + Interim).
    assert all(d["path"].startswith("/Financials") for d in docs["documents"])


def test_import_document_to_deal(client: TestClient) -> None:
    created = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "Import Room",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    ).json()
    cid = created["id"]
    client.post(f"/settings/data-rooms/{cid}/sync", headers=admin_headers())
    docs = client.get(f"/settings/data-rooms/{cid}/documents", headers=admin_headers()).json()
    doc_id = docs["documents"][0]["id"]
    resp = client.post(
        f"/settings/data-rooms/{cid}/documents/import",
        json={"document_ids": [doc_id], "deal_id": DEAL_ID},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["imported_count"] == 1
    assert body["deals"][0]["deal_id"] == DEAL_ID
    assert body["deals"][0]["fany_document_id"]
    # The document is now synced.
    docs = client.get(
        f"/settings/data-rooms/{cid}/documents",
        headers=admin_headers(),
        params={"synced": True},
    ).json()
    assert any(d["id"] == doc_id for d in docs["documents"])


def test_delete_data_room(client: TestClient) -> None:
    created = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "To Delete",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    ).json()
    cid = created["id"]
    resp = client.delete(f"/settings/data-rooms/{cid}", headers=admin_headers())
    assert resp.status_code == 200
    assert client.get(f"/settings/data-rooms/{cid}", headers=admin_headers()).status_code == 404


def test_cross_org_data_room_forbidden(client: TestClient) -> None:
    created = client.post(
        "/settings/data-rooms",
        json={
            "provider": "datasite",
            "name": "X",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    ).json()
    cid = created["id"]
    other = {
        "X-User-Id": "01HK153X000000000000000010",
        "X-User-Role": "analyst",
        "X-User-Org": "01HK153X000000000000000099",
    }
    assert client.get(f"/settings/data-rooms/{cid}", headers=other).status_code == 403


def test_create_connection_unknown_provider_rejected(client: TestClient) -> None:
    resp = client.post(
        "/settings/data-rooms",
        json={
            "provider": "unknown",
            "name": "X",
            "credentials": {"access_token": "t"},
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 400
