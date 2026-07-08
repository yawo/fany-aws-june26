"""FastAPI application for the billing service (AGENTS_16 §2.1).

Exposes the AGENTS_16 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /billing/subscription          The org's tier + status + credit use.
    POST /billing/checkout              Create a Stripe checkout session.
    POST /billing/portal                Create a Stripe customer-portal session.
    GET  /billing/history               Invoice history.
    POST /billing/webhooks/stripe       Stripe webhook dispatch.
    GET  /admin/billing/accounts        Admin: paginated billing accounts.
    PUT  /admin/billing/tiers/{name}    Admin: update a tier config.
    POST /admin/billing/refund          Admin: issue a Stripe refund.

Hermetic by default: in-memory billing store + mock Stripe client when no
live postgres / Stripe key is configured (mirrors AGENTS_08/13/14/15). The
service is the single source of truth for subscription state + invoice
history; credit allocation fans out to the admin service in production.
"""

from __future__ import annotations

import os
from typing import Any, cast

from fastapi import FastAPI

from fany_billing.routes import register_routes
from fany_billing.services import (
    CreditService,
    HttpNotificationSink,
    InvoiceService,
    NullNotificationSink,
    SubscriptionService,
    WebhookService,
    build_client,
)
from fany_billing.services.notifications import NotificationSink
from fany_billing.services.stripe_client import StripeClient
from fany_billing.settings import BillingSettings
from fany_billing.storage import BillingStore, build_store


def _build_store() -> BillingStore:
    dsn = os.environ.get("BILLING_DATABASE_URL", "")
    return build_store(dsn=dsn)


def _build_stripe(settings: BillingSettings) -> StripeClient:
    return build_client(settings)


def _build_sink(settings: BillingSettings) -> NotificationSink:
    # v1: when a notifications base URL is configured, fan billing
    # notifications into the standalone notifications service
    # (PLAN_ADDITION_1 §15 ``POST /notifications/emit``). Otherwise the Null
    # sink logs + drops so the billing service stays hermetic in dev/tests
    # (mirrors the ``NullAuditEventSink`` posture used across fany).
    if settings.notifications_base_url:
        return HttpNotificationSink(settings.notifications_base_url)
    return NullNotificationSink()


def create_app(
    *,
    settings: BillingSettings | None = None,
    store: BillingStore | None = None,
    stripe: StripeClient | None = None,
    sink: NotificationSink | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("billing", ready_fn=lambda: True)
    app = base
    s = settings or BillingSettings()
    app.state.billing_settings = s
    app.state.store = store
    app.state.stripe = stripe
    app.state.sink = sink

    def _store() -> BillingStore:
        if app.state.store is not None:
            return cast(BillingStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    def _stripe() -> StripeClient:
        if app.state.stripe is not None:
            return cast(StripeClient, app.state.stripe)
        sc = _build_stripe(s)
        app.state.stripe = sc
        return sc

    def _sink() -> NotificationSink:
        if app.state.sink is not None:
            return cast(NotificationSink, app.state.sink)
        sk = _build_sink(s)
        app.state.sink = sk
        return sk

    subscriptions = SubscriptionService(store=_store(), stripe=_stripe(), settings=s)
    credits = CreditService(_store(), sink=_sink())
    invoices = InvoiceService(_store())
    webhooks = WebhookService(
        store=_store(),
        subscriptions=subscriptions,
        credits=credits,
        invoices=invoices,
        sink=_sink(),
    )

    # FULL_REVIEW_1 A2: drain the ``fany:audit`` stream for ``run.finished``
    # events so a completed deal debits one credit against the org's
    # deal_credits_remaining (per-deal engagement billing). The consumer is a
    # no-op when Redis is not configured (hermetic tests / dev); the lifespan
    # loop still runs but each poll returns 0 immediately.
    from fany_config import get_settings

    from fany_billing.deal_completion import build_deal_completion_consumer
    from fany_billing.loop import build_lifespan as build_billing_lifespan

    _redis_url = get_settings().redis_url
    deal_consumer = build_deal_completion_consumer(
        credits, _store(), redis_url=_redis_url, sink=_sink()
    )
    lifespan = build_billing_lifespan(consumer=deal_consumer)
    # Rebuild the base app with the lifespan attached (FastAPI lifespan must
    # be set at construction; the no-op ready_fn is preserved).
    # Capture the resolved store/stripe/sink BEFORE rebinding app so
    # register_routes receives the same instances the services use.
    _resolved_store = _store()
    _resolved_stripe = _stripe()
    _resolved_sink = _sink()
    base = build_health_app("billing", ready_fn=lambda: True, lifespan=lifespan)
    app = base
    app.state.billing_settings = s
    app.state.store = _resolved_store
    app.state.stripe = _resolved_stripe
    app.state.sink = _resolved_sink
    app.state.deal_completion_consumer = deal_consumer

    @app.on_event("startup")
    def _validate_billing_secrets() -> None:
        s.validate_production()

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "billing"}

    @app.post("/billing/deals/poll")
    async def poll_deal_completions() -> dict[str, Any]:
        """FULL_REVIEW_1 A2: force-drain ``run.finished`` -> credit debit.

        Mirrors ``POST /rules/feedback/poll`` / ``POST /audit/bus/poll`` for
        operability: an operator can force a debit drain without waiting for
        the lifespan background loop. Returns the number of deals debited.
        """
        consumer = app.state.deal_completion_consumer
        if consumer is None:
            return {"debited": 0}
        return {"debited": consumer.poll_once()}

    @app.post("/billing/credits/expiry-sweep")
    async def sweep_credit_expiry() -> dict[str, Any]:
        """AGENTS_29.2: nudge orgs whose unused deal credits expire soon.

        Operator-triggerable (a scheduler hits this daily). Dedup is per-app
        in-memory, so repeat calls within a period do not re-nudge.
        """
        from fany_billing.services.credit_expiry import sweep_expiring_credits

        seen = getattr(app.state, "credit_expiry_nudged", None)
        if seen is None:
            seen = set()
            app.state.credit_expiry_nudged = seen
        emitted = sweep_expiring_credits(
            app.state.store, app.state.sink, already_nudged=seen
        )
        return {"nudged": len(emitted)}

    register_routes(
        app,
        store=_store(),
        subscriptions=subscriptions,
        credits=credits,
        invoices=invoices,
        webhooks=webhooks,
        stripe=_stripe(),
        sink=_sink(),
    )
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("BILLING_PORT", "8094")))


__all__ = ["app", "create_app"]
