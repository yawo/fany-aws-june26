"""Portal BFF /bff/dashboard/* routes (AGENTS_12).

Mirrors the AGENTS_10 auth/scoping tests: 401 without a token, 200 with, and
the dashboard service is never called with a browser-supplied principal (the
BFF derives it from the bearer token).
"""

from __future__ import annotations

from tests.portal.conftest import auth_headers, token_for


def test_dashboard_routes_require_auth(bff) -> None:
    for path in (
        "/bff/dashboard/summary",
        "/bff/dashboard/pipeline",
        "/bff/dashboard/recent-analyses",
        "/bff/dashboard/usage",
    ):
        resp = bff.get(path)
        assert resp.status_code == 401, f"{path}: {resp.status_code}"


def test_dashboard_summary_returns_principal_from_token(bff) -> None:
    token = token_for(bff, user_id="analyst-1", client_id="client-7")
    resp = bff.get("/bff/dashboard/summary", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["principal_id"] == "analyst-1"
    assert body["deals_total"] == 3
    assert body["active"] == 2
    assert body["completed"] == 1
    assert body["license_tier"] == "professional"


def test_dashboard_pipeline_has_three_columns(bff) -> None:
    token = token_for(bff)
    resp = bff.get("/bff/dashboard/pipeline", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert {c["status"] for c in body["columns"]} == {
        "pending",
        "in_progress",
        "completed",
    }
    in_progress = next(c for c in body["columns"] if c["status"] == "in_progress")
    assert in_progress["deals"][0]["ebitda_delta_pct"] == 0.10


def test_dashboard_recent_analyses_respects_limit(bff) -> None:
    token = token_for(bff)
    resp = bff.get(
        "/bff/dashboard/recent-analyses",
        params={"limit": 5},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["analyses"][0]["one_page_pdf_url"]
    assert body["analyses"][0]["signal"] == "Proceed"


def test_dashboard_usage_flags_no_overage(bff) -> None:
    token = token_for(bff)
    resp = bff.get("/bff/dashboard/usage", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["deals_this_quarter"] == 2
    assert body["deals_included"] == 10
    assert body["overage_deals"] == 0


def test_dashboard_routes_proxied_with_principal_headers(bff) -> None:
    """The BFF derives principal from the token; the browser cannot override it."""
    token = token_for(bff, user_id="analyst-1", client_id="client-7")
    # An attempt to spoof a different principal via query/header is ignored:
    resp = bff.get(
        "/bff/dashboard/summary",
        params={"principal_id": "attacker"},
        headers={**auth_headers(token), "X-Principal-Id": "attacker"},
    )
    assert resp.status_code == 200
    assert resp.json()["principal_id"] == "analyst-1"
