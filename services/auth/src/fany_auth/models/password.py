"""Password-management request models (AGENTS_15 §2.3)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ForgotPasswordRequest(BaseModel):
    """``POST /auth/forgot-password`` body."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """``POST /auth/reset-password`` body."""

    model_config = ConfigDict(extra="forbid")

    token: str
    new_password: str = Field(min_length=8)


class ChangePasswordRequest(BaseModel):
    """``POST /auth/change-password`` body (auth required)."""

    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str = Field(min_length=8)


__all__ = [
    "ChangePasswordRequest",
    "ForgotPasswordRequest",
    "ResetPasswordRequest",
]
