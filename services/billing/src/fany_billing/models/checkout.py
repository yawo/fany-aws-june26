"""Checkout + portal models (AGENTS_16 §2.5)."""

from __future__ import annotations

from typing import Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

from fany_billing.models.subscription import Tier


class CheckoutRequest(BaseModel):
    """``POST /billing/checkout`` body (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    tier: Tier
    success_url: str | None = None
    cancel_url: str | None = None
    organization_id: ULID | None = None


class CheckoutResponse(BaseModel):
    checkout_url: str
    session_id: str | None = None


class PortalSessionResponse(BaseModel):
    portal_url: str


class AdminAccountRow(BaseModel):
    """``GET /admin/billing/accounts`` row (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    organization_name: str | None = None
    stripe_customer_id: str
    tier: Tier
    subscription_status: str
    total_revenue_cents: int = 0


class AdminAccountsResponse(BaseModel):
    accounts: list[AdminAccountRow]
    total: int = 0


class AdminRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    billing_account_id: ULID
    invoice_id: ULID
    amount_cents: int = Field(ge=0)
    reason: str = Field(min_length=1)


class AdminRefundResponse(BaseModel):
    refund_id: str
    status: str


__all__ = [
    "AdminAccountRow",
    "AdminAccountsResponse",
    "AdminRefundRequest",
    "AdminRefundResponse",
    "CheckoutRequest",
    "CheckoutResponse",
    "PortalSessionResponse",
]


# Re-export so ``from fany_billing.models import RefundRequest`` keeps working
# without a second import site (route modules import the basket symbol).
_ = Any
