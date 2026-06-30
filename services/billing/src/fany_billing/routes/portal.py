"""Customer-portal routes (AGENTS_16 §2.5).

``POST /billing/portal`` — create a Stripe customer-portal session.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_billing.routes._auth import BillingPrincipal, require_principal
from fany_billing.services import SubscriptionService
from fany_billing.services.subscription_service import BillingError


def build_router(service: SubscriptionService) -> APIRouter:
    router = APIRouter(prefix="/billing", tags=["billing-portal"])

    @router.post("/portal")
    async def create_portal(
        principal: Annotated[BillingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        try:
            return service.create_portal(organization_id=org_id)
        except BillingError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    return router


__all__ = ["build_router"]
