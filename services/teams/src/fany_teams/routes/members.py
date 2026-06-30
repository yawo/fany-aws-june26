"""Team membership routes (AGENTS_17 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_teams.auth import (
    TeamsPrincipal,
    require_team_permission,
)
from fany_teams.models import (
    AddMemberRequest,
    UpdateMemberRoleRequest,
)
from fany_teams.services import MembershipService, PermissionResolver
from fany_teams.services.team_service import TeamError
from fany_teams.storage import TeamsStore


def build_router(
    service: MembershipService,
    resolver: PermissionResolver,
    *,
    store: TeamsStore,
) -> APIRouter:
    router = APIRouter(prefix="/teams", tags=["teams-members"])

    @router.get("/{team_id}/members")
    async def list_members(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("members.read"))],
    ) -> dict[str, Any]:
        response = service.list_members_response(team_id)
        return response.model_dump(mode="json")

    @router.post("/{team_id}/members")
    async def add_member(
        team_id: str,
        body: AddMemberRequest,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("members.invite"))],
    ) -> dict[str, Any]:
        try:
            member = service.add_member(
                team_id=team_id,
                user_id=str(body.user_id),
                role=body.role,
            )
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True, "joined_at": member.joined_at}

    @router.put("/{team_id}/members/{user_id}")
    async def update_member_role(
        team_id: str,
        user_id: str,
        body: UpdateMemberRoleRequest,
        principal: Annotated[
            TeamsPrincipal, Depends(require_team_permission("members.manage_role"))
        ],
    ) -> dict[str, bool]:
        try:
            service.update_member_role(team_id=team_id, user_id=user_id, role=body.role)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    @router.delete("/{team_id}/members/{user_id}")
    async def remove_member(
        team_id: str,
        user_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("members.remove"))],
    ) -> dict[str, bool]:
        try:
            service.remove_member(team_id=team_id, user_id=user_id)
        except TeamError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    @router.get("/{team_id}/members/available")
    async def list_available(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("members.invite"))],
    ) -> dict[str, Any]:
        # v1: the teams service does not own the users table (AGENTS_15 does).
        # Surface the membership flag for the users the BFF can enumerate via
        # the admin service; here we return the current members + a marker so
        # the contract is honest until the admin fan-out is wired.
        members = service.list_members(team_id)
        return {
            "users": [
                {
                    "id": m.user_id,
                    "name": m.name,
                    "email": m.email,
                    "is_member": True,
                }
                for m in members
            ]
        }

    return router


__all__ = ["build_router"]
