"""DD M6 BFF: readiness proxy + metadata patch with server-injected actor.

The browser never supplies the actor: the BFF scopes via the document's real
deal and forwards ``X-Actor-Id: <principal.user_id>`` to ingestion.
"""

from __future__ import annotations

import json

import httpx
from fany_portal import create_app
from fany_portal.clients import IngestionClient
from fastapi.testclient import TestClient

from tests.portal.conftest import DEAL, DOC_ULID, auth_headers, token_for

OTHER_DEAL = "01J0OTHER00000000000000000"


def _client(captured: list[httpx.Request]) -> TestClient:
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        url = request.url.path
        if url == f"/documents/{DEAL}/readiness" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "deal_id": DEAL,
                    "readiness": "partial",
                    "template": request.url.params.get("template"),
                    "periods": (request.url.params.get("periods") or "").split(","),
                    "open_items": [],
                },
            )
        if url == f"/documents/{DOC_ULID}" and request.method == "GET":
            return httpx.Response(
                200,
                json={"ulid": DOC_ULID, "deal_id": DEAL, "kind": "annual_report"},
            )
        if url == f"/documents/{DOC_ULID}/metadata" and request.method == "PATCH":
            body = json.loads(request.content.decode("utf-8") or "{}")
            return httpx.Response(
                200,
                json={"ulid": DOC_ULID, "deal_id": DEAL, **body},
            )
        return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})

    ingestion = IngestionClient("http://ingestion", transport=httpx.MockTransport(handler))
    return TestClient(create_app(ingestion=ingestion))


def test_readiness_proxy_forwards_template_and_periods() -> None:
    captured: list[httpx.Request] = []
    client = _client(captured)
    token = token_for(client, deal_ids=[DEAL])
    resp = client.get(
        f"/bff/documents/{DEAL}/readiness",
        params={"template": "full_dd", "periods": "FY2023,FY2024"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["readiness"] == "partial"
    assert body["template"] == "full_dd"
    assert body["periods"] == ["FY2023", "FY2024"]
    assert captured[-1].url.path == f"/documents/{DEAL}/readiness"


def test_readiness_requires_auth_and_deal_scope() -> None:
    client = _client([])
    assert client.get(f"/bff/documents/{DEAL}/readiness").status_code == 401
    token = token_for(client, deal_ids=[DEAL])
    resp = client.get(f"/bff/documents/{OTHER_DEAL}/readiness", headers=auth_headers(token))
    assert resp.status_code == 403


def test_metadata_patch_injects_actor_header() -> None:
    captured: list[httpx.Request] = []
    client = _client(captured)
    token = token_for(client, user_id="analyst-9", deal_ids=[DEAL])
    resp = client.patch(
        f"/bff/documents/{DOC_ULID}/metadata",
        json={"reporting_period": "FY2023", "corrected_kind": "interim"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    patch = next(r for r in captured if r.method == "PATCH")
    assert patch.headers["X-Actor-Id"] == "analyst-9"
    forwarded = json.loads(patch.content.decode("utf-8"))
    assert forwarded == {"reporting_period": "FY2023", "corrected_kind": "interim"}


def test_metadata_patch_rejects_browser_actor_and_unknown_fields() -> None:
    client = _client([])
    token = token_for(client, deal_ids=[DEAL])
    for payload in ({"actor": "someone-else"}, {"kind": "interim"}, {"bogus": 1}):
        resp = client.patch(
            f"/bff/documents/{DOC_ULID}/metadata",
            json=payload,
            headers=auth_headers(token),
        )
        assert resp.status_code == 422, payload


def test_metadata_patch_requires_auth_and_deal_scope() -> None:
    client = _client([])
    assert (
        client.patch(f"/bff/documents/{DOC_ULID}/metadata", json={"currency": "EUR"}).status_code
        == 401
    )
    # Principal scoped to another deal: document belongs to DEAL -> 403, and
    # the PATCH never reaches ingestion.
    captured: list[httpx.Request] = []
    client = _client(captured)
    token = token_for(client, deal_ids=[OTHER_DEAL])
    resp = client.patch(
        f"/bff/documents/{DOC_ULID}/metadata",
        json={"currency": "EUR"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403
    assert not any(r.method == "PATCH" for r in captured)
