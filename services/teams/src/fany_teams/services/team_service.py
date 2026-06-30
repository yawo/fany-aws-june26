"""Team service (AGENTS_17 §2.6).

High-level orchestration tying the teams store + permission resolver together
so the route layer is thin. The route handlers translate ``TeamError`` -> HTTP
statuses; everything else is a service-layer concern.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fany_teams.models import (
    Team,
    TeamDetailResponse,
    TeamListItem,
    TeamListResponse,
)
from fany_teams.services.errors import TeamError

if TYPE_CHECKING:
    from fany_teams.services.membership_service import MembershipService
from fany_teams.services.permission_resolver import PermissionResolver
from fany_teams.storage import TeamsStore

log = logging.getLogger("fany_teams.team")


class TeamService:
    """Team CRUD + listing (AGENTS_17 §2.3 + §2.6)."""

    def __init__(
        self,
        store: TeamsStore,
        *,
        memberships: MembershipService,
        resolver: PermissionResolver,
    ) -> None:
        self._store = store
        self._memberships = memberships
        self._resolver = resolver

    @property
    def store(self) -> TeamsStore:
        return self._store

    @property
    def memberships(self) -> MembershipService:
        return self._memberships

    @property
    def resolver(self) -> PermissionResolver:
        return self._resolver

    # --------------------------------------------------------------- teams

    def create_team(
        self,
        *,
        organization_id: str,
        name: str,
        description: str | None,
        creator_user_id: str,
    ) -> Team:
        team = self._store.create_team(
            organization_id=organization_id,
            name=name,
            description=description,
        )
        # The creator becomes the team lead so the team is usable immediately
        # (AGENTS_17 §2.6: a lead can add members + assign deals).
        self._memberships.add_member(
            team_id=team.id,
            user_id=creator_user_id,
            role="lead",
        )
        return team

    def get_team(self, team_id: str) -> Team:
        team = self._store.get_team(team_id)
        if team is None:
            raise TeamError(f"team {team_id!r} not found", status=404)
        return team

    def update_team(
        self,
        team_id: str,
        *,
        name: str,
        description: str | None,
    ) -> Team:
        try:
            return self._store.update_team(team_id, name=name, description=description)
        except KeyError as exc:
            raise TeamError(str(exc), status=404) from exc
        except ValueError as exc:
            raise TeamError(str(exc), status=409) from exc

    def delete_team(self, team_id: str) -> bool:
        if not self._store.delete_team(team_id):
            raise TeamError(f"team {team_id!r} not found", status=404)
        return True

    def list_teams(
        self,
        *,
        organization_id: str,
        user_id: str,
        org_role: str | None,
    ) -> TeamListResponse:
        # Admins see every team in the org; analysts see only their teams
        # (AGENTS_17 §2.3 success criteria: non-members cannot access team
        # resources; the list endpoint is scoped to membership for non-admins).
        if org_role == "admin":
            teams = self._store.list_teams(organization_id=organization_id)
        else:
            teams = self._store.list_teams_for_user(user_id=user_id)
            teams = [t for t in teams if t.organization_id == organization_id]
        items: list[TeamListItem] = []
        for t in teams:
            items.append(
                TeamListItem(
                    id=t.id,
                    name=t.name,
                    description=t.description,
                    member_count=self._store.member_count(t.id),
                    deal_count=self._store.deal_count(t.id),
                    my_role=self._role_for(t.id, user_id, org_role),
                )
            )
        return TeamListResponse(teams=items)

    def get_team_detail(
        self,
        *,
        team_id: str,
        user_id: str,
        org_role: str | None,
    ) -> TeamDetailResponse:
        team = self.get_team(team_id)
        members = self._memberships.list_members(team_id)
        my_role = self._role_for(team_id, user_id, org_role)
        my_perms = self._resolver.get_user_permissions(
            user_id=user_id, team_id=team_id, org_role=org_role
        )
        return TeamDetailResponse(
            id=team.id,
            name=team.name,
            description=team.description,
            organization_id=team.organization_id,
            created_at=team.created_at,
            members=members,
            deal_count=self._store.deal_count(team_id),
            my_role=my_role,
            my_permissions=my_perms,
        )

    # ----------------------------------------------------------- deals

    def assign_deals(self, *, team_id: str, deal_ids: list[str]) -> int:
        self.get_team(team_id)
        return self._store.assign_deals(team_id=team_id, deal_ids=deal_ids)

    def unassign_deal(self, *, team_id: str, deal_id: str) -> bool:
        self.get_team(team_id)
        if not self._store.unassign_deal(team_id=team_id, deal_id=deal_id):
            raise TeamError(f"deal {deal_id!r} is not assigned to team {team_id!r}", status=404)
        return True

    def list_team_deals(self, team_id: str) -> list[str]:
        self.get_team(team_id)
        return self._store.list_team_deals(team_id)

    def _role_for(
        self,
        team_id: str,
        user_id: str,
        org_role: str | None,
    ) -> str | None:
        if org_role == "admin":
            return "admin"
        membership = self._store.get_membership(team_id=team_id, user_id=user_id)
        return membership.role if membership is not None else None

    def _team_for_org(self, team_id: str, organization_id: str) -> Any:
        team = self._store.get_team(team_id)
        if team is None or team.organization_id != organization_id:
            raise TeamError(f"team {team_id!r} not found", status=404)
        return team


__all__ = ["TeamError", "TeamService"]
