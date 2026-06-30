"""Team models (AGENTS_17 §2.2 + §2.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from fany_teams.models.member import Member

#: Team lifecycle roles a member can hold inside a team.
MemberRole = str  # "member" | "lead" (admin is org-scoped, resolved elsewhere)


class Team(BaseModel):
    """One row from the ``teams`` table (AGENTS_17 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    name: str
    description: str | None = None
    created_at: str
    updated_at: str


class CreateTeamRequest(BaseModel):
    """Body of ``POST /teams`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None


class CreateTeamResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str


class UpdateTeamRequest(BaseModel):
    """Body of ``PUT /teams/{id}`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None


class TeamListItem(BaseModel):
    """One row of ``GET /teams`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    description: str | None = None
    member_count: int
    deal_count: int
    my_role: str | None = None


class TeamListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teams: list[TeamListItem]


class DealSummary(BaseModel):
    """One row of ``GET /teams/{id}/deals`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="allow")

    id: str
    company_name: str | None = None
    status: str | None = None
    created_at: str | None = None
    assigned_by: dict[str, Any] | None = None
    analysis_count: int = 0


class TeamDealListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deals: list[DealSummary]


class TeamDetailResponse(BaseModel):
    """Body of ``GET /teams/{id}`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    description: str | None = None
    organization_id: ULID
    created_at: str
    members: list[Member]
    deal_count: int
    my_role: str | None = None
    my_permissions: list[str] = Field(default_factory=list)


class AssignDealsRequest(BaseModel):
    """Body of ``POST /teams/{id}/deals`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    deal_ids: list[str] = Field(min_length=1)


class AssignDealsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_count: int


class TeamPermissionGrant(BaseModel):
    """Body of ``POST /teams/{id}/permissions`` (admin grant)."""

    model_config = ConfigDict(extra="forbid")

    permission: str = Field(min_length=1)


# ``TeamDetailResponse`` references ``Member`` (defined in ``member.py``) via a
# string forward ref + ``TYPE_CHECKING`` import above, so this module does not
# import ``member`` at runtime (avoids the circular ``member`` -> ``team`` edge).
# Pydantic needs the real class at model_rebuild time, so resolve it here once
# both modules are importable.
from fany_teams.models.member import Member  # noqa: E402

TeamDetailResponse.model_rebuild()


__all__ = [
    "AssignDealsRequest",
    "AssignDealsResponse",
    "CreateTeamRequest",
    "CreateTeamResponse",
    "DealSummary",
    "MemberRole",
    "Team",
    "TeamDealListResponse",
    "TeamDetailResponse",
    "TeamListItem",
    "TeamListResponse",
    "TeamPermissionGrant",
    "UpdateTeamRequest",
]
