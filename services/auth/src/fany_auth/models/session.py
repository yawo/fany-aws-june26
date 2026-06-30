"""Session/login response models (AGENTS_15 §2.3)."""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, EmailStr


class UserPublic(BaseModel):
    """The user sub-shape returned on login + ``GET /auth/me``.

    Never includes ``password_hash`` or ``provider_id`` (those stay
    server-side; AGENTS_15 §2.3).
    """

    model_config = ConfigDict(extra="forbid")

    id: ULID
    email: EmailStr
    name: str | None = None
    role: str
    organization_id: ULID | None = None
    organization_name: str | None = None


class TokenPair(BaseModel):
    """The token envelope returned on login/refresh/Google callback."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900
    user: UserPublic | None = None
    is_new_user: bool = False


class LoginRequest(BaseModel):
    """``POST /auth/login`` body."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    """Response shape alias for login (carries the user sub-shape)."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900
    user: UserPublic


class RefreshRequest(BaseModel):
    """``POST /auth/refresh`` body."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str


class RefreshResponse(BaseModel):
    """``POST /auth/refresh`` response (no user sub-shape)."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900


__all__ = [
    "LoginRequest",
    "LoginResponse",
    "RefreshRequest",
    "RefreshResponse",
    "TokenPair",
    "UserPublic",
]
