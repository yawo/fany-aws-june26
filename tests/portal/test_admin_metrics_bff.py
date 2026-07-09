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
from fany_portal.clients import AdminClient, AgentsClient, IngestionClient, RulesClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

ADMIN_USER = "01HK153X000000000000000008"


def _ingestion_handler(request: httpx.Request) -> httpx.Response:
    # The org's document index: the BFF derives the deal scope for principals
    # whose (empty) allow-list means "all the org's deals".
    if request.url.path == "/documents":
        return httpx.Response(
            200,
            json={
                "documents": [
                    {"ulid": "doc-1", "deal_id": "deal-x"},
                    {"ulid": "doc-2", "deal_id": "deal-y"},
                    {"ulid": "doc-3", "deal_id": "deal-x"},
                ]
            },
        )
    return httpx.Response(404, json={"error": "unmocked"})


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
    if request.url.path == "/stats/usage-rollup":
        # Echo the forwarded scope so the test can assert the BFF passed the
        # principal's deals.
        return httpx.Response(
            200,
            json={
                "deals": 3, "runs": 7, "screening_runs": 4, "full_runs": 3,
                "runs_this_quarter": 5, "runs_prev_quarter": 2, "qoq_delta": 3,
                "echo_deal_ids": request.url.params.get("deal_ids", ""),
            },
        )
    if request.url.path == "/stats/quote":
        p = request.url.params
        return httpx.Response(
            200,
            json={
                "revenue_band": p.get("revenue_band"),
                "doc_count": int(p.get("doc_count", "0")),
                "depth": p.get("depth"),
                "quote_cents": 1_140_000,
            },
        )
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
                "cost_by_run_eur_cents": {"run-own": 4500, "run-other": 9000},
                "spend_by_org_eur_cents": {"fany": 45000, "other-org": 99000},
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
        ingestion=IngestionClient(
            "http://ingestion", transport=httpx.MockTransport(_ingestion_handler)
        ),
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
    # Tenant boundary: other orgs' spend and per-run costs never leave the BFF.
    assert data["economics"]["spend_by_org_eur_cents"] == {"fany": 45000}
    assert data["economics"]["cost_by_run_eur_cents"] == {}
    # AGENTS_29.1: the usage rollup rides the same fan-out.
    assert data["usage"]["runs"] == 7
    assert data["usage"]["qoq_delta"] == 3
    # An empty allow-list means ALL the org's deals — resolved via ingestion's
    # document index, never forwarded verbatim (which would read as zero usage).
    assert data["usage"]["echo_deal_ids"] == "deal-x,deal-y"


def test_admin_metrics_usage_scoped_to_principal_deals(bff: TestClient) -> None:
    """The BFF forwards the principal's deal ids — the agents service owns no
    deal→org map, so the BFF is the scoping boundary."""
    token = token_for(
        bff, user_id=ADMIN_USER, client_id="fany", deal_ids=["deal-b", "deal-a"]
    )
    resp = bff.get("/bff/admin/metrics", headers=auth_headers(token))
    assert resp.json()["usage"]["echo_deal_ids"] == "deal-a,deal-b"


def test_admin_metrics_degrades_per_metric_on_fanout_failure() -> None:
    bff = _bff(rules_down=True)
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get("/bff/admin/metrics", headers=auth_headers(token))
    assert resp.status_code == 200
    data = resp.json()
    assert data["conversion"]["screened"] == 4
    assert data["corpus"] is None


def test_admin_quote_requires_admin(bff: TestClient) -> None:
    token = token_for(bff, user_id="analyst-1", client_id="fany")
    resp = bff.get(
        "/bff/admin/quote",
        params={"revenue_band": "10-50m"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_admin_quote_computes_scope_price(bff: TestClient) -> None:
    """AGENTS_28.4: the sales tool computes band × docs × depth directly from
    fany_config (no HTTP hop — quote_cents is a pure function)."""
    token = token_for(bff, user_id=ADMIN_USER, client_id="fany")
    resp = bff.get(
        "/bff/admin/quote",
        params={"revenue_band": "10-50m", "doc_count": 12, "depth": "deep"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["revenue_band"] == "10-50m"
    assert data["doc_count"] == 12
    assert data["depth"] == "deep"
    assert data["quote_cents"] == round((900_000 + 12 * 20_000) * 1.6)  # deep multiplier applies
    # An unknown band is a 422, not a crash.
    bad = bff.get(
        "/bff/admin/quote", params={"revenue_band": "1b+"}, headers=auth_headers(token)
    )
    assert bad.status_code == 422
