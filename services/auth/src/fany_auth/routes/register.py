"""Self-registration route (AGENTS_15 §2.1, optional).

Self-registration is off by default (the admin service invites users). When
``AUTH_ALLOW_SELF_REGISTER=1`` is set, ``POST /auth/register`` creates a
pending email user and issues a session so the caller can complete their
profile. The route is registered unconditionally so the contract is stable;
it 403s when self-registration is disabled.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from fany_auth.models.user import UserCreate, UserUpdate
from fany_auth.services import AuthService
from fany_auth.services.password_service import validate_strength


class RegisterRequest(BaseModel):
    """``POST /auth/register`` body (self-registration)."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    name: str
    password: str = Field(min_length=8)


class VerifyEmailRequest(BaseModel):
    """``POST /auth/verify-email`` body."""

    model_config = ConfigDict(extra="forbid")

    token: str


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-register"])

    @router.post("/register")
    async def register(body: RegisterRequest, request: Request) -> dict[str, Any]:
        allowed = getattr(request.app.state, "allow_self_register", False)
        if not allowed:
            raise HTTPException(status_code=403, detail="self-registration is disabled")
        # S3: password strength validation before user creation
        try:
            validate_strength(body.password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            user = service.store.create_user(
                UserCreate(
                    email=body.email,
                    name=body.name,
                    role="analyst",
                    organization_id=None,
                    auth_provider="email",
                    password=body.password,
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        # S5: set user to pending_verification and generate email verification token
        service.store.update_user(user.id, UserUpdate(status="pending_verification"))
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        expires_at = (datetime.now(UTC) + timedelta(hours=24)).isoformat()
        service.store.create_email_verification(
            user_id=user.id, token_hash=token_hash, expires_at=expires_at
        )
        pair = service._issue_tokens(user)
        result: dict[str, Any] = {
            "access_token": pair.access_token,
            "refresh_token": pair.refresh_token,
            "token_type": pair.token_type,
            "expires_in": pair.expires_in,
            "user": pair.user.model_dump(mode="json") if pair.user else None,
        }
        # S5: in dev mode, return the token for testing
        if os.environ.get("FANY_ENV", "production") == "dev":
            result["verification_token"] = token
        return result

    @router.post("/verify-email")
    async def verify_email(body: VerifyEmailRequest) -> dict[str, Any]:
        """Consume an email verification token and activate the user (S5)."""
        token_hash = hashlib.sha256(body.token.encode()).hexdigest()
        user_id = service.store.consume_email_verification(token_hash)
        if user_id is None:
            raise HTTPException(status_code=400, detail="invalid or expired verification token")
        service.store.update_user(user_id, UserUpdate(status="active"))
        return {"verified": True}

    return router


__all__ = ["build_router"]
