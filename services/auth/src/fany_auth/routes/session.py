"""Session-management routes (AGENTS_15 §2.3).

``POST /auth/login``     — email + password -> access/refresh tokens + user.
``POST /auth/logout``    — revoke the refresh session (auth required).
``POST /auth/refresh``   — exchange a refresh token for a fresh pair.
``GET  /auth/me``        — the principal's claims + permissions (auth required).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user
from fany_auth.middleware.rate_limit import rate_limit
from fany_auth.models.session import (
    LoginRequest,
    RefreshRequest,
    RefreshResponse,
)
from fany_auth.services import AuthService
from fany_auth.services.auth_service import AuthError, MfaRequiredError


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-session"])

    @router.post("/login", dependencies=[Depends(rate_limit)])
    async def login(
        body: LoginRequest,
        request: Request,
    ) -> dict[str, Any]:
        user_agent = request.headers.get("user-agent")
        ip = request.client.host if request.client else None
        try:
            pair = service.login(
                email=str(body.email),
                password=body.password,
                user_agent=user_agent,
                ip_address=ip,
            )
        except MfaRequiredError as exc:
            # AGENTS_16 §2.5: login succeeded but the account has MFA enabled;
            # the SPA prompts for the TOTP code and POSTs /auth/login/mfa.
            return {"mfa_required": True, "user_id": exc.user_id}
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return _pair_to_dict(pair)

    @router.post("/refresh", response_model=RefreshResponse, dependencies=[Depends(rate_limit)])
    async def refresh(body: RefreshRequest) -> dict[str, Any]:
        try:
            pair = service.refresh(body.refresh_token)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return _pair_to_dict(pair, include_user=False)

    @router.post("/logout")
    async def logout(
        body: RefreshRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, bool]:
        service.logout(access_user_id=user.user_id, refresh_token=body.refresh_token)
        return {"success": True}

    @router.get("/me")
    async def me(
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, Any]:
        return {
            "id": user.user_id,
            "email": user.email,
            "name": _name_for(service, user.user_id),
            "role": user.role,
            "organization_id": user.org_id,
            "organization_name": _org_name_for(service, user.user_id),
            "permissions": user.permissions,
        }

    return router


def _name_for(service: AuthService, user_id: str) -> str | None:
    user = service.store.get_user(user_id)
    return user.name if user else None


def _org_name_for(service: AuthService, user_id: str) -> str | None:
    user = service.store.get_user(user_id)
    return user.organization_name if user else None


def _pair_to_dict(pair: Any, *, include_user: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "access_token": pair.access_token,
        "refresh_token": pair.refresh_token,
        "token_type": pair.token_type,
        "expires_in": pair.expires_in,
    }
    if include_user and pair.user is not None:
        out["user"] = pair.user.model_dump(mode="json")
    return out


__all__ = ["build_router"]
