"""Subscription routes (AGENTS_16 §2.5).

``GET /billing/subscription`` — the org's current tier + status + credit use.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from fany_billing.routes._auth import BillingPrincipal, require_principal
from fany_billing.services import SubscriptionService
from fany_billing.services.subscription_service import BillingError


def build_router(service: SubscriptionService) -> APIRouter:
    router = APIRouter(prefix="/billing", tags=["billing-subscription"])

    @router.get("/subscription")
    async def get_subscription(
        principal: Annotated[BillingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        try:
            sub = service.get_subscription(organization_id=org_id)
        except BillingError as exc:
            from fastapi import HTTPException

            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return sub.model_dump(mode="json")

    return router


__all__ = ["build_router"]
