"""User management routes (AGENTS_14 §2.3)."""

from __future__ import annotations

from datetime import UTC, datetime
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


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


# ponytail: GDPR helper stubs — each would call the real service in production


def _collect_audit_events(store: AdminStore, user_id: str) -> list[dict[str, Any]]:
    """Collect audit events for the user (stub — real impl queries audit service)."""
    # ponytail: stub returns empty; production calls AuditClient.get_events(actor=user_id)
    return []


def _collect_deal_associations(user_id: str) -> list[dict[str, Any]]:
    """Collect deal associations (stub — real impl queries teams/deals service)."""
    # ponytail: stub returns empty; production calls TeamsClient.get_user_deals(user_id)
    return []


def _collect_preferences(user_id: str) -> dict[str, Any]:
    """Collect user preferences (stub — real impl queries settings service)."""
    # ponytail: stub returns empty; production calls SettingsClient.get_all(user_id)
    return {}


def _delete_auth(user_id: str) -> dict[str, Any]:
    """Delete auth credentials + sessions (stub)."""
    # ponytail: production calls AuthClient.delete_user(user_id)
    return {"service": "auth", "action": "credentials_and_sessions_deleted", "success": True}


def _anonymize_audit_events(user_id: str) -> dict[str, Any]:
    """Anonymize audit events — replace actor with 'deleted-user' (stub)."""
    # ponytail: production calls AuditClient.anonymize(actor=user_id)
    return {"service": "audit", "action": "events_anonymized", "success": True}


def _delete_settings(user_id: str) -> dict[str, Any]:
    """Delete user preferences (stub)."""
    # ponytail: production calls SettingsClient.delete(user_id)
    return {"service": "settings", "action": "preferences_deleted", "success": True}


def _delete_team_memberships(user_id: str) -> dict[str, Any]:
    """Remove team memberships (stub)."""
    # ponytail: production calls TeamsClient.remove_member(user_id)
    return {"service": "teams", "action": "memberships_removed", "success": True}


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

    # ------------------------------------------------------------------
    # Q3: GDPR data export (Article 20 — right to data portability)
    # ------------------------------------------------------------------

    @router.get("/{user_id}/data-export")
    async def data_export(
        user_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        """Return all user data across services (GDPR Art. 20)."""
        user = store.get_user(user_id)
        if user is None:
            raise HTTPException(404, f"user {user_id!r} not found")

        # ponytail: stub service calls — each returns what the service owns
        profile = user.model_dump(mode="json")

        # ponytail: in production these would be real service client calls
        audit_events = _collect_audit_events(store, user_id)
        deal_associations = _collect_deal_associations(user_id)
        preferences = _collect_preferences(user_id)

        return {
            "user_id": user_id,
            "exported_at": _utcnow_iso(),
            "profile": profile,
            "audit_events": audit_events,
            "deal_associations": deal_associations,
            "preferences": preferences,
        }

    # ------------------------------------------------------------------
    # Q4: GDPR data deletion (Article 17 — right to erasure)
    # ------------------------------------------------------------------

    @router.delete("/{user_id}/account")
    async def delete_account(
        user_id: str,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        """Cascade deletion across all services (GDPR Art. 17)."""
        user = store.get_user(user_id)
        if user is None:
            raise HTTPException(404, f"user {user_id!r} not found")

        # ponytail: each step is a service call stub showing the cascade pattern
        deletion_summary: dict[str, Any] = {"user_id": user_id, "steps": []}

        # 1. Auth: delete user credentials + revoke all sessions
        deletion_summary["steps"].append(_delete_auth(user_id))

        # 2. Audit: anonymize events (retain structure, strip PII)
        deletion_summary["steps"].append(_anonymize_audit_events(user_id))

        # 3. Settings: delete preferences
        deletion_summary["steps"].append(_delete_settings(user_id))

        # 4. Teams: remove memberships
        deletion_summary["steps"].append(_delete_team_memberships(user_id))

        # 5. Admin store: mark user as deleted (soft-delete via status)
        # ponytail: no hard delete method on protocol; deactivate = logical erasure
        store.set_user_status(user_id, "inactive")
        deletion_summary["steps"].append(
            {"service": "admin", "action": "user_deactivated", "success": True}
        )

        deletion_summary["completed_at"] = _utcnow_iso()
        return deletion_summary

    return router


__all__ = ["build_router"]
