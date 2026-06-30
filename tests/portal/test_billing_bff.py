"""Portal BFF /bff/billing/* routes (AGENTS_16).

Mirrors the AGENTS_13/14 BFF tests: 401 without a token, 200 with, and the
billing service is never called with a browser-supplied role (the BFF derives
``X-User-Role`` from the admin store and stamps it server-side). Also covers
the admin billing surface (accounts) which must 403 for non-admin callers.
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import AdminClient, BillingClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for

USER = "analyst-1"
CLIENT = "client-7"
ADMIN_USER = "01HK153X000000000000000008"


def _billing_handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    user_id = request.headers.get("X-User-Id", "")
    role = request.headers.get("X-User-Role", "")
    assert user_id, "BFF must forward X-User-Id"
    assert role, "BFF must forward X-User-Role"
    if url == "/billing/subscription" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "tier": "professional",
                "status": "active",
                "current_period_start": "2026-01-01T00:00:00Z",
                "current_period_end": "2026-02-01T00:00:00Z",
                "cancel_at_period_end": False,
                "deals_used": 2,
                "deals_included": 10,
            },
        )
    if url == "/billing/checkout" and request.method == "POST":
        return httpx.Response(
            200,
            json={"checkout_url": "https://checkout.stripe.com/c/pay/cs_test_bff"},
        )
    if url == "/billing/portal" and request.method == "POST":
        return httpx.Response(200, json={"portal_url": "https://billing.stripe.com/p/session_bff"})
    if url == "/billing/history" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "invoices": [
                    {
                        "id": "01KW84BFF00000000000000001",
                        "billing_account_id": "01KW84BFF00000000000000002",
                        "stripe_invoice_id": "in_1",
                        "amount_cents": 200000,
                        "currency": "EUR",
                        "status": "paid",
                        "invoice_pdf_url": "https://example.com/in_1.pdf",
                        "invoice_date": "2026-01-01T00:00:00Z",
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            },
        )
    if url == "/admin/billing/accounts" and request.method == "GET":
        if role != "admin":
            return httpx.Response(403, json={"detail": "admin role required"})
        return httpx.Response(
            200,
            json={
                "accounts": [
                    {
                        "id": "01KW84BFF00000000000000003",
                        "organization_id": "01HK153X000000000000000009",
                        "organization_name": "Fany",
                        "stripe_customer_id": "cus_bff",
                        "tier": "professional",
                        "subscription_status": "active",
                        "total_revenue_cents": 200000,
                    }
                ],
                "total": 1,
                "page": 1,
                "limit": 50,
            },
        )
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


def _admin_handler(request: httpx.Request) -> httpx.Response:
    # The BFF resolves the role from the admin store; seed an admin user so
    # the admin billing routes resolve role=admin. Any other user resolves to
    # "analyst" so the admin billing route 403s (server-side enforcement).
    url = request.url.path
    user_id = request.headers.get("X-User-Id", "")
    if url == "/admin/users" and request.method == "GET":
        users = []
        if user_id == ADMIN_USER:
            users = [
                {
                    "id": ADMIN_USER,
                    "email": "admin@fany.example",
                    "name": "Fany Admin",
                    "role": "admin",
                    "status": "active",
                    "organization_id": "01HK153X000000000000000009",
                    "organization_name": "Fany",
                    "auth_provider": "email",
                    "created_at": "2026-01-01T00:00:00Z",
                    "last_login_at": None,
                }
            ]
        return httpx.Response(200, json={"users": users, "total": len(users)})
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


@pytest.fixture
def billing_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_billing_handler)


@pytest.fixture
def billing_client(billing_transport: httpx.MockTransport) -> BillingClient:
    return BillingClient("http://billing", transport=billing_transport)


@pytest.fixture
def admin_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_admin_handler)


@pytest.fixture
def admin_client(admin_transport: httpx.MockTransport) -> AdminClient:
    return AdminClient("http://admin", transport=admin_transport)


@pytest.fixture
def bff(billing_client: BillingClient, admin_client: AdminClient) -> TestClient:
    app = create_app(settings=PortalSettings(), billing_client=billing_client, admin_client=admin_client)
    return TestClient(app)


def test_billing_routes_require_auth(bff: TestClient) -> None:
    for path in (
        "/bff/billing/subscription",
        "/bff/billing/history",
    ):
        resp = bff.get(path)
        assert resp.status_code == 401, f"{path}: {resp.status_code}"
    for path in ("/bff/billing/checkout", "/bff/billing/portal"):
        resp = bff.post(path, json={})
        assert resp.status_code == 401, f"{path}: {resp.status_code}"


def test_get_subscription_returns_principal_from_token(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/billing/subscription", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tier"] == "professional"
    assert body["status"] == "active"
    assert body["deals_included"] == 10


def test_checkout_creates_stripe_url(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.post(
        "/bff/billing/checkout",
        json={"tier": "professional"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert "stripe.com" in resp.json()["checkout_url"]


def test_portal_session_returns_url(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.post("/bff/billing/portal", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert "stripe.com" in resp.json()["portal_url"]


def test_history_returns_invoices(bff: TestClient) -> None:
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/billing/history", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    invoices = resp.json()["invoices"]
    assert len(invoices) == 1
    assert invoices[0]["amount_cents"] == 200000


def test_admin_billing_accounts_forbidden_for_analyst(bff: TestClient) -> None:
    # The analyst principal resolves to role=analyst (admin store does not
    # seed them) -> the billing admin route returns 403.
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    resp = bff.get("/bff/admin/billing/accounts", headers=auth_headers(token))
    assert resp.status_code == 403, resp.text


def test_admin_billing_accounts_allowed_for_admin(bff: TestClient) -> None:
    token = token_for(bff, user_id=ADMIN_USER, client_id=CLIENT)
    resp = bff.get("/bff/admin/billing/accounts", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    assert body["accounts"][0]["tier"] == "professional"


def test_bff_forwards_server_side_role_not_browser_supplied(
    bff: TestClient,
) -> None:
    """The BFF must derive X-User-Role server-side; a browser-supplied role
    is never trusted (AGENTS_16 §5 scoping)."""
    seen: dict[str, str] = {}

    def spy(request: httpx.Request) -> httpx.Response:
        seen["role"] = request.headers.get("X-User-Role", "")
        return _billing_handler(request)

    # Swap in a billing client wired to a capturing transport so we can
    # inspect the forwarded role header.
    bff.app.state.billing_client = BillingClient(
        "http://billing", transport=httpx.MockTransport(spy)
    )
    token = token_for(bff, user_id=USER, client_id=CLIENT)
    # Even if the browser tries to assert admin, the BFF must not forward it.
    resp = bff.get(
        "/bff/billing/subscription",
        headers={**auth_headers(token), "X-User-Role": "admin"},
    )
    assert resp.status_code == 200, resp.text
    # The analyst resolves to role=analyst; the BFF must forward that, not
    # the browser-supplied "admin".
    assert seen["role"] == "analyst"
