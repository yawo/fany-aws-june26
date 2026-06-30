"""User management routes (AGENTS_14 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import (
    BulkDeactivateRequest,
    BulkDeactivateResponse,
    InviteUserRequest,
    InviteUserResponse,
    ResetPasswordResponse,
    UpdateRoleRequest,
    UpdateStatusRequest,
    User,
    UserListResponse,
)
from fany_admin.services import UserService
from fany_admin.storage import AdminStore


def _csv(users: list[User]) -> str:
    header = "id,email,name,role,organization_id,status,last_login_at,created_at,auth_provider"
    lines = [header]
    for u in users:
        lines.append(
            f"{u.id},{u.email},{u.name or ''},{u.role},"
            f"{u.organization_id or ''},{u.status},"
            f"{u.last_login_at or ''},{u.created_at},{u.auth_provider}"
        )
    return "\n".join(lines) + "\n"


def build_router(service: UserService, *, store: AdminStore) -> APIRouter:
    router = APIRouter(prefix="/admin/users", tags=["admin-users"])

    @router.get("", response_model=UserListResponse)
    async def list_users(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        role: Annotated[str | None, Query()] = None,
        status: Annotated[str | None, Query()] = None,
        org_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        if role is not None and role not in ("analyst", "admin"):
            raise HTTPException(422, "role must be 'analyst' or 'admin'")
        if status is not None and status not in ("active", "inactive", "pending"):
            raise HTTPException(422, "status must be active|inactive|pending")
        users, total = service.list_users(
            principal,
            page=page,
            limit=limit,
            role=role,
            status=status,
            org_id=org_id,
        )
        return {
            "users": [u.model_dump(mode="json") for u in users],
            "total": total,
            "page": page,
            "limit": limit,
        }

    @router.post("/invite", response_model=InviteUserResponse)
    async def invite_user(
        body: InviteUserRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        try:
            user, expires_at = service.invite(
                principal,
                email=str(body.email),
                name=body.name,
                role=body.role,
                organization_id=body.organization_id,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"id": user.id, "invite_sent": True, "invite_expires_at": expires_at}

    @router.put("/{user_id}/role")
    async def update_role(
        user_id: str,
        body: UpdateRoleRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.set_role(principal, user_id, body.role)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.put("/{user_id}/status")
    async def update_status(
        user_id: str,
        body: UpdateStatusRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, bool]:
        try:
            service.set_status(principal, user_id, body.status)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"success": True}

    @router.post("/{user_id}/reset-password", response_model=ResetPasswordResponse)
    async def reset_password(
        user_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        if store.get_user(user_id) is None:
            raise HTTPException(404, f"user {user_id!r} not found")
        expires_at = service.reset_password(principal, user_id)
        return {"reset_sent": True, "reset_expires_at": expires_at}

    @router.post("/bulk-deactivate", response_model=BulkDeactivateResponse)
    async def bulk_deactivate(
        body: BulkDeactivateRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, int]:
        count = service.bulk_deactivate(principal, body.user_ids)
        return {"deactivated_count": count}

    @router.get("/export")
    async def export_users(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> Response:
        users, _ = service.list_users(
            principal,
            page=1,
            limit=10_000,
            role=None,
            status=None,
            org_id=None,
        )
        return Response(
            content=_csv(users),
            media_type="application/csv",
            headers={"Content-Disposition": 'attachment; filename="users.csv"'},
        )

    return router


__all__ = ["build_router"]
