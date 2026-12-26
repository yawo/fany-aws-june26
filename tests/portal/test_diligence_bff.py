"""DD Milestone 2: BFF forwards diligence; explicit run context wins."""

from __future__ import annotations

import json

import httpx
from fany_portal import create_app
from fany_portal.clients import AgentsClient, SettingsClient
from fastapi.testclient import TestClient

from tests.portal.conftest import DEAL, auth_headers, token_for


def test_explicit_diligence_not_overwritten_by_settings_defaults() -> None:
    captured: dict[str, object] = {}

    def settings_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "analysis_defaults": {
                    "depth": "deep",
                    "diligence": {"workflow": "full_dd", "context": {"currency": "USD"}},
                }
            },
        )

    def agents_handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode() or "{}")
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
                "diligence": {"workflow": "financial_dd"},
            },
        )

    app = create_app(
        settings_client=SettingsClient(
            "http://settings", transport=httpx.MockTransport(settings_handler)
        ),
        agents=AgentsClient("http://agents", transport=httpx.MockTransport(agents_handler)),
    )
    client = TestClient(app)
    token = token_for(client)
    explicit = {"workflow": "financial_dd", "context": {"currency": "EUR"}}
    resp = client.post(
        f"/bff/agents/run?deal_id={DEAL}",
        json={"diligence": explicit},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["diligence"] == explicit  # snapshot, not settings default
    assert body["depth"] == "deep"  # other defaults still apply
    assert resp.json()["diligence"] == {"workflow": "financial_dd"}
