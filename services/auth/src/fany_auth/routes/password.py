"""Password-management routes (AGENTS_15 §2.3).

``POST /auth/forgot-password`` — create a reset token (constant response).
``POST /auth/reset-password``   — consume the token + set a new password.
``POST /auth/change-password`` — auth-required: verify current, set new.
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user
from fany_auth.middleware.rate_limit import rate_limit
from fany_auth.models.password import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from fany_auth.services import AuthService
from fany_auth.services.auth_service import AuthError


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-password"])

    @router.post("/forgot-password", dependencies=[Depends(rate_limit)])
    async def forgot_password(body: ForgotPasswordRequest) -> dict[str, Any]:
        token = service.forgot_password(str(body.email))
        resp: dict[str, Any] = {"reset_sent": True}
        if os.environ.get("FANY_ENV", "production") == "dev":
            resp["_dev_reset_token"] = token
        return resp

    @router.post("/reset-password", dependencies=[Depends(rate_limit)])
    async def reset_password(body: ResetPasswordRequest) -> dict[str, bool]:
        try:
            service.reset_password(body.token, body.new_password)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    @router.post("/change-password")
    async def change_password(
        body: ChangePasswordRequest,
        user: Annotated[CurrentUser, Depends(get_current_user)],
    ) -> dict[str, bool]:
        try:
            service.change_password(
                user_id=user.user_id,
                current_password=body.current_password,
                new_password=body.new_password,
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"success": True}

    return router


__all__ = ["build_router"]
