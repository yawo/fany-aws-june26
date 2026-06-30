"""Organization management routes (AGENTS_14 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import (
    CreateOrganizationRequest,
    CreateOrganizationResponse,
    CreditsAdjustResponse,
    CreditsOperation,
    OrganizationListResponse,
    UpdateOrganizationRequest,
    UpdateTierRequest,
    User,
)
from fany_admin.services import OrganizationService
from fany_admin.storage import AdminStore


def build_router(service: OrganizationService, *, store: AdminStore) -> APIRouter:
    router = APIRouter(prefix="/admin/organizations", tags=["admin-organizations"])

    @router.get("", response_model=OrganizationListResponse)
    async def list_organizations(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        tier: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        if tier is not None and tier not in ("starter", "professional", "enterprise"):
            raise HTTPException(422, "tier must be starter|professional|enterprise")
        orgs, total = service.list(page=page, limit=limit, tier=tier)
        return {"organizations": [o.model_dump(mode="json") for o in orgs], "total": total}

    @router.post("", response_model=CreateOrganizationResponse, status_code=201)
    async def create_organization(
        body: CreateOrganizationRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, str]:
        org = service.create(
            principal,
            name=body.name,
            license_tier=body.license_tier,
            initial_credits=body.initial_credits,
        )
        return {"id": org.id}

    @router.put("/{org_id}")
    async def update_organization(
        org_id: str,
        body: UpdateOrganizationRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.rename(principal, org_id, body.name)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.put("/{org_id}/credits", response_model=CreditsAdjustResponse)
    async def adjust_credits(
        org_id: str,
        body: CreditsOperation,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, int]:
        try:
            previous, new_credits = service.adjust_credits(
                principal,
                org_id,
                operation=body.operation,
                amount=body.amount,
                reason=body.reason,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"previous_credits": previous, "new_credits": new_credits}

    @router.put("/{org_id}/tier")
    async def update_tier(
        org_id: str,
        body: UpdateTierRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.set_tier(principal, org_id, body.tier)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.get("/{org_id}/users")
    async def org_users(
        org_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        if store.get_organization(org_id) is None:
            raise HTTPException(404, f"organization {org_id!r} not found")
        users, _ = store.list_users(org_id=org_id)
        return {"users": [u.model_dump(mode="json") for u in users]}

    @router.get("/{org_id}/deals")
    async def org_deals(
        org_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        if store.get_organization(org_id) is None:
            raise HTTPException(404, f"organization {org_id!r} not found")
        # AGENTS_14: list the org's deals. v1 has no deals table in the admin
        # store (deals live in the ingestion service); return an empty list so
        # the contract is honest until the ingestion fan-out is wired.
        return {"deals": []}

    return router


__all__ = ["build_router"]


# Re-exported for route modules that need the User type at import time.
_ = User
