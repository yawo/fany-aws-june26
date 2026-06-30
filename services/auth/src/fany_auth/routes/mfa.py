"""MFA routes (AGENTS_16 §2.5).

``POST /auth/mfa/enable``        — generate secret + QR + backup codes.
``POST /auth/mfa/verify``         — verify a TOTP code; enable on first success.
``POST /auth/mfa/disable``        — disable MFA (password + code).
``POST /auth/mfa/backup-codes``   — regenerate backup codes.
``POST /auth/login/mfa``          — complete login with the second factor.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user
from fany_auth.middleware.rate_limit import rate_limit
from fany_auth.models.mfa import (
    MfaBackupRequest,
    MfaBackupResponse,
    MfaDisableRequest,
    MfaEnableRequest,
    MfaLoginRequest,
    MfaVerifyRequest,
    MfaVerifyResponse,
)
from fany_auth.services import AuthService
from fany_auth.services.auth_service import AuthError, MfaRequiredError


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-mfa"])

    @router.post("/mfa/enable")
    async def enable_mfa(
        body: MfaEnableRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, Any]:
        try:
            setup = service.enable_mfa(user_id=user.user_id, password=body.password)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return setup.model_dump(mode="json")

    @router.post("/mfa/verify", response_model=MfaVerifyResponse, dependencies=[Depends(rate_limit)])
    async def verify_mfa(
        body: MfaVerifyRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, Any]:
        try:
            result = service.verify_mfa(user_id=user.user_id, code=body.code)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return result.model_dump(mode="json")

    @router.post("/mfa/disable")
    async def disable_mfa(
        body: MfaDisableRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, bool]:
        try:
            service.disable_mfa(user_id=user.user_id, password=body.password, code=body.code)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    @router.post("/mfa/backup-codes", response_model=MfaBackupResponse)
    async def backup_codes(
        body: MfaBackupRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, Any]:
        try:
            codes = service.regenerate_backup_codes(user_id=user.user_id, password=body.password)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"backup_codes": codes}

    @router.post("/login/mfa", dependencies=[Depends(rate_limit)])
    async def login_with_mfa(body: MfaLoginRequest) -> dict[str, Any]:
        try:
            pair = service.login_with_mfa(
                email=body.email,
                password=body.password,
                mfa_code=body.mfa_code,
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        except MfaRequiredError as exc:
            return {"mfa_required": True, "user_id": exc.user_id}
        out: dict[str, Any] = {
            "access_token": pair.access_token,
            "refresh_token": pair.refresh_token,
            "token_type": pair.token_type,
            "expires_in": pair.expires_in,
        }
        if pair.user is not None:
            out["user"] = pair.user.model_dump(mode="json")
        return out

    return router


__all__ = ["build_router"]
