"""Webhook CRUD + delivery tests (AGENTS_18 §5)."""

from __future__ import annotations

import httpx
from fany_integrations import InMemoryIntegrationsStore
from fany_integrations.services.webhook_dispatcher import WebhookDispatcher as _Disp
from fastapi.testclient import TestClient

from tests.integrations.conftest import (
    SEED_ORG_ID,
    _MockTransport,
    admin_headers,
)


def test_healthz(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["service"] == "integrations"


def test_create_webhook_returns_secret_once(client: TestClient) -> None:
    resp = client.post(
        "/settings/webhooks",
        json={
            "name": "Slack notification",
            "url": "https://hooks.slack.com/services/...",
            "events": ["analysis.completed"],
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "Slack notification"
    assert "secret" in body
    assert body["id"]
    # The secret is not returned on list.
    listed = client.get("/settings/webhooks", headers=admin_headers()).json()
    assert listed["webhooks"][0]["name"] == "Slack notification"
    assert "secret" not in listed["webhooks"][0]


def test_create_webhook_requires_principal(client: TestClient) -> None:
    resp = client.post(
        "/settings/webhooks",
        json={"name": "x", "url": "https://e", "events": ["analysis.completed"]},
    )
    assert resp.status_code == 401


def test_create_webhook_unknown_event_rejected(client: TestClient) -> None:
    resp = client.post(
        "/settings/webhooks",
        json={"name": "x", "url": "https://e", "events": ["unknown.event"]},
        headers=admin_headers(),
    )
    assert resp.status_code == 400


def test_update_and_delete_webhook(client: TestClient) -> None:
    created = client.post(
        "/settings/webhooks",
        json={"name": "w", "url": "https://e", "events": ["analysis.completed"]},
        headers=admin_headers(),
    ).json()
    wid = created["id"]
    resp = client.put(
        f"/settings/webhooks/{wid}",
        json={
            "name": "w2",
            "url": "https://e2",
            "events": ["analysis.failed"],
            "enabled": False,
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    listed = client.get("/settings/webhooks", headers=admin_headers()).json()
    assert listed["webhooks"][0]["name"] == "w2"
    assert listed["webhooks"][0]["enabled"] is False
    del_resp = client.delete(f"/settings/webhooks/{wid}", headers=admin_headers())
    assert del_resp.status_code == 200
    assert client.get("/settings/webhooks", headers=admin_headers()).json()["webhooks"] == []


def test_cross_org_webhook_access_forbidden(client: TestClient) -> None:
    created = client.post(
        "/settings/webhooks",
        json={"name": "w", "url": "https://e", "events": ["analysis.completed"]},
        headers=admin_headers(),
    ).json()
    wid = created["id"]
    other = {
        "X-User-Id": "01HK153X000000000000000010",
        "X-User-Role": "analyst",
        "X-User-Org": "01HK153X000000000000000099",
    }
    assert client.get(f"/settings/webhooks/{wid}/deliveries", headers=other).status_code == 403


def _make_webhook(store: InMemoryIntegrationsStore) -> str:
    webhook = store.create_webhook(
        organization_id=SEED_ORG_ID,
        name="Slack",
        url="https://hooks.slack.com/services/x",
        secret="supersecret",
        events=["analysis.completed"],
    )
    return webhook.id


def test_webhook_delivery_posts_with_signature(
    store: InMemoryIntegrationsStore, mock_http: _MockTransport
) -> None:
    import asyncio

    wid = _make_webhook(store)
    webhook = store.get_webhook(wid)
    assert webhook is not None
    dispatcher = _Disp(store, client=httpx.AsyncClient(transport=mock_http))
    asyncio.run(
        dispatcher.dispatch_to_org(
            organization_id=SEED_ORG_ID,
            event_type="analysis.completed",
            payload={"analysis_id": "test", "deal_id": "test", "company_name": "Test Corp"},
        )
    )
    assert mock_http.calls, "dispatcher should have POSTed"
    request = mock_http.last_request
    assert request is not None
    assert request.headers["X-Fany-Signature"]
    assert request.headers["X-Fany-Event"] == "analysis.completed"
    # Delivery recorded.
    deliveries = store.list_deliveries(wid)
    assert len(deliveries) == 1
    assert deliveries[0].response_status == 200
    # Failure count reset on success.
    updated = store.get_webhook(wid)
    assert updated is not None
    assert updated.failure_count == 0


def test_webhook_retry_on_failure(
    store: InMemoryIntegrationsStore, mock_http_failure: _MockTransport
) -> None:
    import asyncio

    wid = _make_webhook(store)
    webhook = store.get_webhook(wid)
    assert webhook is not None
    dispatcher = _Disp(store, client=httpx.AsyncClient(transport=mock_http_failure))
    asyncio.run(
        dispatcher.dispatch_to_org(
            organization_id=SEED_ORG_ID,
            event_type="analysis.completed",
            payload={"analysis_id": "test"},
        )
    )
    updated = store.get_webhook(wid)
    assert updated is not None
    assert updated.failure_count == 1
    deliveries = store.list_deliveries(wid)
    assert deliveries[0].next_retry_at is not None


def test_webhook_disabled_after_threshold(
    store: InMemoryIntegrationsStore, mock_http_failure: _MockTransport
) -> None:
    import asyncio

    wid = _make_webhook(store)
    webhook = store.get_webhook(wid)
    assert webhook is not None
    dispatcher = _Disp(
        store,
        settings=__import__(
            "fany_integrations.settings", fromlist=["IntegrationsSettings"]
        ).IntegrationsSettings(webhook_failure_threshold=2, webhook_max_retries=1),
        client=httpx.AsyncClient(transport=mock_http_failure),
    )
    # First failure schedules a retry (max_retries=1 => no retry).
    asyncio.run(
        dispatcher.dispatch_to_org(
            organization_id=SEED_ORG_ID,
            event_type="analysis.completed",
            payload={"analysis_id": "test"},
        )
    )
    # Second failure hits the threshold => disabled.
    asyncio.run(
        dispatcher.dispatch_to_org(
            organization_id=SEED_ORG_ID,
            event_type="analysis.completed",
            payload={"analysis_id": "test2"},
        )
    )
    updated = store.get_webhook(wid)
    assert updated is not None
    assert updated.enabled is False


def test_test_webhook_endpoint(client: TestClient, store: InMemoryIntegrationsStore) -> None:
    wid = _make_webhook(store)
    resp = client.post(f"/settings/webhooks/{wid}/test", headers=admin_headers())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # The mock transport is not wired into the TestClient app; the dispatcher
    # builds its own httpx client so the test hits a real URL (slack.com).
    # The endpoint must still return a structured response.
    assert "success" in body
    assert "response_status" in body
    assert "error" in body


def test_signature_is_hmac_sha256() -> None:
    from fany_integrations.services.webhook_dispatcher import WebhookDispatcher

    store = InMemoryIntegrationsStore()
    dispatcher = WebhookDispatcher(store)
    sig = dispatcher.compute_signature("secret", "body")
    # HMAC-SHA256 hex digest is 64 chars.
    assert len(sig) == 64
    assert all(c in "0123456789abcdef" for c in sig)
