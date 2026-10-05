"""Stripe webhook handlers (AGENTS_16 §2.5 + §2.6 + §4 tests)."""

from __future__ import annotations

import json

from fany_config import new_id

from tests.billing.conftest import (
    SEED_ORG_ID,
    WEBHOOK_SECRET,
    analyst_headers,
    webhook_event,
)


def test_invoice_paid_allocates_credits(client) -> None:
    # First create the billing account via a checkout.session.completed event.
    completed = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": SEED_ORG_ID, "tier": "professional"},
            "subscription": "sub_1",
        },
    )
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(completed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    assert resp.status_code == 200

    paid = webhook_event(
        "invoice.paid",
        {
            "id": "in_1",
            "metadata": {"org_id": SEED_ORG_ID},
            "lines": {"data": [{"price": {"id": "price_professional"}}]},
            "amount_paid": 200000,
            "currency": "eur",
            "invoice_pdf": "https://example.com/in_1.pdf",
            "created": "2026-01-01T00:00:00Z",
        },
    )
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(paid).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    assert resp.status_code == 200

    # Verify credits allocated (professional tier = 10 included deals).
    sub = client.get("/billing/subscription", headers=analyst_headers()).json()
    assert sub["tier"] == "professional"
    assert sub["status"] == "active"
    assert sub["deals_included"] == 10

    # Verify the invoice landed in history.
    history = client.get("/billing/history", headers=analyst_headers()).json()
    assert len(history["invoices"]) == 1
    inv = history["invoices"][0]
    assert inv["amount_cents"] == 200000
    assert inv["status"] == "paid"
    assert inv["invoice_pdf_url"] == "https://example.com/in_1.pdf"


def test_invoice_paid_is_idempotent_on_retry(client, store) -> None:
    # P1-3: Stripe delivers `invoice.paid` at-least-once. The same event
    # delivered twice must allocate credits + record the invoice exactly once.
    completed = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": SEED_ORG_ID, "tier": "professional"},
            "subscription": "sub_1",
        },
    )
    client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(completed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )

    paid = webhook_event(
        "invoice.paid",
        {
            "id": "in_dup",
            "metadata": {"org_id": SEED_ORG_ID},
            "lines": {"data": [{"price": {"id": "price_professional"}}]},
            "amount_paid": 200000,
            "currency": "eur",
            "created": "2026-01-01T00:00:00Z",
        },
    )

    def deliver() -> None:
        resp = client.post(
            "/billing/webhooks/stripe",
            content=json.dumps(paid).encode(),
            headers={"stripe-signature": WEBHOOK_SECRET},
        )
        assert resp.status_code == 200

    deliver()
    _, included_after_first = store.get_credits(SEED_ORG_ID)
    deliver()  # retry with the identical payload
    _, included_after_retry = store.get_credits(SEED_ORG_ID)

    # Credits allocated exactly once (the retry is a no-op).
    assert included_after_retry == included_after_first
    # And the invoice is recorded exactly once.
    history = client.get("/billing/history", headers=analyst_headers()).json()
    assert len([i for i in history["invoices"] if i["stripe_invoice_id"] == "in_dup"]) == 1


def test_payment_failed_flags_past_due(client) -> None:
    completed = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": SEED_ORG_ID, "tier": "starter"},
            "subscription": "sub_1",
        },
    )
    client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(completed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )

    failed = webhook_event(
        "invoice.payment_failed",
        {"id": "in_2", "metadata": {"org_id": SEED_ORG_ID}},
    )
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(failed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    assert resp.status_code == 200
    sub = client.get("/billing/subscription", headers=analyst_headers()).json()
    assert sub["status"] == "past_due"


def test_subscription_deleted_downgrades_to_starter(client) -> None:
    completed = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": SEED_ORG_ID, "tier": "enterprise"},
            "subscription": "sub_1",
        },
    )
    client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(completed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )

    deleted = webhook_event(
        "customer.subscription.deleted",
        {"id": "sub_1", "metadata": {"org_id": SEED_ORG_ID}},
    )
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(deleted).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    assert resp.status_code == 200
    sub = client.get("/billing/subscription", headers=analyst_headers()).json()
    assert sub["tier"] == "starter"
    assert sub["status"] == "canceled"


def test_bad_signature_rejected(client) -> None:
    event = webhook_event("invoice.paid", {"id": "x", "metadata": {"org_id": SEED_ORG_ID}})
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(event).encode(),
        headers={"stripe-signature": "bad-sig"},
    )
    assert resp.status_code == 400


def test_unhandled_event_is_received(client) -> None:
    event = webhook_event("customer.updated", {"id": "cu_1"})
    resp = client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(event).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    assert resp.status_code == 200
    assert resp.json() == {"received": True}


def test_refund_flow(client) -> None:
    # Set up: checkout + invoice.paid so an invoice exists.
    org = new_id()
    headers = {
        "X-User-Id": "01HK153X000000000000000010",
        "X-User-Role": "analyst",
        "X-User-Org": org,
    }
    completed = webhook_event(
        "checkout.session.completed",
        {
            "id": "cs_1",
            "metadata": {"org_id": org, "tier": "professional"},
            "subscription": "sub_1",
        },
    )
    client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(completed).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )
    paid = webhook_event(
        "invoice.paid",
        {
            "id": "in_1",
            "metadata": {"org_id": org},
            "lines": {"data": [{"price": {"id": "price_professional"}}]},
            "amount_paid": 200000,
            "currency": "eur",
            "invoice_pdf": None,
            "created": "2026-01-01T00:00:00Z",
        },
    )
    client.post(
        "/billing/webhooks/stripe",
        content=json.dumps(paid).encode(),
        headers={"stripe-signature": WEBHOOK_SECRET},
    )

    history = client.get("/billing/history", headers=headers).json()
    invoice = history["invoices"][0]
    billing_account_id = invoice["billing_account_id"]

    admin_headers = {
        "X-User-Id": "01HK153X000000000000000008",
        "X-User-Role": "admin",
    }
    resp = client.post(
        "/admin/billing/refund",
        json={
            "billing_account_id": billing_account_id,
            "invoice_id": invoice["id"],
            "amount_cents": 5000,
            "reason": "duplicate",
        },
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "succeeded"
    assert body["refund_id"]


def test_admin_update_tier(client) -> None:
    admin_headers = {
        "X-User-Id": "01HK153X000000000000000008",
        "X-User-Role": "admin",
    }
    resp = client.put(
        "/admin/billing/tiers/starter",
        json={
            "monthly_price_cents": 60000,
            "included_deals": 4,
            "overage_price_cents": 18000,
            "features": {
                "portfolio_monitoring": False,
                "dcf_model": True,
                "lbo_model": False,
                "sso": False,
                "max_users": 1,
            },
        },
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    # The default subscription for a no-account org should reflect the new
    # included_deals (4).
    sub = client.get(
        "/billing/subscription",
        headers={
            "X-User-Id": "01HK153X000000000000000010",
            "X-User-Role": "analyst",
            "X-User-Org": SEED_ORG_ID,
        },
    ).json()
    assert sub["deals_included"] == 4
