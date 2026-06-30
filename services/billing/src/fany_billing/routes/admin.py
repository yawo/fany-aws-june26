"""Admin billing routes (AGENTS_16 §2.5).

``GET  /admin/billing/accounts``         — paginated billing accounts.
``PUT  /admin/billing/tiers/{tier_name}`` — update a tier config.
``POST /admin/billing/refund``           — issue a Stripe refund.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from fany_billing.models import (
    AdminAccountRow,
    AdminAccountsResponse,
    AdminRefundRequest,
    AdminRefundResponse,
    UpdateTierConfigRequest,
)
from fany_billing.routes._auth import BillingPrincipal, require_admin
from fany_billing.services.stripe_client import StripeClient
from fany_billing.storage import BillingStore


def build_router(store: BillingStore, stripe: StripeClient) -> APIRouter:
    router = APIRouter(prefix="/admin/billing", tags=["admin-billing"])

    @router.get("/accounts", response_model=AdminAccountsResponse)
    async def list_accounts(
        principal: Annotated[BillingPrincipal, Depends(require_admin)],
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        tier: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        if tier is not None and tier not in ("starter", "professional", "enterprise"):
            raise HTTPException(422, "tier must be starter|professional|enterprise")
        rows, total = store.list_accounts(page=page, limit=limit, tier=tier)
        accounts = [
            AdminAccountRow(
                id=a.id,
                organization_id=a.organization_id,
                organization_name=None,
                stripe_customer_id=a.stripe_customer_id,
                tier=a.tier,
                subscription_status=a.status,
                total_revenue_cents=store.total_revenue_cents(a.id),
            ).model_dump(mode="json")
            for a in rows
        ]
        return {"accounts": accounts, "total": total}

    @router.put("/tiers/{tier_name}")
    async def update_tier(
        tier_name: str,
        body: UpdateTierConfigRequest,
        principal: Annotated[BillingPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        if tier_name not in ("starter", "professional", "enterprise"):
            raise HTTPException(404, f"license tier {tier_name!r} not found")
        try:
            store.update_tier(tier_name, body.model_dump(mode="json", exclude_none=True))  # type: ignore[arg-type]
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.post("/refund", response_model=AdminRefundResponse)
    async def refund(
        body: AdminRefundRequest,
        principal: Annotated[BillingPrincipal, Depends(require_admin)],
    ) -> dict[str, str]:
        invoice = store.get_invoice(str(body.invoice_id))
        if invoice is None:
            raise HTTPException(404, "invoice not found")
        account = store.get_account(str(body.billing_account_id))
        if account is None:
            raise HTTPException(404, "billing account not found")
        try:
            # The mock Stripe client accepts the invoice's stripe_invoice_id
            # as a payment_intent stand-in; production resolves the payment
            # intent from the invoice before refunding (AGENTS_16 §2.6).
            result = stripe.create_refund(
                payment_intent_id=invoice.stripe_invoice_id,
                amount_cents=body.amount_cents,
                reason=body.reason,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"stripe refund failed: {exc}") from exc
        return {
            "refund_id": str(result["id"]),
            "status": str(result["status"]),
        }

    return router


__all__ = ["build_router"]
