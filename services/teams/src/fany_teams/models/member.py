"""Team member models (AGENTS_17 §2.3)."""

from __future__ import annotations

from typing import Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict

MemberRole = Literal["member", "lead"]


class Member(BaseModel):
    """One row of ``GET /teams/{id}`` membership (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    user_id: ULID
    name: str | None = None
    email: str | None = None
    role: MemberRole = "member"
    joined_at: str


class MemberListItem(Member):
    """One row of ``GET /teams/{id}/members`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    avatar_url: str | None = None
    last_active_at: str | None = None


class MemberListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    members: list[MemberListItem]
    total: int


class AddMemberRequest(BaseModel):
    """Body of ``POST /teams/{id}/members`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    user_id: ULID
    role: MemberRole = "member"


class AddMemberResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool = True
    joined_at: str


class UpdateMemberRoleRequest(BaseModel):
    """Body of ``PUT /teams/{id}/members/{user_id}`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    role: MemberRole


class AvailableUser(BaseModel):
    """One row of ``GET /teams/{id}/members/available`` (AGENTS_17 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str | None = None
    email: str | None = None
    is_member: bool = False


class AvailableUsersResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    users: list[AvailableUser]


__all__ = [
    "AddMemberRequest",
    "AddMemberResponse",
    "AvailableUser",
    "AvailableUsersResponse",
    "Member",
    "MemberListItem",
    "MemberListResponse",
    "MemberRole",
    "UpdateMemberRoleRequest",
]
