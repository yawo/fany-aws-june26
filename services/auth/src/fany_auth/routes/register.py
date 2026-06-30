"""Self-registration route (AGENTS_15 §2.1, optional).

Self-registration is off by default (the admin service invites users). When
``AUTH_ALLOW_SELF_REGISTER=1`` is set, ``POST /auth/register`` creates a
pending email user and issues a session so the caller can complete their
profile. The route is registered unconditionally so the contract is stable;
it 403s when self-registration is disabled.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from fany_auth.models.user import UserCreate
from fany_auth.services import AuthService


class RegisterRequest(BaseModel):
    """``POST /auth/register`` body (self-registration)."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    name: str
    password: str = Field(min_length=8)


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-register"])

    @router.post("/register")
    async def register(body: RegisterRequest, request: Request) -> dict[str, Any]:
        allowed = getattr(request.app.state, "allow_self_register", False)
        if not allowed:
            raise HTTPException(status_code=403, detail="self-registration is disabled")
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
        pair = service._issue_tokens(user)
        return {
            "access_token": pair.access_token,
            "refresh_token": pair.refresh_token,
            "token_type": pair.token_type,
            "expires_in": pair.expires_in,
            "user": pair.user.model_dump(mode="json") if pair.user else None,
        }

    return router


__all__ = ["build_router"]
