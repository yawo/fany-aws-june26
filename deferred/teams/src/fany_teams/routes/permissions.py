"""Team permission routes (AGENTS_17 §2.3 + §2.4).

Admin-only endpoints for managing the permission vocabulary + direct
team-level grants. The role -> permission matrix is seeded and immutable at
runtime (AGENTS_17 §2.2); direct team grants are the additive surface admins
use to grant a single permission to a team (e.g. an external auditor needs
``deals.read`` on one team only).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_teams.auth import TeamsPrincipal, require_admin, require_team_permission
from fany_teams.models import TeamPermissionGrant
from fany_teams.services import PermissionResolver
from fany_teams.storage import TeamsStore


def build_router(
    resolver: PermissionResolver,
    *,
    store: TeamsStore,
) -> APIRouter:
    router = APIRouter(prefix="/teams", tags=["teams-permissions"])

    @router.get("/{team_id}/permissions")
    async def list_team_permissions(
        team_id: str,
        principal: Annotated[TeamsPrincipal, Depends(require_team_permission("members.read"))],
    ) -> dict[str, Any]:
        perms = store.list_team_permission_grants(team_id)
        return {"permissions": perms}

    @router.post("/{team_id}/permissions")
    async def grant_team_permission(
        team_id: str,
        body: TeamPermissionGrant,
        principal: Annotated[TeamsPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        # Verify the team exists; require_admin already gates the role.
        if store.get_team(team_id) is None:
            raise HTTPException(status_code=404, detail=f"team {team_id!r} not found")
        try:
            store.grant_team_permission(team_id=team_id, permission=body.permission)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"success": True}

    @router.delete("/{team_id}/permissions/{permission}")
    async def revoke_team_permission(
        team_id: str,
        permission: str,
        principal: Annotated[TeamsPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        store.revoke_team_permission(team_id=team_id, permission=permission)
        return {"success": True}

    @router.get("/permissions")
    async def list_permission_vocabulary(
        principal: Annotated[TeamsPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        rows = store.list_permissions()
        return {
            "permissions": [
                {
                    "id": p.id,
                    "name": p.name,
                    "category": p.category,
                    "description": p.description,
                }
                for p in rows
            ]
        }

    return router


__all__ = ["build_router"]
