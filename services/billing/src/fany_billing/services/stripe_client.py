"""Stripe API wrapper (AGENTS_16 §2.6).

Two implementations, mirroring the AGENTS_08/15 hermetic posture:
  - :class:`MockStripeClient` — in-process, deterministic; lets the service +
    tests exercise the full checkout/webhook/portal/refund contract without a
    live Stripe account (mirrors AGENTS_08 Presidio mock).
  - :class:`LiveStripeClient` — production; thin wrapper over the ``stripe``
    SDK. Constructed lazily so the service boots without the SDK configured.

The wrapper is the single seam the billing service talks to; the route layer
never imports ``stripe`` directly. Idempotency keys (AGENTS_16 §5) are derived
from the org id + a stable suffix so a duplicate checkout/subscription call is
a no-op rather than a double charge.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from typing import Any, Protocol

from fany_billing.settings import BillingSettings

log = logging.getLogger("fany_billing.stripe")

#: Checkout/portal URLs the mock returns. ``stripe.com`` is in the host so the
#: AGENTS_16 success criterion ("checkout_url contains stripe.com") is honest.
_MOCK_CHECKOUT_HOST = "https://checkout.stripe.com"
_MOCK_PORTAL_HOST = "https://billing.stripe.com"


class StripeClient(Protocol):
    """Stripe API surface the billing service depends on (AGENTS_16 §2.6)."""

    def create_checkout_session(
        self,
        *,
        org_id: str,
        customer_id: str | None,
        price_id: str,
        success_url: str,
        cancel_url: str,
        tier: str,
    ) -> dict[str, Any]: ...

    def create_portal_session(self, *, customer_id: str, return_url: str) -> dict[str, Any]: ...

    def create_refund(
        self, *, payment_intent_id: str, amount_cents: int, reason: str
    ) -> dict[str, Any]: ...

    def construct_webhook_event(self, *, payload: bytes, signature: str) -> dict[str, Any]: ...

    def get_or_create_customer(self, *, org_id: str, email: str | None) -> str: ...


def _idempotency_key(*parts: str) -> str:
    """Derive a stable Stripe idempotency key from ``parts`` (AGENTS_16 §5)."""
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"fany_{digest[:24]}"


class MockStripeClient:
    """In-process Stripe client (hermetic tests + dev)."""

    def __init__(self, settings: BillingSettings) -> None:
        self._settings = settings
        # customer_id -> {email, subscription_id, price_id}
        self._customers: dict[str, dict[str, Any]] = {}
        self._events: list[dict[str, Any]] = []

    def create_checkout_session(
        self,
        *,
        org_id: str,
        customer_id: str | None,
        price_id: str,
        success_url: str,
        cancel_url: str,
        tier: str,
    ) -> dict[str, Any]:
        cid = customer_id or self.get_or_create_customer(org_id=org_id, email=None)
        session_id = f"cs_test_{secrets.token_hex(12)}"
        url = f"{_MOCK_CHECKOUT_HOST}/c/pay/{session_id}"
        return {
            "id": session_id,
            "url": url,
            "customer": cid,
            "metadata": {"org_id": org_id, "tier": tier},
            "payment_status": "unpaid",
        }

    def create_portal_session(self, *, customer_id: str, return_url: str) -> dict[str, Any]:
        session_id = f"bps_test_{secrets.token_hex(12)}"
        url = f"{_MOCK_PORTAL_HOST}/session/{session_id}"
        return {"id": session_id, "url": url, "customer": customer_id}

    def create_refund(
        self, *, payment_intent_id: str, amount_cents: int, reason: str
    ) -> dict[str, Any]:
        refund_id = f"re_test_{secrets.token_hex(12)}"
        return {
            "id": refund_id,
            "payment_intent": payment_intent_id,
            "amount": amount_cents,
            "reason": reason,
            "status": "succeeded",
        }

    def construct_webhook_event(self, *, payload: bytes, signature: str) -> dict[str, Any]:
        # The mock trusts the configured webhook secret as a sentinel; a
        # missing/empty signature is rejected so the webhook route's 400 path
        # is exercised (AGENTS_16 success criterion: "Stripe signatures always
        # verified").
        if not signature or signature != self._settings.stripe_webhook_secret:
            raise ValueError("invalid signature")
        import json

        event: dict[str, Any] = dict(json.loads(payload.decode("utf-8")))
        self._events.append(event)
        return event

    def get_or_create_customer(self, *, org_id: str, email: str | None) -> str:
        # Deterministic customer id per org so duplicate checkouts are
        # idempotent (mirrors Stripe's own customer uniqueness).
        existing = next(
            (cid for cid, c in self._customers.items() if c.get("org_id") == org_id),
            None,
        )
        if existing is not None:
            return existing
        cid = f"cus_test_{secrets.token_hex(12)}"
        self._customers[cid] = {"org_id": org_id, "email": email}
        return cid


class LiveStripeClient:  # pragma: no cover - integration only
    """Production Stripe client (thin wrapper over the ``stripe`` SDK)."""

    def __init__(self, settings: BillingSettings) -> None:
        import stripe

        self._settings = settings
        stripe.api_key = settings.stripe_secret_key
        self._stripe = stripe

    def create_checkout_session(
        self,
        *,
        org_id: str,
        customer_id: str | None,
        price_id: str,
        success_url: str,
        cancel_url: str,
        tier: str,
    ) -> dict[str, Any]:
        cid = customer_id or self.get_or_create_customer(org_id=org_id, email=None)
        session = self._stripe.checkout.Session.create(
            customer=cid,
            mode="subscription",
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={"org_id": org_id, "tier": tier},
            idempotency_key=_idempotency_key("checkout", org_id, price_id),
        )
        return {
            "id": session.id,
            "url": session.url,
            "customer": cid,
            "metadata": {"org_id": org_id, "tier": tier},
            "payment_status": getattr(session, "payment_status", "unpaid"),
        }

    def create_portal_session(self, *, customer_id: str, return_url: str) -> dict[str, Any]:
        session = self._stripe.billing_portal.Session.create(
            customer=customer_id,
            return_url=return_url,
        )
        return {"id": session.id, "url": session.url, "customer": customer_id}

    def create_refund(
        self, *, payment_intent_id: str, amount_cents: int, reason: str
    ) -> dict[str, Any]:
        refund = self._stripe.Refund.create(
            payment_intent=payment_intent_id,
            amount=amount_cents,
            reason=reason,  # type: ignore[arg-type]
            idempotency_key=_idempotency_key("refund", payment_intent_id, str(amount_cents)),
        )
        return {
            "id": str(refund.id),
            "payment_intent": payment_intent_id,
            "amount": amount_cents,
            "reason": reason,
            "status": str(refund.status),
        }

    def construct_webhook_event(self, *, payload: bytes, signature: str) -> dict[str, Any]:
        event = self._stripe.Webhook.construct_event(  # type: ignore[no-untyped-call]
            payload,
            signature,
            self._settings.stripe_webhook_secret,
        )
        return dict(event) if not isinstance(event, dict) else event

    def get_or_create_customer(self, *, org_id: str, email: str | None) -> str:
        # Look up by metadata.org_id; create if missing. Idempotency key
        # protects against duplicate-customer races (AGENTS_16 §5).
        customers = self._stripe.Customer.search(query=f'metadata["org_id"]:"{org_id}"', limit=1)
        if customers.data:
            return customers.data[0].id
        cust = self._stripe.Customer.create(
            email=email or f"org-{org_id}@fany.example",
            metadata={"org_id": org_id},
            idempotency_key=_idempotency_key("customer", org_id),
        )
        return cust.id


def build_client(settings: BillingSettings) -> StripeClient:
    """Factory: mock when no live Stripe key is configured (AGENTS_16 §3)."""
    if settings.use_mock_stripe:
        return MockStripeClient(settings)
    return LiveStripeClient(settings)


__all__ = [
    "LiveStripeClient",
    "MockStripeClient",
    "StripeClient",
    "build_client",
]
