"""Team management routes (AGENTS_17 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_teams.auth import (
    TeamsPrincipal,
    require_admin,
    require_principal,
    require_team_permission,
)
from fany_teams.models import (
    CreateTeamRequest,
    CreateTeamResponse,
    UpdateTeamRequest,
)
from fany_teams.services import MembershipService, PermissionResolver, TeamService
from fany_teams.services.team_service import TeamError
from fany_teams.storage import TeamsStore


def build_router(
    service: TeamService,
    memberships: MembershipService,
    resolver: PermissionResolver,
    *,
    store: TeamsStore,
) -> APIRouter:
    router = APIRouter(prefix="/teams", tags=["teams"])

    @router.get("")
    async def list_teams(
        principal: Annotated[TeamsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        response = service.list_teams(
            organization_id=org_id,
            user_id=principal.user_id,
            org_role=principal.role,
        )
        return response.model_dump(mode="json")

    @router.post("", response_model=CreateTeamResponse, status_code=201)
    async def create_team(
        body: CreateTeamRequest,
        principal: Annotated[TeamsPrincipal, Depends(require_admin)],
    ) -> dict[str, str]:
        org_id = principal.organization_id or principal.user_id
        try:
            team = service.create_team(
                organization_id=org_id,
                name=body.name,
                description=body.description,
                creator_user_id=principal.user_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"id": team.id, "name": team.name}

    @router.get("/{team_id}")
    async def get_team(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("deals.read"))],
    ) -> dict[str, Any]:
        try:
            detail = service.get_team_detail(
                team_id=team_id,
                user_id=principal.user_id,
                org_role=principal.role,
            )
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return detail.model_dump(mode="json")

    @router.put("/{team_id}")
    async def update_team(
        team_id: str,
        body: UpdateTeamRequest,
        principal: Annotated[
            TeamsPrincipal, Depends(require_team_permission("members.manage_role"))
        ],
    ) -> dict[str, bool]:
        try:
            service.update_team(team_id, name=body.name, description=body.description)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    @router.delete("/{team_id}")
    async def delete_team(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.delete_team(team_id)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    return router


__all__ = ["build_router"]
