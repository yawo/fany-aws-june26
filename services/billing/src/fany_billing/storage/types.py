"""Billing store protocol (AGENTS_16 §2.4).

The store owns the ``billing_accounts``, ``billing_history`` and
``license_tiers`` tables. ``license_tiers`` is also owned (read-side) by the
admin service (AGENTS_14); the billing service seeds its own copy so it is
functional without a live admin service, and the two are kept in sync by the
shared ``infra/init`` seed (dev agrees; production routes tier writes through
the admin service).

The store deliberately does **not** own the ``organizations`` table: it
mutates ``deal_credits_remaining`` via the admin service's
``adjust_credits``/``set_organization_tier`` seams (the admin service owns
``organizations``). The billing store keeps a credits mirror (``credits_by_org``)
so the hermetic in-memory service can answer ``GET /billing/subscription``
without a live admin service — the postgres backend fans the credit update out
to the admin service's ``PUT /admin/organizations/{id}/credits`` endpoint.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fany_billing.models import (
    BillingAccount,
    BillingAccountCreate,
    BillingAccountUpdate,
    InvoiceRow,
    SubscriptionStatus,
    Tier,
    TierRow,
)


@runtime_checkable
class BillingStore(Protocol):
    """Persistence for billing accounts + invoice history + license tiers."""

    # --- license tiers --------------------------------------------------
    def list_tiers(self) -> list[TierRow]: ...

    def get_tier(self, name: Tier) -> TierRow | None: ...

    def get_tier_by_stripe_price(self, stripe_price_id: str) -> TierRow | None: ...

    def update_tier(self, name: Tier, payload: dict[str, Any]) -> TierRow: ...

    # --- billing accounts ------------------------------------------------
    def get_account(self, billing_account_id: str) -> BillingAccount | None: ...

    def get_account_by_org(self, organization_id: str) -> BillingAccount | None: ...

    def get_account_by_customer(self, stripe_customer_id: str) -> BillingAccount | None: ...

    def list_accounts(
        self,
        *,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> tuple[list[BillingAccount], int]: ...

    def create_account(self, payload: BillingAccountCreate) -> BillingAccount: ...

    def update_account(
        self, billing_account_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount: ...

    def update_account_by_org(
        self, organization_id: str, patch: BillingAccountUpdate
    ) -> BillingAccount: ...

    def set_account_status(
        self, billing_account_id: str, status: SubscriptionStatus
    ) -> BillingAccount: ...

    # --- invoice history -------------------------------------------------
    def list_invoices(self, billing_account_id: str) -> list[InvoiceRow]: ...

    def create_invoice(self, invoice: InvoiceRow) -> InvoiceRow: ...

    def get_invoice(self, invoice_id: str) -> InvoiceRow | None: ...

    def total_revenue_cents(self, billing_account_id: str) -> int: ...

    # --- credits mirror (hermetic) --------------------------------------
    def get_credits(self, organization_id: str) -> tuple[float | None, int]:
        """Return ``(deals_used, deals_included)`` for an org.

        ``deals_used`` is a float: a screening pass costs 0.1 credit (AGENTS_24).
        ``None`` means the store cannot report usage (production: the admin
        service owns the counter) — callers must not treat unknown as zero
        when making customer-facing claims.
        """

    def set_credits(self, organization_id: str, *, used: float, included: int) -> None: ...

    def add_credits(self, organization_id: str, amount: int) -> int:
        """Add ``amount`` deal credits to an org; return the new total."""

    def mark_deal_debited(self, run_id: str) -> bool:
        """Record a run's credit debit; return True on first sight, False if
        already recorded — durable idempotency across a consumer restart."""

    def set_tier_for_org(self, organization_id: str, tier: Tier) -> None: ...

    def close(self) -> None: ...


__all__ = ["BillingStore"]
