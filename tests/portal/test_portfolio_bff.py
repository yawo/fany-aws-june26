"""Portal BFF /bff/portfolio/* routes (AGENTS_27).

The fund_id is the principal's org — the BFF derives it from the bearer token
and forwards it; the browser can never read or write another fund's portfolio.
"""

from __future__ import annotations

from tests.portal.conftest import auth_headers, token_for


def test_portfolio_routes_require_auth(bff) -> None:
    assert bff.get("/bff/portfolio").status_code == 401
    assert bff.get("/bff/portfolio/billing").status_code == 401
    assert bff.post("/bff/portfolio/companies", json={"name": "X"}).status_code == 401


def test_portfolio_grid_scoped_to_principal_org(bff) -> None:
    token = token_for(bff, user_id="analyst-1", client_id="client-7")
    resp = bff.get("/bff/portfolio", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # fund_id echoed by the upstream == the principal's client_id (org-scoped).
    assert body["fund_id"] == "client-7"
    company = body["companies"][0]
    assert company["drift_flags"][0]["materiality"] == "high"
    assert len(company["sparkline"]) == 2


def test_portfolio_billing_returns_monthly_charge(bff) -> None:
    token = token_for(bff)
    resp = bff.get("/bff/portfolio/billing", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_companies"] == 12
    assert body["charge_cents"] == 960000  # 12 × EUR 800


def test_register_company_uses_principal_org_not_browser(bff) -> None:
    token = token_for(bff, client_id="client-7")
    # The browser cannot smuggle a different fund_id — the body has no such field.
    resp = bff.post(
        "/bff/portfolio/companies",
        json={"name": "NewCo", "status": "active"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["fund_id"] == "client-7"
