"""Portal BFF /bff/settings/* routes (AGENTS_13).

Mirrors the AGENTS_12 dashboard BFF tests: 401 without a token, 200 with, and
the settings service is never called with a browser-supplied user id (the BFF
derives it from the bearer token). Also covers the AGENTS_13 §3.1 seam: a new
``POST /bff/agents/run`` applies the user's analysis_defaults.
"""

from __future__ import annotations

import json

import httpx
import pytest
from fany_portal import create_app
from fany_portal.clients import SettingsClient
from fastapi.testclient import TestClient

from tests.portal.conftest import DEAL, auth_headers, token_for

USER = "analyst-1"
CLIENT = "client-7"


def _settings_handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    user = request.headers.get("X-User-Id", "")
    prefs = {
        "notifications": {
            "email_on_complete": True,
            "email_on_flag": False,
            "flag_threshold": "high",
            "weekly_digest": False,
            "deal_status_change": True,
        },
        "analysis_defaults": {
            "depth": "deep",
            "currency": "USD",
            "confidence_threshold": "high",
            "auto_excel": False,
            "include_management_agent": True,
            "sector": "software",
            "size_band": "50-250m",
        },
        "export_formats": {
            "pdf_layout": "compact",
            "excel_template": "custom",
            "include_audit_json": True,
        },
        "appearance": {
            "theme": "dark",
            "date_format": "MM/DD/YYYY",
            "number_format": "us",
        },
    }
    if url == "/settings" and request.method == "GET":
        assert user, "BFF must forward X-User-Id"
        return httpx.Response(200, json=prefs)
    if url.startswith("/settings/") and request.method == "PUT":
        # Echo back success so the BFF returns {success: True}.
        assert user
        return httpx.Response(200, json={"success": True})
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


@pytest.fixture
def settings_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_settings_handler)


@pytest.fixture
def settings_client(settings_transport: httpx.MockTransport) -> SettingsClient:
    return SettingsClient("http://settings", transport=settings_transport)


@pytest.fixture
def bff(settings_client: SettingsClient) -> TestClient:
    # Reuse the portal conftest's mock transport for the other upstreams by
    # building the app with only the settings client injected; the other
    # clients are built lazily from settings (base URLs default to the docker
    # names) — but the /bff/settings routes only touch the settings client, so
    # the other upstreams are never called here.
    app = create_app(settings_client=settings_client)
    return TestClient(app)


def test_settings_routes_require_auth(bff: TestClient) -> None:
    for path in (
        "/bff/settings",
        "/bff/settings/notifications",
        "/bff/settings/analysis",
        "/bff/settings/exports",
        "/bff/settings/appearance",
    ):
        method = "GET" if path == "/bff/settings" else "PUT"
        resp = bff.request(method, path, json={})
        assert resp.status_code == 401, f"{path}: {resp.status_code}"


def test_get_settings_returns_principal_from_token(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/settings", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["appearance"]["theme"] == "dark"
    assert body["analysis_defaults"]["currency"] == "USD"


def test_put_appearance_persists(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.put(
        "/bff/settings/appearance",
        json={"theme": "light", "date_format": "DD/MM/YYYY", "number_format": "european"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"success": True}


def test_invalid_enum_rejected_with_422(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.put(
        "/bff/settings/appearance",
        json={"theme": "neon", "date_format": "DD/MM/YYYY", "number_format": "european"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422


def test_agents_run_applies_analysis_defaults(
    bff: TestClient,
    settings_transport: httpx.MockTransport,
) -> None:
    """AGENTS_13 §3.1: a new analysis merges the user's analysis_defaults.

    The settings client returns depth=deep + currency=USD; the agents harness
    mock captures the request body and we assert the defaults flowed through.
    """
    captured: dict[str, object] = {}

    def agents_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/agents/run" and request.method == "POST":
            captured["body"] = json.loads(request.content.decode("utf-8") or "{}")
            return httpx.Response(
                201,
                json={
                    "run_id": "01J0RUN0000000000000000009",
                    "deal_id": DEAL,
                    "status": "completed",
                    "confidence": 0.8,
                    "adjusted_financials": {},
                    "started_at": "2026-01-01T00:00:00Z",
                    "finished_at": "2026-01-01T00:01:00Z",
                },
            )
        return httpx.Response(404, json={"error": "unmocked"})

    # Build a BFF where the agents client talks to a capturing transport and
    # the settings client returns depth=deep (from _settings_handler above).
    shared_agents_transport = httpx.MockTransport(agents_handler)
    from fany_portal.clients import AgentsClient

    app = create_app(
        settings_client=SettingsClient("http://settings", transport=settings_transport),
        agents=AgentsClient("http://agents", transport=shared_agents_transport),
    )
    client = TestClient(app)
    token = token_for(client, user_id=USER, client_id=CLIENT)
    resp = client.post(
        f"/bff/agents/run?deal_id={DEAL}",
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    body = captured.get("body", {})
    assert body.get("depth") == "deep"
    assert body.get("currency") == "USD"


def test_build_pack_forwards_deal_benchmark_dims(
    settings_transport: httpx.MockTransport,
) -> None:
    """AGENTS_25: the pack build forwards THIS deal's sector/size_band (from
    analysis defaults) to the output service, so the benchmark chip reflects the
    deal's sector rather than the output service's env-var fallback."""
    captured: dict[str, object] = {}

    def output_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/output/pack" and request.method == "POST":
            captured["params"] = dict(request.url.params)
            return httpx.Response(
                201,
                json={
                    "deal_id": DEAL,
                    "one_page_pdf_url": f"/output/{DEAL}/one_page.pdf",
                    "analysis_pack_pdf_url": f"/output/{DEAL}/analysis_pack.pdf",
                    "audit_json_url": f"/output/{DEAL}/audit.json",
                    "excel_url": None,
                    "generated_at": "2026-01-01T00:00:00Z",
                    "template_version": "1.0.0",
                },
            )
        return httpx.Response(404, json={"error": "unmocked"})

    from fany_portal.clients import OutputClient

    app = create_app(
        settings_client=SettingsClient("http://settings", transport=settings_transport),
        output=OutputClient("http://output", transport=httpx.MockTransport(output_handler)),
    )
    client = TestClient(app)
    token = token_for(client, user_id=USER, client_id=CLIENT, deal_ids=[DEAL])
    resp = client.post(f"/bff/output/pack?deal_id={DEAL}", headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    params = captured.get("params", {})
    assert params.get("sector") == "software"
    assert params.get("size_band") == "50-250m"


def test_agents_run_lets_per_analysis_body_override_defaults(
    bff: TestClient,
    settings_transport: httpx.MockTransport,
) -> None:
    captured: dict[str, object] = {}

    def agents_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/agents/run" and request.method == "POST":
            captured["body"] = json.loads(request.content.decode("utf-8") or "{}")
            return httpx.Response(
                201,
                json={
                    "run_id": "01J0RUN0000000000000000010",
                    "deal_id": DEAL,
                    "status": "completed",
                    "confidence": 0.8,
                    "adjusted_financials": {},
                    "started_at": "2026-01-01T00:00:00Z",
                    "finished_at": "2026-01-01T00:01:00Z",
                },
            )
        return httpx.Response(404, json={"error": "unmocked"})

    from fany_portal.clients import AgentsClient

    app = create_app(
        settings_client=SettingsClient("http://settings", transport=settings_transport),
        agents=AgentsClient("http://agents", transport=httpx.MockTransport(agents_handler)),
    )
    client = TestClient(app)
    token = token_for(client, user_id=USER, client_id=CLIENT)
    resp = client.post(
        f"/bff/agents/run?deal_id={DEAL}",
        json={"depth": "standard", "currency": "EUR"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    body = captured.get("body", {})
    assert body["depth"] == "standard"
    assert body["currency"] == "EUR"
    # Untouched default still flows through.
    assert body["auto_excel"] is False
