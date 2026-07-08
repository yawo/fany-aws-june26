"""Portal BFF GET /bff/admin/metrics (AGENTS_24/25 admin dashboard).

The route aggregates the screened→full conversion stat (agents) and the
benchmark corpus-growth stat (rules). Neither upstream enforces roles, so the
BFF gates on the admin role itself; each metric degrades to null on a fan-out
failure so one service's hiccup never blanks the other.
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import AdminClient, AgentsClient, RulesClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

ADMIN_USER = "01HK153X000000000000000008"


def _admin_handler(request: httpx.Request) -> httpx.Response:
    # Role lookup: seeded admin resolves to "admin", everyone else "analyst".
    if request.url.path == "/admin/users":
        return httpx.Response(
            200,
            json={
                "users": [{"id": ADMIN_USER, "role": "admin"}],
                "total": 1,
                "page": 1,
                "limit": 200,
            },
        )
    return httpx.Response(404, json={"error": "unmocked"})


def _agents_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/stats/screening-conversion":
        return httpx.Response(200, json={"screened": 4, "converted": 2, "conversion_rate": 0.5})
    if request.url.path == "/stats/unit-economics":
        return httpx.Response(
            200,
            json={
                "products": {
                    "screening": {
                        "runs": 10, "mean_cost_eur_cents": 4500, "total_cost_eur_cents": 45000,
                        "price_eur_cents": 75000, "gross_margin_pct": 0.94,
                    }
                },
                "cost_by_run_eur_cents": {},
                "spend_by_org_eur_cents": {},
                "reference_full_price_eur_cents": 900000,
            },
        )
    return httpx.Response(404, json={"error": "unmocked"})


def _rules_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/benchmarks/corpus":
        return httpx.Response(
            200,
            json={
                "total_observations": 23,
                "buckets": 3,
                "by_source": {"public": 18, "engagement": 5},
            },
        )
    return httpx.Response(404, json={"error": "unmocked"})


def _down_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, json={"error": "down"})


def _bff(*, rules_down: bool = False) -> TestClient:
    app = create_app(
        settings=PortalSettings(),
        admin_client=AdminClient("http://admin", transport=httpx.MockTransport(_admin_handler)),
        agents=AgentsClient("http://agents", transport=httpx.MockTransport(_agents_handler)),
        rules_client=RulesClient(
            "http://rules",
            transport=httpx.MockTransport(_down_handler if rules_down else _rules_handler),
        ),
    )
    return TestClient(app)


@pytest.fixture
def bff() -> TestClient:
    return _bff()


def test_admin_metrics_requires_token(bff: TestClient) -> None:
    assert bff.get("/bff/admin/metrics").status_code == 401


def test_admin_metrics_rejects_non_admin(bff: TestClient) -> None:
    token = token_for(bff, user_id="analyst-1", client_id="fany")
    resp = bff.get("/bff/admin/metrics", headers=auth_headers(token))
    assert resp.status_code == 403


def test_admin_metrics_returns_both_stats(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/metrics", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["conversion"] == {"screened": 4, "converted": 2, "conversion_rate": 0.5}
    assert data["corpus"]["total_observations"] == 23
    assert data["corpus"]["by_source"] == {"public": 18, "engagement": 5}
    assert data["economics"]["products"]["screening"]["gross_margin_pct"] == 0.94


def test_admin_metrics_degrades_per_metric_on_fanout_failure() -> None:
    bff = _bff(rules_down=True)
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/metrics", headers=auth_headers(token))
    assert resp.status_code == 200
    data = resp.json()
    assert data["conversion"]["screened"] == 4
    assert data["corpus"] is None
