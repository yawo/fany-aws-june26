"""fany-admin: admin panel service (AGENTS_14).

Manages users, organizations, licenses, feature flags, audit logs, and system
configuration. All endpoints require the ``admin`` role. The admin service is
never exposed to the browser; the portal BFF resolves the bearer token to a
principal, looks up the role, and forwards it as ``X-User-Id`` / ``X-User-Role``
headers (mirrors the AGENTS_12/13 scoping pattern).

Public surface:
    create_app                 — FastAPI app (GET /admin/*).
    AdminStore                 — admin persistence protocol.
    InMemoryAdminStore         — hermetic tests + dev backend (seeds flags/tiers).
    PostgresAdminStore         — production backend (lazy; schema in
                                  infra/init/admin_schema.sql).
    AdminPrincipal / require_admin — RBAC seam (AGENTS_15 replaces the verify).
    UserService / OrganizationService / FeatureService / AuditService —
        service layer (each action emits an audit event).
"""

from __future__ import annotations

from fany_admin.api import create_app
from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import (
    AuditLog,
    FeatureFlag,
    LicenseTierRow,
    Organization,
    User,
)
from fany_admin.services import (
    AuditService,
    FeatureService,
    OrganizationService,
    UserService,
)
from fany_admin.services.audit_emitter import (
    AuditEventSink,
    HttpAuditEventSink,
    NullAuditEventSink,
    emit_audit,
)
from fany_admin.storage import (
    AdminStore,
    InMemoryAdminStore,
    PostgresAdminStore,
    build_store,
)

__all__ = [
    "AdminPrincipal",
    "AdminStore",
    "AuditLog",
    "AuditEventSink",
    "AuditService",
    "FeatureFlag",
    "FeatureService",
    "HttpAuditEventSink",
    "InMemoryAdminStore",
    "LicenseTierRow",
    "NullAuditEventSink",
    "Organization",
    "OrganizationService",
    "PostgresAdminStore",
    "UserService",
    "build_store",
    "create_app",
    "emit_audit",
    "require_admin",
    "User",
]
