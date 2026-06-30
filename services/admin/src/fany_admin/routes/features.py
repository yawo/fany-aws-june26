"""Feature flag routes (AGENTS_14 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import (
    FeatureFlag,
    FeatureListResponse,
    OverrideRequest,
    UpdateFeatureRequest,
)
from fany_admin.services import FeatureService


def build_router(service: FeatureService) -> APIRouter:
    router = APIRouter(prefix="/admin/features", tags=["admin-features"])

    @router.get("", response_model=FeatureListResponse)
    async def list_features(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, list[Any]]:
        flags: list[FeatureFlag] = service.list()
        return {"features": [f.model_dump(mode="json") for f in flags]}

    @router.put("/{feature_id}")
    async def update_feature(
        feature_id: str,
        body: UpdateFeatureRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.update(
                principal,
                feature_id,
                enabled_globally=body.enabled_globally,
                rollout_percentage=body.rollout_percentage,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.put("/{feature_id}/orgs/{org_id}")
    async def set_override(
        feature_id: str,
        org_id: str,
        body: OverrideRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.set_override(principal, feature_id, org_id, body.enabled)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.delete("/{feature_id}/orgs/{org_id}")
    async def delete_override(
        feature_id: str,
        org_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        service.delete_override(principal, feature_id, org_id)
        return {"success": True}

    return router


__all__ = ["build_router"]
