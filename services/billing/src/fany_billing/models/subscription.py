"""Subscription + tier models (AGENTS_16 §2.1 + §2.4).

``BillingAccount`` mirrors ``billing_accounts``; ``TierRow`` mirrors the
``license_tiers`` table (the billing service reads tiers from its own seed so
it is functional without a live admin service, while the admin service keeps
owning the canonical tier matrix — the two are kept in sync by the shared
``infra/init`` seed so dev agrees). ``SubscriptionResponse`` is the shape
``GET /billing/subscription`` returns.
"""

from __future__ import annotations

from typing import Any, Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

Tier = Literal["starter", "professional", "enterprise"]
SubscriptionStatus = Literal["active", "past_due", "canceled", "trialing", "incomplete"]


class TierFeatures(BaseModel):
    """Feature matrix for a license tier (mirrors AGENTS_14 §2.3)."""

    model_config = ConfigDict(extra="allow")

    portfolio_monitoring: bool = False
    dcf_model: bool = False
    lbo_model: bool = False
    sso: bool = False
    max_users: int = 1


class TierRow(BaseModel):
    """One row from ``license_tiers`` (AGENTS_16 §2.4)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: Tier
    # NULL until an operator sets the tier's Stripe price (admin seeds the tiers).
    stripe_price_id: str | None = None
    monthly_price_cents: int = Field(ge=0)
    included_deals: int = Field(ge=0)
    overage_price_cents: int = Field(ge=0)
    features: TierFeatures


class TiersResponse(BaseModel):
    tiers: list[TierRow]


class UpdateTierConfigRequest(BaseModel):
    """Admin payload for ``PUT /admin/billing/tiers/{tier_name}``."""

    model_config = ConfigDict(extra="forbid")

    monthly_price_cents: int = Field(ge=0)
    included_deals: int = Field(ge=0)
    overage_price_cents: int = Field(ge=0)
    features: TierFeatures
    stripe_price_id: str | None = None


class BillingAccount(BaseModel):
    """One row from ``billing_accounts`` (AGENTS_16 §2.4)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    stripe_customer_id: str
    stripe_subscription_id: str | None = None
    tier: Tier = "starter"
    status: SubscriptionStatus = "incomplete"
    billing_email: str | None = None
    billing_address: dict[str, Any] | None = None
    payment_method_last4: str | None = None
    payment_method_brand: str | None = None
    current_period_start: str | None = None
    current_period_end: str | None = None
    cancel_at_period_end: bool = False
    created_at: str
    updated_at: str


class BillingAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: ULID
    stripe_customer_id: str
    billing_email: str | None = None
    billing_address: dict[str, Any] | None = None


class BillingAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stripe_subscription_id: str | None = None
    tier: Tier | None = None
    status: SubscriptionStatus | None = None
    billing_email: str | None = None
    billing_address: dict[str, Any] | None = None
    payment_method_last4: str | None = None
    payment_method_brand: str | None = None
    current_period_start: str | None = None
    current_period_end: str | None = None
    cancel_at_period_end: bool | None = None


class SubscriptionResponse(BaseModel):
    """``GET /billing/subscription`` response (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    tier: Tier
    status: SubscriptionStatus
    current_period_start: str | None = None
    current_period_end: str | None = None
    cancel_at_period_end: bool = False
    deals_used: float  # fractional: a screening pass costs 0.1 (AGENTS_24)
    deals_included: int


__all__ = [
    "BillingAccount",
    "BillingAccountCreate",
    "BillingAccountUpdate",
    "SubscriptionResponse",
    "SubscriptionStatus",
    "Tier",
    "TierFeatures",
    "TierRow",
    "TiersResponse",
    "UpdateTierConfigRequest",
]
