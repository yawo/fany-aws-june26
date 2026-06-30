"""Audit log query service (AGENTS_14 §2.3).

Thin wrapper over the store's ``list_audit_logs`` so the route handler stays
small. The audit logs are append-only in practice (no UPDATE/DELETE path in
the admin service); the canonical, versioned trail lives in AGENTS_08
(``audit_events``), which the admin service also emits to (see
:mod:`fany_admin.services.audit_emitter`).
"""

from __future__ import annotations

from fany_admin.models import AuditLog
from fany_admin.storage import AdminStore


class AuditService:
    """Query the admin ``audit_logs`` table (AGENTS_14 §2.3)."""

    def __init__(self, store: AdminStore) -> None:
        self._store = store

    def list(
        self,
        *,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        from_ts: str | None = None,
        to_ts: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> tuple[list[AuditLog], int]:
        return self._store.list_audit_logs(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            from_ts=from_ts,
            to_ts=to_ts,
            page=page,
            limit=limit,
        )


__all__ = ["AuditService"]
