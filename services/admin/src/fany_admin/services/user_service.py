"""User management service (AGENTS_14 §2.3).

Wraps the store with the audit-trail emission the AGENTS_14 §4 contract
requires: every invite / role change / status change / password reset /
bulk-deactivate emits a local ``audit_logs`` row + an AGENTS_08 ``AuditEvent``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fany_admin.auth import AdminPrincipal
from fany_admin.models import Role, User
from fany_admin.services.audit_emitter import AuditEventSink, emit_audit
from fany_admin.storage import AdminStore


def _expires(hours: int) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


class UserService:
    """Invite / deactivate / role-change / password-reset (AGENTS_14 §2.3)."""

    def __init__(self, store: AdminStore, sink: AuditEventSink) -> None:
        self._store = store
        self._sink = sink

    def list_users(
        self,
        principal: AdminPrincipal,
        *,
        page: int,
        limit: int,
        role: str | None,
        status: str | None,
        org_id: str | None,
    ) -> tuple[list[User], int]:
        users, total = self._store.list_users(
            page=page,
            limit=limit,
            role=role,
            status=status,
            org_id=org_id,
        )
        return users, total

    def invite(
        self,
        principal: AdminPrincipal,
        *,
        email: str,
        name: str,
        role: Role,
        organization_id: str,
    ) -> tuple[User, str]:
        user = self._store.invite_user(
            email=email,
            name=name,
            role=role,
            organization_id=organization_id,
        )
        emit_audit(
            self._store,
            self._sink,
            action="user.invited",
            resource_type="user",
            resource_id=user.id,
            details={
                "email": email,
                "name": name,
                "role": role,
                "organization_id": organization_id,
            },
            principal=principal,
        )
        return user, _expires(72)

    def set_role(self, principal: AdminPrincipal, user_id: str, new_role: Role) -> User:
        before = self._store.get_user(user_id)
        old_role = before.role if before else None
        user = self._store.set_user_role(user_id, new_role)
        emit_audit(
            self._store,
            self._sink,
            action="user.role_changed",
            resource_type="user",
            resource_id=user_id,
            details={"old_role": old_role, "new_role": new_role},
            principal=principal,
            actor_email=user.email,
        )
        return user

    def set_status(self, principal: AdminPrincipal, user_id: str, status: str) -> User:
        user = self._store.set_user_status(user_id, status)
        action = "user.deactivated" if status == "inactive" else "user.activated"
        emit_audit(
            self._store,
            self._sink,
            action=action,
            resource_type="user",
            resource_id=user_id,
            details={"status": status},
            principal=principal,
            actor_email=user.email,
        )
        return user

    def reset_password(self, principal: AdminPrincipal, user_id: str) -> str:
        user = self._store.get_user(user_id)
        emit_audit(
            self._store,
            self._sink,
            action="user.password_reset",
            resource_type="user",
            resource_id=user_id,
            details={},
            principal=principal,
            actor_email=user.email if user else None,
        )
        return _expires(1)

    def bulk_deactivate(self, principal: AdminPrincipal, user_ids: list[str]) -> int:
        count = self._store.bulk_deactivate(user_ids)
        emit_audit(
            self._store,
            self._sink,
            action="user.deactivated",
            resource_type="user",
            resource_id=None,
            details={"user_ids": user_ids, "deactivated_count": count},
            principal=principal,
        )
        return count


__all__ = ["UserService"]
