"""fany-teams: teams service (AGENTS_17).

Team management with sub-organizations, team leads, granular permissions, and
deal assignment. Hermetic by default: in-memory teams store when no live
postgres is configured (mirrors AGENTS_08/13/14/15/16).

Public surface:
    create_app              — FastAPI app (``/teams/*``).
    TeamsSettings           — env-driven teams service settings.
    TeamsStore              — teams persistence protocol.
    InMemoryTeamsStore      — hermetic tests + dev backend (seeds permissions).
    PostgresTeamsStore      — production backend (lazy; schema in
                                ``infra/init/teams_schema.sql``).
    TeamService             — team CRUD + deal assignment.
    MembershipService       — add / change role / remove / list members.
    PermissionResolver      — effective permission resolution (§2.4).
    TeamsPrincipal          — principal resolved from BFF-stamped headers.
    require_team_permission — RBAC dependency (checks the path team's perms).
    require_admin           — admin-only dependency.
    PERMISSIONS             — closed permission vocabulary.
    ROLE_PERMISSIONS        — role -> permission matrix.
"""

from __future__ import annotations

from fany_teams.api import create_app
from fany_teams.auth import (
    TeamsPrincipal,
    require_admin,
    require_org_membership,
    require_principal,
    require_team_permission,
)
from fany_teams.models import (
    PERMISSIONS,
    AddMemberRequest,
    AssignDealsRequest,
    AssignDealsResponse,
    CreateTeamRequest,
    CreateTeamResponse,
    DealSummary,
    Member,
    MemberListItem,
    MemberListResponse,
    MemberRole,
    Permission,
    Team,
    TeamDealListResponse,
    TeamDetailResponse,
    TeamListItem,
    TeamListResponse,
    TeamPermissionGrant,
    UpdateMemberRoleRequest,
    UpdateTeamRequest,
)
from fany_teams.models.permission import ROLE_PERMISSIONS, permissions_for_role
from fany_teams.services import MembershipService, PermissionResolver, TeamService
from fany_teams.services.team_service import TeamError
from fany_teams.settings import TeamsSettings
from fany_teams.storage import (
    InMemoryTeamsStore,
    PostgresTeamsStore,
    TeamsStore,
    build_store,
)

__all__ = [
    "AddMemberRequest",
    "AssignDealsRequest",
    "AssignDealsResponse",
    "CreateTeamRequest",
    "CreateTeamResponse",
    "DealSummary",
    "InMemoryTeamsStore",
    "Member",
    "MemberListItem",
    "MemberListResponse",
    "MemberRole",
    "PERMISSIONS",
    "Permission",
    "PermissionResolver",
    "PostgresTeamsStore",
    "ROLE_PERMISSIONS",
    "TeamsPrincipal",
    "TeamsSettings",
    "TeamsStore",
    "Team",
    "TeamDealListResponse",
    "TeamDetailResponse",
    "TeamError",
    "TeamListItem",
    "TeamListResponse",
    "TeamPermissionGrant",
    "TeamService",
    "MembershipService",
    "UpdateMemberRoleRequest",
    "UpdateTeamRequest",
    "build_store",
    "create_app",
    "permissions_for_role",
    "require_admin",
    "require_org_membership",
    "require_principal",
    "require_team_permission",
]
