"""fany-billing: billing service (AGENTS_16).

Stripe billing integration, subscription management, invoice history, credit
allocation, webhook handling, and admin billing endpoints. Hermetic by
default: in-memory billing store + mock Stripe client when no live postgres /
Stripe key is configured (mirrors AGENTS_08/13/14/15).

Public surface:
    create_app                — FastAPI app (``/billing/*`` + ``/admin/billing/*``).
    BillingSettings           — env-driven billing service settings.
    BillingStore              — billing persistence protocol.
    InMemoryBillingStore      — hermetic tests + dev backend (seeds tiers).
    PostgresBillingStore      — production backend (lazy; schema in
                                  ``infra/init/billing_schema.sql``).
    SubscriptionService       — checkout / portal / subscription view.
    CreditService             — deal-credit allocation on payment.
    InvoiceService            — invoice history recording.
    WebhookService            — Stripe webhook dispatch.
    StripeClient / build_client — Stripe API wrapper (mock + live).
    MockStripeClient          — hermetic Stripe client (no live account).
    encrypt / decrypt         — AES-256-GCM envelope for billing secrets.
    BillingPrincipal          — principal resolved from BFF-stamped headers.
"""

from __future__ import annotations

from fany_billing.api import create_app
from fany_billing.deal_completion import (
    AUDIT_STREAM as BILLING_AUDIT_STREAM,
)
from fany_billing.deal_completion import (
    DealCompletionConsumer,
    NullDealCompletionConsumer,
    RedisDealCompletionConsumer,
    build_deal_completion_consumer,
)
from fany_billing.models import (
    BillingAccount,
    BillingAccountCreate,
    BillingAccountUpdate,
    BillingHistoryResponse,
    CheckoutRequest,
    CheckoutResponse,
    InvoiceRow,
    PortalSessionResponse,
    RefundRequest,
    RefundResponse,
    SubscriptionResponse,
    SubscriptionStatus,
    Tier,
    TierFeatures,
    TierRow,
    TiersResponse,
    UpdateTierConfigRequest,
)
from fany_billing.routes._auth import BillingPrincipal, require_admin, require_principal
from fany_billing.services import (
    BillingError,
    CreditService,
    HttpNotificationSink,
    InvoiceService,
    LiveStripeClient,
    MockStripeClient,
    NotificationSink,
    NullNotificationSink,
    StripeClient,
    SubscriptionService,
    WebhookService,
    build_client,
    emit_notification,
)
from fany_billing.services.crypto import decrypt, encrypt
from fany_billing.settings import STRIPE_MOCK_KEY, BillingSettings
from fany_billing.storage import (
    BillingStore,
    InMemoryBillingStore,
    PostgresBillingStore,
    build_store,
)

__all__ = [
    "BillingAccount",
    "BillingAccountCreate",
    "BillingAccountUpdate",
    "BillingError",
    "BillingHistoryResponse",
    "BillingPrincipal",
    "BillingSettings",
    "BillingStore",
    "BILLING_AUDIT_STREAM",
    "CheckoutRequest",
    "CheckoutResponse",
    "CreditService",
    "DealCompletionConsumer",
    "HttpNotificationSink",
    "InMemoryBillingStore",
    "InvoiceRow",
    "InvoiceService",
    "LiveStripeClient",
    "MockStripeClient",
    "NullDealCompletionConsumer",
    "NullNotificationSink",
    "NotificationSink",
    "PortalSessionResponse",
    "PostgresBillingStore",
    "RedisDealCompletionConsumer",
    "RefundRequest",
    "RefundResponse",
    "STRIPE_MOCK_KEY",
    "StripeClient",
    "SubscriptionResponse",
    "SubscriptionService",
    "SubscriptionStatus",
    "Tier",
    "TierFeatures",
    "TierRow",
    "TiersResponse",
    "UpdateTierConfigRequest",
    "WebhookService",
    "build_client",
    "build_deal_completion_consumer",
    "build_store",
    "create_app",
    "decrypt",
    "emit_notification",
    "encrypt",
    "require_admin",
    "require_principal",
]
