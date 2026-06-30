"""Checkout routes (AGENTS_16 §2.5).

``POST /billing/checkout`` — create a Stripe checkout session for a tier.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_billing.models import CheckoutRequest
from fany_billing.routes._auth import BillingPrincipal, require_principal
from fany_billing.services import SubscriptionService
from fany_billing.services.subscription_service import BillingError


def build_router(service: SubscriptionService) -> APIRouter:
    router = APIRouter(prefix="/billing", tags=["billing-checkout"])

    @router.post("/checkout")
    async def create_checkout(
        body: CheckoutRequest,
        principal: Annotated[BillingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = (
            str(body.organization_id)
            if body.organization_id
            else (principal.organization_id or principal.user_id)
        )
        try:
            return service.create_checkout(
                organization_id=org_id,
                tier=body.tier,
                success_url=body.success_url,
                cancel_url=body.cancel_url,
            )
        except BillingError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    return router


__all__ = ["build_router"]
