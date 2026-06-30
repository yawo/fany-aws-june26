"""Pydantic models for the users table (AGENTS_14 §2.2)."""

from __future__ import annotations

from typing import Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["analyst", "admin"]
UserStatus = Literal["active", "inactive", "pending"]
AuthProvider = Literal["email", "google", "sso"]


class User(BaseModel):
    """One row from the ``users`` table (PLAN_ADDITION_1 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    email: EmailStr
    name: str | None = None
    role: Role = "analyst"
    organization_id: ULID | None = None
    organization_name: str | None = None
    auth_provider: AuthProvider = "email"
    status: UserStatus = "pending"
    last_login_at: str | None = None
    created_at: str


class InviteUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    name: str
    role: Role = "analyst"
    organization_id: ULID


class InviteUserResponse(BaseModel):
    id: ULID
    invite_sent: bool = True
    invite_expires_at: str


class UpdateRoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role


class UpdateStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "inactive"]


class ResetPasswordResponse(BaseModel):
    reset_sent: bool = True
    reset_expires_at: str


class BulkDeactivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_ids: list[ULID] = Field(default_factory=list)


class BulkDeactivateResponse(BaseModel):
    deactivated_count: int


class UserListResponse(BaseModel):
    users: list[User]
    total: int
    page: int
    limit: int


__all__ = [
    "AuthProvider",
    "BulkDeactivateRequest",
    "BulkDeactivateResponse",
    "InviteUserRequest",
    "InviteUserResponse",
    "ResetPasswordResponse",
    "Role",
    "UpdateRoleRequest",
    "UpdateStatusRequest",
    "User",
    "UserListResponse",
    "UserStatus",
]
