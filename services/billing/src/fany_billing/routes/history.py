"""Invoice history routes (AGENTS_16 §2.5).

``GET /billing/history`` — list the org's paid/open invoices.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_billing.routes._auth import BillingPrincipal, require_principal
from fany_billing.services import InvoiceService
from fany_billing.storage import BillingStore


def build_router(store: BillingStore, invoices: InvoiceService) -> APIRouter:
    router = APIRouter(prefix="/billing", tags=["billing-history"])

    @router.get("/history")
    async def list_history(
        principal: Annotated[BillingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        account = store.get_account_by_org(org_id)
        if account is None:
            raise HTTPException(404, "no billing account for organization")
        rows = invoices.list_invoices(billing_account_id=account.id)
        return {"invoices": [r.model_dump(mode="json") for r in rows]}

    return router


__all__ = ["build_router"]
