"""Team deal assignment routes (AGENTS_17 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_teams.auth import (
    TeamsPrincipal,
    require_team_permission,
)
from fany_teams.models import AssignDealsRequest
from fany_teams.services import PermissionResolver, TeamService
from fany_teams.services.team_service import TeamError
from fany_teams.storage import TeamsStore


def build_router(
    service: TeamService,
    resolver: PermissionResolver,
    *,
    store: TeamsStore,
) -> APIRouter:
    router = APIRouter(prefix="/teams", tags=["teams-deals"])

    @router.get("/{team_id}/deals")
    async def list_team_deals(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("deals.read"))],
    ) -> dict[str, Any]:
        deal_ids = service.list_team_deals(team_id)
        deals = [
            {
                "id": did,
                "company_name": None,
                "status": None,
                "created_at": None,
                "assigned_by": None,
                "analysis_count": 0,
            }
            for did in deal_ids
        ]
        return {"deals": deals}

    @router.post("/{team_id}/deals")
    async def assign_deals(
        team_id: str,
        body: AssignDealsRequest,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("deals.write"))],
    ) -> dict[str, Any]:
        try:
            assigned = service.assign_deals(team_id=team_id, deal_ids=body.deal_ids)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"assigned_count": assigned}

    @router.delete("/{team_id}/deals/{deal_id}")
    async def unassign_deal(
        team_id: str,
        deal_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("deals.write"))],
    ) -> dict[str, bool]:
        try:
            service.unassign_deal(team_id=team_id, deal_id=deal_id)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    return router


__all__ = ["build_router"]
