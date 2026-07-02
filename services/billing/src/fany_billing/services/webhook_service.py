"""Stripe webhook handling (AGENTS_16 §2.5 + §2.6).

Dispatches Stripe webhook events to the right service-layer handler:
  - ``invoice.paid``                       → allocate credits + record invoice.
  - ``invoice.payment_failed``             → flag account + notify.
  - ``customer.subscription.updated``      → sync tier + status.
  - ``customer.subscription.deleted``      → cancel/downgrade.
  - ``checkout.session.completed``         → create billing account.

The webhook service is the single dispatch point; the route layer just hands
the verified event + signature over. The route layer verifies the signature
via the Stripe client (the single seam).
"""

from __future__ import annotations

import logging
from typing import Any

from fany_billing.models import SubscriptionStatus, Tier
from fany_billing.services.credit_service import CreditService
from fany_billing.services.invoice_service import InvoiceService
from fany_billing.services.notifications import NotificationSink, emit_notification
from fany_billing.services.subscription_service import SubscriptionService
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.webhook")


class WebhookService:
    """Stripe webhook dispatch (AGENTS_16 §2.5)."""

    def __init__(
        self,
        *,
        store: BillingStore,
        subscriptions: SubscriptionService,
        credits: CreditService,
        invoices: InvoiceService,
        sink: NotificationSink | None = None,
    ) -> None:
        self._store = store
        self._subs = subscriptions
        self._credits = credits
        self._invoices = invoices
        self._sink = sink

    def handle(self, event: dict[str, Any]) -> dict[str, bool]:
        etype = event.get("type")
        data = event.get("data", {}).get("object", {})
        if etype == "invoice.paid":
            self._on_invoice_paid(data)
        elif etype == "invoice.payment_failed":
            self._on_payment_failed(data)
        elif etype == "customer.subscription.updated":
            self._on_subscription_updated(data)
        elif etype == "customer.subscription.deleted":
            self._on_subscription_deleted(data)
        elif etype == "checkout.session.completed":
            self._on_checkout_completed(data)
        else:
            log.debug("unhandled stripe event %r", etype)
        return {"received": True}

    # ------------------------------------------------------------- handlers

    def _org_id(self, obj: dict[str, Any]) -> str | None:
        meta = obj.get("metadata") or {}
        org_id = meta.get("org_id")
        if org_id:
            return str(org_id)
        # Fallback: look the account up by Stripe customer id.
        customer = obj.get("customer")
        if customer:
            account = self._store.get_account_by_customer(str(customer))
            if account is not None:
                return str(account.organization_id)
        return None

    def _on_invoice_paid(self, invoice: dict[str, Any]) -> None:
        org_id = self._org_id(invoice)
        if org_id is None:
            log.warning("invoice.paid without org_id; skipping")
            return
        account = self._store.get_account_by_org(org_id)
        if account is None:
            log.warning("invoice.paid for org %s with no billing account", org_id)
            return
        # P1-3: Stripe delivers `invoice.paid` at-least-once and retries until a
        # 2xx, so the same event can arrive twice. Dedup on the Stripe invoice id
        # *before* allocating credits — otherwise a retry double-allocates the
        # tier's included deals. (The billing_history UNIQUE constraint can't
        # save us: allocation happens before the insert.)
        invoice_id = str(invoice.get("id", ""))
        if invoice_id and any(
            inv.stripe_invoice_id == invoice_id
            for inv in self._invoices.list_invoices(billing_account_id=account.id)
        ):
            log.info("invoice.paid %s already processed for org %s; skipping", invoice_id, org_id)
            return
        # Resolve the tier from the line item's price id (AGENTS_16 §2.6).
        lines = invoice.get("lines", {}).get("data", [])
        price_id = lines[0]["price"]["id"] if lines and lines[0].get("price") else None
        tier_row = None
        if price_id:
            tier_row = self._store.get_tier_by_stripe_price(str(price_id))
        if tier_row is None:
            # Fall back to the account's current tier.
            tier_row = self._store.get_tier(account.tier)
        included = tier_row.included_deals if tier_row else 0

        # Allocate credits (AGENTS_16 §2.6 + §2.10).
        self._credits.allocate(organization_id=org_id, amount=included)

        # Record the invoice (AGENTS_16 §2.5 history).
        self._invoices.record_invoice(
            billing_account_id=account.id,
            stripe_invoice_id=str(invoice.get("id", "")),
            amount_cents=int(invoice.get("amount_paid", invoice.get("total", 0))),
            currency=str(invoice.get("currency", "EUR")).upper(),
            status="paid",
            invoice_pdf_url=invoice.get("invoice_pdf"),
            invoice_date=invoice.get("created", ""),
        )

    def _on_payment_failed(self, invoice: dict[str, Any]) -> None:
        org_id = self._org_id(invoice)
        if org_id is None:
            return
        account = self._store.get_account_by_org(org_id)
        if account is not None:
            self._store.set_account_status(account.id, "past_due")
        if self._sink is not None:
            emit_notification(
                self._sink,
                user_id=org_id,
                type="billing.payment_failed",
                title="Payment Failed",
                body=(
                    "Payment for your subscription failed. " "Please update your payment method."
                ),
            )

    def _on_subscription_updated(self, sub: dict[str, Any]) -> None:
        org_id = self._org_id(sub)
        if org_id is None:
            return
        tier = self._tier_from_subscription(sub)
        status = self._status_from_subscription(sub)
        self._subs.sync_subscription(
            organization_id=org_id,
            stripe_subscription_id=str(sub.get("id", "")),
            tier=tier,
            status=status,
            current_period_start=str(sub.get("current_period_start", "")) or None,
            current_period_end=str(sub.get("current_period_end", "")) or None,
            cancel_at_period_end=bool(sub.get("cancel_at_period_end", False)),
        )

    def _on_subscription_deleted(self, sub: dict[str, Any]) -> None:
        org_id = self._org_id(sub)
        if org_id is None:
            return
        # Downgrade to starter + mark canceled (AGENTS_16 §2.5).
        self._subs.sync_subscription(
            organization_id=org_id,
            stripe_subscription_id=str(sub.get("id", "")),
            tier="starter",
            status="canceled",
        )

    def _on_checkout_completed(self, session: dict[str, Any]) -> None:
        org_id = self._org_id(session)
        if org_id is None:
            return
        self._subs.get_or_create_account(organization_id=org_id)
        tier = (session.get("metadata") or {}).get("tier", "starter")
        if tier in ("starter", "professional", "enterprise"):
            self._subs.sync_subscription(
                organization_id=org_id,
                stripe_subscription_id=str(session.get("subscription", "") or ""),
                tier=tier,
                status="active",
            )

    # ----------------------------------------------------------- helpers

    def _tier_from_subscription(self, sub: dict[str, Any]) -> Tier:
        items = sub.get("items", {}).get("data", [])
        if items:
            price_id = items[0].get("price", {}).get("id")
            if price_id:
                row = self._store.get_tier_by_stripe_price(str(price_id))
                if row is not None:
                    return row.name
        meta = sub.get("metadata") or {}
        tier = str(meta.get("tier", ""))
        if tier == "professional":
            return "professional"
        if tier == "enterprise":
            return "enterprise"
        return "starter"

    def _status_from_subscription(self, sub: dict[str, Any]) -> SubscriptionStatus:
        raw = str(sub.get("status", "active"))
        mapping: dict[str, SubscriptionStatus] = {
            "active": "active",
            "trialing": "trialing",
            "past_due": "past_due",
            "canceled": "canceled",
            "incomplete": "incomplete",
            "incomplete_expired": "incomplete",
            "unpaid": "past_due",
        }
        return mapping.get(raw, "incomplete")


__all__ = ["WebhookService"]
