"""License tier management routes (AGENTS_14 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import LicenseTierRow, LicenseTiersResponse, UpdateTierConfigRequest
from fany_admin.services import OrganizationService
from fany_admin.storage import AdminStore


def build_router(service: OrganizationService, *, store: AdminStore) -> APIRouter:
    router = APIRouter(prefix="/admin/licenses", tags=["admin-licenses"])

    @router.get("/tiers", response_model=LicenseTiersResponse)
    async def list_tiers(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, list[Any]]:
        tiers: list[LicenseTierRow] = store.list_license_tiers()
        return {"tiers": [t.model_dump(mode="json") for t in tiers]}

    @router.put("/tiers/{tier_name}")
    async def update_tier(
        tier_name: str,
        body: UpdateTierConfigRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        if tier_name not in ("starter", "professional", "enterprise"):
            raise HTTPException(404, f"license tier {tier_name!r} not found")
        try:
            store.update_license_tier(tier_name, body.model_dump(mode="json"))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    return router


__all__ = ["build_router"]
