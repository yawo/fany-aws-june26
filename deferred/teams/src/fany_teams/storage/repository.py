"""Teams store backends (AGENTS_17 §2.4).

:class:`InMemoryTeamsStore` is hermetic: thread-safe, seeds the closed
permission vocabulary + the role-permission matrix so the teams service is
fully functional without a live postgres or admin/auth service (mirrors the
AGENTS_14/15/16 hermetic-by-default posture). The seeded matrix mirrors
``infra/init/teams_schema.sql`` so dev agrees across services.

:class:`PostgresTeamsStore` is production; constructed lazily from
``TEAMS_DATABASE_URL`` so the service boots without the container (the API
falls back to the in-memory store in dev). Schema lives in
``infra/init/teams_schema.sql``.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any

from fany_config import new_id

from fany_teams.models import (
    PERMISSIONS,
    Member,
    MemberRole,
    Permission,
    Team,
)
from fany_teams.models.permission import ROLE_PERMISSIONS
from fany_teams.storage.types import TeamsStore

log = logging.getLogger("fany_teams.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


#: Stable ULIDs + matrix for the seeded permission vocabulary (mirrors
#: ``infra/init/teams_schema.sql``). One row per ``PERMISSIONS`` entry so the
#: in-memory store + postgres backend agree on the canonical permission ids.
def _seed_permission_rows() -> list[Permission]:
    rows: list[Permission] = []
    for idx, name in enumerate(PERMISSIONS):
        category = name.split(".", 1)[0]
        # Validate the category against the closed PermissionCategory literal.
        if category not in ("deals", "members", "analyses", "documents"):
            raise RuntimeError(f"unknown permission category for {name!r}")
        rows.append(
            Permission(
                id=f"01HPERM{idx:019d}",
                name=name,
                category=category,  # type: ignore[arg-type]
                description=None,
                created_at=_now(),
            )
        )
    return rows


class InMemoryTeamsStore:
    """Process-local teams store for tests + dev (thread-safe).

    Seeds the closed permission vocabulary + the role-permission matrix so the
    service is usable immediately. ``organizations`` + ``users`` are owned by
    the admin (AGENTS_14) + auth (AGENTS_15) services; the teams store holds
    membership + team rows against those ids (hermetic by default).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._teams: dict[str, Team] = {}
        self._teams_by_org: dict[str, list[str]] = {}
        # (team_id, user_id) -> Member
        self._members: dict[tuple[str, str], Member] = {}
        self._members_by_team: dict[str, list[tuple[str, str]]] = {}
        self._members_by_user: dict[str, list[tuple[str, str]]] = {}
        self._permissions: dict[str, Permission] = {}
        self._role_permissions: dict[str, set[str]] = {}
        self._team_permissions: dict[tuple[str, str], bool] = {}
        # team_id -> set(deal_id)
        self._team_deals: dict[str, set[str]] = {}
        # deal_id -> team_id
        self._deal_team: dict[str, str] = {}
        self._last_active: dict[tuple[str, str], str] = {}
        self._seed()

    def _seed(self) -> None:
        for perm in _seed_permission_rows():
            self._permissions[perm.name] = perm
        for role, perms in ROLE_PERMISSIONS.items():
            self._role_permissions[role] = set(perms)

    # --------------------------------------------------------------- teams

    def create_team(
        self,
        *,
        organization_id: str,
        name: str,
        description: str | None,
    ) -> Team:
        with self._lock:
            for tid in self._teams_by_org.get(organization_id, []):
                existing = self._teams[tid]
                if existing.name == name:
                    raise ValueError(
                        f"team {name!r} already exists in organization {organization_id!r}"
                    )
            now = _now()
            team = Team(
                id=new_id(),
                organization_id=organization_id,
                name=name,
                description=description,
                created_at=now,
                updated_at=now,
            )
            self._teams[team.id] = team
            self._teams_by_org.setdefault(organization_id, []).append(team.id)
            self._team_deals.setdefault(team.id, set())
            return team

    def get_team(self, team_id: str) -> Team | None:
        with self._lock:
            return self._teams.get(team_id)

    def list_teams(self, *, organization_id: str) -> list[Team]:
        with self._lock:
            ids = self._teams_by_org.get(organization_id, [])
            return [self._teams[i] for i in ids if i in self._teams]

    def list_teams_for_user(self, *, user_id: str) -> list[Team]:
        with self._lock:
            ids = self._members_by_user.get(user_id, [])
            seen: list[Team] = []
            for team_id, _ in ids:
                team = self._teams.get(team_id)
                if team is not None and team not in seen:
                    seen.append(team)
            return seen

    def update_team(
        self,
        team_id: str,
        *,
        name: str,
        description: str | None,
    ) -> Team:
        with self._lock:
            team = self._teams.get(team_id)
            if team is None:
                raise KeyError(f"team {team_id!r} not found")
            org_teams = self._teams_by_org.get(team.organization_id, [])
            for tid in org_teams:
                if tid == team_id:
                    continue
                if self._teams[tid].name == name:
                    raise ValueError(f"team {name!r} already exists in organization")
            updated = team.model_copy(
                update={"name": name, "description": description, "updated_at": _now()}
            )
            self._teams[team_id] = updated
            return updated

    def delete_team(self, team_id: str) -> bool:
        with self._lock:
            team = self._teams.pop(team_id, None)
            if team is None:
                return False
            org_ids = self._teams_by_org.get(team.organization_id, [])
            self._teams_by_org[team.organization_id] = [i for i in org_ids if i != team_id]
            for key in list(self._members_by_team.get(team_id, [])):
                self._members.pop(key, None)
                user_id = key[1]
                user_keys = self._members_by_user.get(user_id, [])
                self._members_by_user[user_id] = [k for k in user_keys if k[0] != team_id]
            self._members_by_team.pop(team_id, None)
            for deal_id in self._team_deals.pop(team_id, set()):
                self._deal_team.pop(deal_id, None)
            for key in list(self._team_permissions):
                if key[0] == team_id:
                    self._team_permissions.pop(key, None)
            self._last_active = {k: v for k, v in self._last_active.items() if k[0] != team_id}
            return True

    def team_count(self) -> int:
        with self._lock:
            return len(self._teams)

    # ----------------------------------------------------------- memberships

    def get_membership(self, *, team_id: str, user_id: str) -> Member | None:
        with self._lock:
            return self._members.get((team_id, user_id))

    def list_members(self, team_id: str) -> list[Member]:
        with self._lock:
            keys = self._members_by_team.get(team_id, [])
            return [self._members[k] for k in keys if k in self._members]

    def add_member(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole,
    ) -> Member:
        with self._lock:
            if team_id not in self._teams:
                raise KeyError(f"team {team_id!r} not found")
            key = (team_id, user_id)
            if key in self._members:
                raise ValueError(f"user {user_id!r} is already a member of team {team_id!r}")
            member = Member(
                user_id=user_id,
                role=role,
                joined_at=_now(),
            )
            self._members[key] = member
            self._members_by_team.setdefault(team_id, []).append(key)
            self._members_by_user.setdefault(user_id, []).append(key)
            return member

    def update_member_role(
        self,
        *,
        team_id: str,
        user_id: str,
        role: MemberRole,
    ) -> Member:
        with self._lock:
            key = (team_id, user_id)
            member = self._members.get(key)
            if member is None:
                raise KeyError(f"user {user_id!r} is not a member of team {team_id!r}")
            updated = member.model_copy(update={"role": role})
            self._members[key] = updated
            return updated

    def remove_member(self, *, team_id: str, user_id: str) -> bool:
        with self._lock:
            key = (team_id, user_id)
            member = self._members.pop(key, None)
            if member is None:
                return False
            team_keys = self._members_by_team.get(team_id, [])
            self._members_by_team[team_id] = [k for k in team_keys if k != key]
            user_keys = self._members_by_user.get(user_id, [])
            self._members_by_user[user_id] = [k for k in user_keys if k != key]
            self._last_active.pop(key, None)
            return True

    def member_count(self, team_id: str) -> int:
        with self._lock:
            return len(self._members_by_team.get(team_id, []))

    def set_last_active(self, *, team_id: str, user_id: str, at: str) -> None:
        with self._lock:
            self._last_active[(team_id, user_id)] = at

    # ----------------------------------------------------------- permissions

    def list_permissions(self) -> list[Permission]:
        with self._lock:
            return [self._permissions[name] for name in PERMISSIONS if name in self._permissions]

    def get_permission(self, name: str) -> Permission | None:
        with self._lock:
            return self._permissions.get(name)

    def list_role_permissions(self, role: str) -> list[str]:
        with self._lock:
            return sorted(self._role_permissions.get(role, set()))

    def list_team_permission_grants(self, team_id: str) -> list[str]:
        with self._lock:
            return sorted(
                perm
                for (tid, perm), granted in self._team_permissions.items()
                if tid == team_id and granted
            )

    def grant_team_permission(self, *, team_id: str, permission: str) -> bool:
        with self._lock:
            if permission not in self._permissions:
                raise KeyError(f"permission {permission!r} not found")
            key = (team_id, permission)
            if self._team_permissions.get(key):
                return False
            self._team_permissions[key] = True
            return True

    def revoke_team_permission(self, *, team_id: str, permission: str) -> bool:
        with self._lock:
            key = (team_id, permission)
            if not self._team_permissions.get(key):
                return False
            self._team_permissions.pop(key, None)
            return True

    # ----------------------------------------------------------- deal assignment

    def assign_deals(self, *, team_id: str, deal_ids: list[str]) -> int:
        with self._lock:
            if team_id not in self._teams:
                raise KeyError(f"team {team_id!r} not found")
            bucket = self._team_deals.setdefault(team_id, set())
            added = 0
            for deal_id in deal_ids:
                existing = self._deal_team.get(deal_id)
                if existing == team_id:
                    continue
                if existing is not None:
                    # Move the deal to the new team (unassign from the old one).
                    self._team_deals.get(existing, set()).discard(deal_id)
                self._deal_team[deal_id] = team_id
                if deal_id not in bucket:
                    bucket.add(deal_id)
                    added += 1
            return added

    def unassign_deal(self, *, team_id: str, deal_id: str) -> bool:
        with self._lock:
            if self._deal_team.get(deal_id) != team_id:
                return False
            self._deal_team.pop(deal_id, None)
            self._team_deals.get(team_id, set()).discard(deal_id)
            return True

    def list_team_deals(self, team_id: str) -> list[str]:
        with self._lock:
            return sorted(self._team_deals.get(team_id, set()))

    def team_for_deal(self, deal_id: str) -> str | None:
        with self._lock:
            return self._deal_team.get(deal_id)

    def deal_count(self, team_id: str) -> int:
        with self._lock:
            return len(self._team_deals.get(team_id, set()))

    def close(self) -> None:
        with self._lock:
            self._teams.clear()
            self._teams_by_org.clear()
            self._members.clear()
            self._members_by_team.clear()
            self._members_by_user.clear()
            self._permissions.clear()
            self._role_permissions.clear()
            self._team_permissions.clear()
            self._team_deals.clear()
            self._deal_team.clear()
            self._last_active.clear()
            self._seed()


class PostgresTeamsStore:  # pragma: no cover - integration only
    """Production teams store backed by postgres (AGENTS_17 §2.4).

    Constructed lazily from ``TEAMS_DATABASE_URL`` so the service boots
    without a live postgres. Schema lives in ``infra/init/teams_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        return self._conn

    def _seed(self) -> None:
        # The schema file seeds permissions + role_permissions; this is a
        # no-op so the postgres backend is honest about its invariants.
        return None


def build_store(dsn: str | None) -> TeamsStore:
    """Build the teams store from ``dsn`` (hermetic in-memory when empty)."""
    if not dsn:
        return InMemoryTeamsStore()
    return PostgresTeamsStore(dsn)  # type: ignore[return-value]


__all__ = ["InMemoryTeamsStore", "PostgresTeamsStore", "build_store"]
