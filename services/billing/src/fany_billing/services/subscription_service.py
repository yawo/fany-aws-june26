"""Subscription service (AGENTS_16 §2.6 + §2.5).

High-level orchestration tying the billing store, Stripe client, credit
service, and invoice service together so the route layer is thin. The route
handlers translate ``BillingError`` -> HTTP statuses; everything else is a
service-layer concern.
"""

from __future__ import annotations

import logging
from typing import Any

from fany_billing.models import (
    BillingAccount,
    BillingAccountCreate,
    BillingAccountUpdate,
    SubscriptionResponse,
    SubscriptionStatus,
    Tier,
)
from fany_billing.services.stripe_client import StripeClient
from fany_billing.settings import BillingSettings
from fany_billing.storage import BillingStore

log = logging.getLogger("fany_billing.subscription")


class BillingError(Exception):
    """Base billing error (routes map these to 4xx)."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class SubscriptionService:
    """Subscription + billing-account orchestration (AGENTS_16 §2.5/§2.6)."""

    def __init__(
        self,
        *,
        store: BillingStore,
        stripe: StripeClient,
        settings: BillingSettings,
    ) -> None:
        self._store = store
        self._stripe = stripe
        self._settings = settings

    @property
    def store(self) -> BillingStore:
        return self._store

    @property
    def stripe(self) -> StripeClient:
        return self._stripe

    @property
    def settings(self) -> BillingSettings:
        return self._settings

    # ------------------------------------------------------ subscription view

    def get_subscription(self, *, organization_id: str) -> SubscriptionResponse:
        account = self._store.get_account_by_org(organization_id)
        if account is None:
            # No billing account yet: the org is on the default (starter) tier
            # with the starter included deals. Honest default so the portal can
            # render the upgrade prompt without a 404.
            tier_row = self._store.get_tier("starter")
            included = tier_row.included_deals if tier_row else 3
            return SubscriptionResponse(
                tier="starter",
                status="incomplete",
                deals_used=0,
                deals_included=included,
            )
        used, included = self._store.get_credits(organization_id)
        return SubscriptionResponse(
            tier=account.tier,
            status=account.status,
            current_period_start=account.current_period_start,
            current_period_end=account.current_period_end,
            cancel_at_period_end=account.cancel_at_period_end,
            deals_used=used if used is not None else 0,
            deals_included=included,
        )

    # --------------------------------------------------------- checkout flow

    def create_checkout(
        self,
        *,
        organization_id: str,
        tier: Tier,
        success_url: str | None,
        cancel_url: str | None,
    ) -> dict[str, Any]:
        tier_row = self._store.get_tier(tier)
        if tier_row is None:
            raise BillingError(f"unknown tier {tier!r}", status=404)
        if not tier_row.stripe_price_id:
            raise BillingError(f"tier {tier!r} has no Stripe price configured", status=409)
        base = self._settings.portal_base_url
        success = success_url or f"{base}/settings/billing?checkout=success"
        cancel = cancel_url or f"{base}/settings/billing?checkout=cancel"
        account = self._store.get_account_by_org(organization_id)
        customer_id = account.stripe_customer_id if account else None
        session = self._stripe.create_checkout_session(
            org_id=organization_id,
            customer_id=customer_id,
            price_id=tier_row.stripe_price_id,
            success_url=success,
            cancel_url=cancel,
            tier=tier,
        )
        return {"checkout_url": session["url"], "session_id": session.get("id")}

    def create_portal(self, *, organization_id: str) -> dict[str, str]:
        account = self._require_account_for_org(organization_id)
        session = self._stripe.create_portal_session(
            customer_id=account.stripe_customer_id,
            return_url=f"{self._settings.portal_base_url}/settings/billing",
        )
        return {"portal_url": session["url"]}

    # ------------------------------------------------------- account lifecycle

    def get_or_create_account(
        self, *, organization_id: str, billing_email: str | None = None
    ) -> BillingAccount:
        existing = self._store.get_account_by_org(organization_id)
        if existing is not None:
            return existing
        customer_id = self._stripe.get_or_create_customer(
            org_id=organization_id, email=billing_email
        )
        return self._store.create_account(
            BillingAccountCreate(
                organization_id=organization_id,
                stripe_customer_id=customer_id,
                billing_email=billing_email,
            )
        )

    def sync_subscription(
        self,
        *,
        organization_id: str,
        stripe_subscription_id: str,
        tier: Tier,
        status: SubscriptionStatus,
        current_period_start: str | None = None,
        current_period_end: str | None = None,
        cancel_at_period_end: bool = False,
    ) -> BillingAccount:
        account = self._store.get_account_by_org(organization_id)
        if account is None:
            customer_id = self._stripe.get_or_create_customer(org_id=organization_id, email=None)
            account = self._store.create_account(
                BillingAccountCreate(
                    organization_id=organization_id,
                    stripe_customer_id=customer_id,
                )
            )
        return self._store.update_account(
            account.id,
            BillingAccountUpdate(
                stripe_subscription_id=stripe_subscription_id,
                tier=tier,
                status=status,
                current_period_start=current_period_start,
                current_period_end=current_period_end,
                cancel_at_period_end=cancel_at_period_end,
            ),
        )

    def _require_account_for_org(self, organization_id: str) -> BillingAccount:
        account = self._store.get_account_by_org(organization_id)
        if account is None:
            raise BillingError("no billing account for organization; subscribe first", status=404)
        return account


__all__ = ["BillingError", "SubscriptionService"]
