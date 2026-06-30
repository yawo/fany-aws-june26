"""Portfolio monitoring endpoints (FULL_REVIEW_1 A1).

The PRD's year-2 recurring revenue line + Moat 3 (workflow lock-in) depend on
a recurring-snapshot data model that did not exist (only a seeded feature flag).
The schema is scaffolded in ``infra/init/portfolio_schema.sql``; the dashboard
endpoints return 503 (POST) + an empty list (GET) until the snapshot writer
lands, so the portal BFF can wire the surface today.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.dashboard.conftest import CLIENT, PRINCIPAL


def _client(service) -> TestClient:
    from fany_dashboard import create_app

    return TestClient(create_app(service=service))


def test_portfolio_snapshot_returns_503_until_writer_lands(service) -> None:
    client = _client(service)
    resp = client.post(
        "/portfolio/01J0PC000000000000000001/snapshot",
        headers={"X-Principal-Id": PRINCIPAL, "X-Client-Id": CLIENT},
        json={"period": "2026-Q2"},
    )
    assert resp.status_code == 503
    assert "portfolio_schema.sql" in resp.json()["detail"]


def test_list_portfolio_snapshots_returns_empty_until_writer_lands(service) -> None:
    client = _client(service)
    resp = client.get(
        "/portfolio/01J0PC000000000000000001/snapshots",
        headers={"X-Principal-Id": PRINCIPAL, "X-Client-Id": CLIENT},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["company_id"] == "01J0PC000000000000000001"
    assert body["snapshots"] == []
    assert body["status"] == "not_implemented"
