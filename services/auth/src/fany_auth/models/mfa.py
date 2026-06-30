"""MFA models (AGENTS_16 §2.2).

Mirrors the ``user_mfa`` table seeded by ``infra/init/auth_schema.sql``:
the in-memory store (hermetic tests) + postgres backend (production) both
round-trip through this model. ``MfaSetup`` is the response shape returned by
``POST /auth/mfa/enable`` (the secret + QR URL + one-time backup codes).
"""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict


class UserMfa(BaseModel):
    """One row from the ``user_mfa`` table (AGENTS_16 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    user_id: ULID
    mfa_enabled: bool = False
    mfa_secret_encrypted: str | None = None
    backup_codes: list[str] = []  # stored bcrypt-hashed in the store
    verified_at: str | None = None
    created_at: str


class MfaSetup(BaseModel):
    """``POST /auth/mfa/enable`` response (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    secret: str
    qr_code_url: str
    backup_codes: list[str]


class MfaEnableRequest(BaseModel):
    """``POST /auth/mfa/enable`` body (S8: password re-confirmation)."""

    model_config = ConfigDict(extra="forbid")

    password: str


class MfaVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str


class MfaVerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verified: bool
    recovery_codes_remaining: int


class MfaDisableRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str
    code: str


class MfaBackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str


class MfaBackupResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backup_codes: list[str]


class MfaLoginRequest(BaseModel):
    """``POST /auth/login/mfa`` body (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str
    mfa_code: str


__all__ = [
    "MfaBackupRequest",
    "MfaBackupResponse",
    "MfaDisableRequest",
    "MfaEnableRequest",
    "MfaLoginRequest",
    "MfaSetup",
    "MfaVerifyRequest",
    "MfaVerifyResponse",
    "UserMfa",
]
