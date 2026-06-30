"""Teams store protocol (AGENTS_17 §2.2 + §2.4).

The store owns the ``teams``, ``team_members``, ``permissions``,
``role_permissions``, ``team_permissions`` tables and the
``deals.team_id`` link. The ``organizations`` table is owned by the admin
service (AGENTS_14); the ``users`` table is owned by the auth service
(AGENTS_15). The teams store reads user + org ids through the membership +
team rows it owns (mirrors the AGENTS_16 billing store posture: hermetic
in-memory seeds so the service is usable without a live auth/admin service).

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16). The postgres backend is constructed lazily so
the service boots without the container; schema lives in
``infra/init/teams_schema.sql``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from fany_teams.models import (
    Member,
    MemberRole,
    Permission,
    Team,
)


@runtime_checkable
class TeamsStore(Protocol):
    """Persistence for teams, memberships, permissions, and deal assignment."""

    # --- teams -----------------------------------------------------------
    def create_team(
        self,
        *,
        organization_id: str,
        name: str,
        description: str | None,
    ) -> Team: ...

    def get_team(self, team_id: str) -> Team | None: ...

    def list_teams(self, *, organization_id: str) -> list[Team]: ...

    def list_teams_for_user(self, *, user_id: str) -> list[Team]: ...

    def update_team(
        self,
        team_id: str,
        *,
        name: str,
        description: str | None,
    ) -> Team: ...

    def delete_team(self, team_id: str) -> bool: ...

    def team_count(self) -> int: ...

    # --- memberships -----------------------------------------------------
    def get_membership(self, *, team_id: str, user_id: str) -> Member | None: ...

    def list_members(self, team_id: str) -> list[Member]: ...

    def add_member(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole,
    ) -> Member: ...

    def update_member_role(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole,
    ) -> Member: ...

    def remove_member(self, *, team_id: str, user_id: str) -> bool: ...

    def member_count(self, team_id: str) -> int: ...

    def set_last_active(self, *, team_id: str, user_id: str, at: str) -> None: ...

    # --- permissions -----------------------------------------------------
    def list_permissions(self) -> list[Permission]: ...

    def get_permission(self, name: str) -> Permission | None: ...

    def list_role_permissions(self, role: str) -> list[str]: ...

    def list_team_permission_grants(self, team_id: str) -> list[str]: ...

    def grant_team_permission(self, *, team_id: str, permission: str) -> bool: ...

    def revoke_team_permission(self, *, team_id: str, permission: str) -> bool: ...

    # --- deal assignment -------------------------------------------------
    def assign_deals(self, *, team_id: str, deal_ids: list[str]) -> int: ...

    def unassign_deal(self, *, team_id: str, deal_id: str) -> bool: ...

    def list_team_deals(self, team_id: str) -> list[str]: ...

    def team_for_deal(self, deal_id: str) -> str | None: ...

    def deal_count(self, team_id: str) -> int: ...

    def close(self) -> None: ...


__all__ = ["MemberRole", "TeamsStore"]
