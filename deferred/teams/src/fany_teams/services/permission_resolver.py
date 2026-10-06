"""Permission resolution service (AGENTS_17 §2.4).

Resolves the effective permission set for a (user, team) pair. Order of
precedence (mirrors the §2.4 spec):
  1. Organization-level role (admin has all permissions).
  2. Team-level role + role-based permissions.
  3. Direct team-level permission grants (additive).

Non-members have no team permissions. The resolver is the single seam the
route layer checks via ``require_team_permission``; the JWT claim set
(AGENTS_15) carries the org role so an admin always passes.
"""

from __future__ import annotations

import logging

from fany_teams.models import PERMISSIONS, permissions_for_role
from fany_teams.storage import TeamsStore

log = logging.getLogger("fany_teams.permissions")


class PermissionResolver:
    """Resolve effective permissions for a (user, team) pair (AGENTS_17 §2.4)."""

    def __init__(self, store: TeamsStore) -> None:
        self._store = store

    def get_all_permissions(self) -> list[str]:
        """Return the closed permission vocabulary (admin gets all)."""
        return list(PERMISSIONS)

    def get_user_permissions(
        self,
        *,
        user_id: str,
        team_id: str | None = None,
        org_role: str | None = None,
    ) -> list[str]:
        """Resolve the effective permission set for a (user, team) pair.

        ``org_role`` is the role the JWT/headers carry (``admin`` /
        ``analyst``); an admin short-circuits to the full set. Without a team
        context, returns the org-level set (admin: all, otherwise nothing —
        the AGENTS_15 permission vocabulary lives on the JWT).
        """
        if org_role == "admin":
            return list(PERMISSIONS)

        if team_id is None:
            # Non-admin without a team context has no team permissions; the
            # org-level permissions live on the JWT (AGENTS_15 owns them).
            return []

        membership = self._store.get_membership(team_id=team_id, user_id=user_id)
        if membership is None:
            return []

        role_perms = permissions_for_role(membership.role)
        team_grants = set(self._store.list_team_permission_grants(team_id))
        return sorted(role_perms | team_grants)

    def check_permission(
        self,
        *,
        user_id: str,
        permission: str,
        team_id: str | None = None,
        org_role: str | None = None,
    ) -> bool:
        perms = self.get_user_permissions(user_id=user_id, team_id=team_id, org_role=org_role)
        return permission in perms


__all__ = ["PermissionResolver"]
