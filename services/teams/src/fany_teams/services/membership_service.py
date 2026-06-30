"""Team membership service (AGENTS_17 §2.3 + §2.6).

Wraps the store with the membership lifecycle: add / change role / remove /
list. The route layer enforces RBAC (``require_team_permission``); this
service is the thin orchestration layer (mirrors the AGENTS_14/15 service
pattern).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fany_teams.models import (
    Member,
    MemberListItem,
    MemberListResponse,
    MemberRole,
)
from fany_teams.services.errors import TeamError
from fany_teams.storage import TeamsStore

log = logging.getLogger("fany_teams.membership")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class MembershipService:
    """Team membership lifecycle (AGENTS_17 §2.3)."""

    def __init__(self, store: TeamsStore) -> None:
        self._store = store

    @property
    def store(self) -> TeamsStore:
        return self._store

    def add_member(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole = "member",
    ) -> Member:
        try:
            return self._store.add_member(team_id=team_id, user_id=user_id, role=role)
        except KeyError as exc:
            raise TeamError(str(exc), status=404) from exc
        except ValueError as exc:
            raise TeamError(str(exc), status=409) from exc

    def update_member_role(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole,
    ) -> Member:
        try:
            return self._store.update_member_role(team_id=team_id, user_id=user_id, role=role)
        except KeyError as exc:
            raise TeamError(str(exc), status=404) from exc

    def remove_member(self, *, team_id: str, user_id: str) -> bool:
        if not self._store.remove_member(team_id=team_id, user_id=user_id):
            raise TeamError(f"user {user_id!r} is not a member of team {team_id!r}", status=404)
        return True

    def list_members(self, team_id: str) -> list[Member]:
        return self._store.list_members(team_id)

    def list_members_response(self, team_id: str) -> MemberListResponse:
        members = self._store.list_members(team_id)
        items: list[MemberListItem] = []
        for m in members:
            items.append(
                MemberListItem(
                    user_id=m.user_id,
                    name=m.name,
                    email=m.email,
                    role=m.role,
                    joined_at=m.joined_at,
                    last_active_at=None,
                )
            )
        return MemberListResponse(members=items, total=len(items))


__all__ = ["MembershipService", "_now"]
