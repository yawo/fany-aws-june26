"""Permission + role models (AGENTS_17 §2.2 + §2.4).

The closed permission vocabulary mirrors the seed in
``infra/init/teams_schema.sql``. Roles map to permission sets via
``ROLE_PERMISSIONS``; the resolver merges role-based permissions with direct
team-level grants (AGENTS_17 §2.4 precedence: org-admin -> team role -> team
grants).
"""

from __future__ import annotations

from typing import Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict

#: Closed permission vocabulary (AGENTS_17 §2.2). Mirrors the SQL seed so the
#: in-memory store + postgres backend agree on the matrix.
PERMISSIONS: tuple[str, ...] = (
    "deals.read",
    "deals.write",
    "deals.delete",
    "deals.export",
    "members.read",
    "members.invite",
    "members.remove",
    "members.manage_role",
    "analyses.read",
    "analyses.run",
    "documents.upload",
    "documents.delete",
)

#: Role -> permission set (AGENTS_17 §2.2 role_permissions seed).
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "member": frozenset(
        {
            "deals.read",
            "deals.write",
            "deals.export",
            "members.read",
            "analyses.read",
            "analyses.run",
            "documents.upload",
        }
    ),
    "lead": frozenset(
        {
            "deals.read",
            "deals.write",
            "deals.delete",
            "deals.export",
            "members.read",
            "members.invite",
            "members.remove",
            "members.manage_role",
            "analyses.read",
            "analyses.run",
            "documents.upload",
            "documents.delete",
        }
    ),
}

PermissionCategory = Literal["deals", "members", "analyses", "documents"]


class Permission(BaseModel):
    """One row from ``permissions`` (AGENTS_17 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    category: PermissionCategory
    description: str | None = None
    created_at: str


class PermissionRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    category: PermissionCategory
    description: str | None = None


class RolePermissionsRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_name: str
    permission: str


class TeamPermissionRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: ULID
    permission: str


def permissions_for_role(role: str) -> frozenset[str]:
    """Return the permission set a team role grants (AGENTS_17 §2.4)."""
    return ROLE_PERMISSIONS.get(role, frozenset())


__all__ = [
    "PERMISSIONS",
    "Permission",
    "PermissionCategory",
    "PermissionRow",
    "ROLE_PERMISSIONS",
    "RolePermissionsRow",
    "TeamPermissionRow",
    "permissions_for_role",
]
