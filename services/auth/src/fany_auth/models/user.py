"""User model + role/permission vocabulary (AGENTS_15 §2.2/§2.5).

Mirrors the ``users`` table seeded by ``infra/init/auth_schema.sql``: the
in-memory store (hermetic tests) + postgres backend (production) both
round-trip through this model. The permission matrix is the closed
vocabulary referenced by the RBAC middleware (§2.5).
"""

from __future__ import annotations

from typing import Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, EmailStr

Role = Literal["analyst", "admin"]
UserStatus = Literal["pending", "active", "inactive", "pending_verification"]
AuthProvider = Literal["email", "google", "sso"]

#: Closed permission vocabulary (AGENTS_15 §2.5). RBAC middleware checks
#: membership in ``claims.permissions``; the matrix below maps a role to the
#: permissions the JWT carries for it.
ANALYST_PERMISSIONS: frozenset[str] = frozenset(
    {
        "read:own_profile",
        "write:own_profile",
        "read:own_org",
        "read:deals",
        "write:deals",
        "read:analyses",
        "read:own_settings",
        "write:own_settings",
    }
)
ADMIN_PERMISSIONS: frozenset[str] = ANALYST_PERMISSIONS | frozenset(
    {
        "read:all_orgs",
        "write:orgs",
        "read:all_users",
        "write:users",
        "manage:licenses",
        "manage:features",
        "read:audit_logs",
        "manage:system",
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "analyst": ANALYST_PERMISSIONS,
    "admin": ADMIN_PERMISSIONS,
}


def permissions_for_role(role: str) -> frozenset[str]:
    """Return the permission set a role grants (AGENTS_15 §2.5)."""
    return ROLE_PERMISSIONS.get(role, ANALYST_PERMISSIONS)


class User(BaseModel):
    """One row from the ``users`` table (AGENTS_15 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    email: EmailStr
    name: str | None = None
    password_hash: str | None = None
    role: Role = "analyst"
    organization_id: ULID | None = None
    organization_name: str | None = None
    auth_provider: AuthProvider = "email"
    provider_id: str | None = None
    avatar_url: str | None = None
    status: UserStatus = "pending"
    last_login_at: str | None = None
    created_at: str


class UserCreate(BaseModel):
    """Internal user-creation payload (used by register + Google OAuth)."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    name: str | None = None
    role: Role = "analyst"
    organization_id: ULID | None = None
    auth_provider: AuthProvider = "email"
    provider_id: str | None = None
    avatar_url: str | None = None
    password: str | None = None


class UserUpdate(BaseModel):
    """Mutable fields a caller may patch on a user."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    role: Role | None = None
    status: UserStatus | None = None
    organization_id: ULID | None = None
    last_login_at: str | None = None


__all__ = [
    "ADMIN_PERMISSIONS",
    "ANALYST_PERMISSIONS",
    "AuthProvider",
    "Role",
    "ROLE_PERMISSIONS",
    "User",
    "UserCreate",
    "UserStatus",
    "UserUpdate",
    "permissions_for_role",
]
