"""Billing route registration (AGENTS_16 §2.5).

Each route module owns one billing surface (subscription / checkout / portal /
history / webhooks / admin). :func:`register_routes` attaches them all to the
FastAPI app built in :mod:`fany_billing.api.app`.
"""

from __future__ import annotations

from fastapi import FastAPI

from fany_billing.services import (
    CreditService,
    InvoiceService,
    SubscriptionService,
    WebhookService,
)
from fany_billing.services.notifications import NotificationSink
from fany_billing.services.stripe_client import StripeClient
from fany_billing.storage import BillingStore


def register_routes(
    app: FastAPI,
    *,
    store: BillingStore,
    subscriptions: SubscriptionService,
    credits: CreditService,
    invoices: InvoiceService,
    webhooks: WebhookService,
    stripe: StripeClient,
    sink: NotificationSink,
) -> None:
    """Attach the AGENTS_16 billing routes to ``app``."""
    from fany_billing.routes.admin import build_router as build_admin_router
    from fany_billing.routes.checkout import build_router as build_checkout_router
    from fany_billing.routes.history import build_router as build_history_router
    from fany_billing.routes.portal import build_router as build_portal_router
    from fany_billing.routes.subscription import build_router as build_subscription_router
    from fany_billing.routes.webhooks import build_router as build_webhooks_router

    app.include_router(build_subscription_router(subscriptions))
    app.include_router(build_checkout_router(subscriptions))
    app.include_router(build_portal_router(subscriptions))
    app.include_router(build_history_router(store, invoices))
    app.include_router(build_webhooks_router(stripe, webhooks))
    app.include_router(build_admin_router(store, stripe))

    from fany_billing.routes.engagements import build_router as build_engagements_router

    app.include_router(build_engagements_router(store))


__all__ = ["register_routes"]
