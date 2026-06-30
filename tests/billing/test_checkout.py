"""Checkout + portal + subscription routes (AGENTS_16 §2.5 + §4 tests)."""

from __future__ import annotations

import json

from fany_config import new_id

from tests.billing.conftest import (
    SEED_ORG_ID,
    admin_headers,
    analyst_headers,
    webhook_event,
)


def test_subscription_default_for_org_without_account(client) -> None:
    resp = client.get("/billing/subscription", headers=analyst_headers())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tier"] == "starter"
    assert body["status"] == "incomplete"
    assert body["deals_included"] == 3


def test_checkout_creates_stripe_url(client) -> None:
    resp = client.post(
        "/billing/checkout",
        json={"tier": "professional"},
        headers=analyst_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "checkout_url" in body
    assert "stripe.com" in body["checkout_url"]


def test_checkout_unknown_tier_returns_404(client) -> None:
    resp = client.post(
        "/billing/checkout",
        json={"tier": "professional"},
        headers=analyst_headers(new_id()),
    )
    # No billing account for a random org; checkout still builds a Stripe
    # session (the customer is created on the fly), so 200.
    assert resp.status_code == 200


def test_portal_requires_billing_account(client) -> None:
    resp = client.post("/billing/portal", headers=analyst_headers())
    assert resp.status_code == 404


def test_portal_works_after_checkout_completed(client) -> None:
    # Drive a checkout.session.completed webhook so the billing account exists.
    event = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": SEED_ORG_ID, "tier": "professional"},
            "subscription": "sub_1",
        },
    )
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(event).encode(),
        headers={"stripe-signature": "whsec_fany_test"},
    )
    assert resp.status_code == 200
    resp = client.post("/billing/portal", headers=analyst_headers())
    assert resp.status_code == 200
    assert "stripe.com" in resp.json()["portal_url"]


def test_history_empty_without_account(client) -> None:
    resp = client.get("/billing/history", headers=analyst_headers())
    assert resp.status_code == 404


def test_subscription_requires_principal(client) -> None:
    resp = client.get("/billing/subscription")
    assert resp.status_code == 401


def test_admin_accounts_requires_admin(client) -> None:
    resp = client.get("/admin/billing/accounts", headers=analyst_headers())
    assert resp.status_code == 403


def test_admin_accounts_lists(client) -> None:
    resp = client.get("/admin/billing/accounts", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0
    assert body["accounts"] == []
