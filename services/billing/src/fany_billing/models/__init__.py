"""Billing models (AGENTS_16 §2.1 + §2.4).

Mirrors the ``billing_accounts`` / ``billing_history`` / ``license_tiers``
tables seeded by ``infra/init/billing_schema.sql``: the in-memory store
(hermetic tests) + postgres backend (production) both round-trip through these
models. The license-tier matrix re-uses the AGENTS_14 ``LicenseTier`` shape so
the admin service (which still owns ``license_tiers``) and the billing service
agree on the feature matrix.
"""

from fany_billing.models.checkout import (
    AdminAccountRow,
    AdminAccountsResponse,
    AdminRefundRequest,
    AdminRefundResponse,
    CheckoutRequest,
    CheckoutResponse,
    PortalSessionResponse,
)
from fany_billing.models.engagement import (
    ENGAGEMENT_PRICES,
    DealEngagement,
    DealEngagementCreate,
    DealEngagementListResponse,
    DealEngagementResponse,
    EngagementStatus,
    EngagementTier,
)
from fany_billing.models.invoice import (
    BillingHistoryResponse,
    InvoiceRow,
    InvoiceStatus,
    RefundRequest,
    RefundResponse,
)
from fany_billing.models.subscription import (
    BillingAccount,
    BillingAccountCreate,
    BillingAccountUpdate,
    SubscriptionResponse,
    SubscriptionStatus,
    Tier,
    TierFeatures,
    TierRow,
    TiersResponse,
    UpdateTierConfigRequest,
)

__all__ = [
    "AdminAccountRow",
    "AdminAccountsResponse",
    "AdminRefundRequest",
    "AdminRefundResponse",
    "BillingAccount",
    "BillingAccountCreate",
    "BillingAccountUpdate",
    "BillingHistoryResponse",
    "CheckoutRequest",
    "CheckoutResponse",
    "InvoiceRow",
    "InvoiceStatus",
    "PortalSessionResponse",
    "RefundRequest",
    "RefundResponse",
    "SubscriptionResponse",
    "SubscriptionStatus",
    "Tier",
    "TierFeatures",
    "TierRow",
    "TiersResponse",
    "UpdateTierConfigRequest",
    "DealEngagement",
    "DealEngagementCreate",
    "DealEngagementListResponse",
    "DealEngagementResponse",
    "EngagementStatus",
    "EngagementTier",
    "ENGAGEMENT_PRICES",
]
