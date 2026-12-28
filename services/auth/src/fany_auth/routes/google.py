"""Google OAuth routes (AGENTS_15 §2.3/§3).

``GET  /auth/google``           — redirect to Google's consent screen.
``GET  /auth/google/callback``   — exchange the code, issue tokens.
``POST /auth/google/mobile``     — exchange a Google id token (mobile/web).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict

from fany_auth.services import AuthService
from fany_auth.services.auth_service import AuthError
from fany_auth.services.google_oauth import GoogleOAuthError, GoogleOAuthService


class MobileLoginRequest(BaseModel):
    """``POST /auth/google/mobile`` body."""

    model_config = ConfigDict(extra="forbid")

    id_token: str


def build_router(service: AuthService, google: GoogleOAuthService) -> APIRouter:
    router = APIRouter(prefix="/auth/google", tags=["auth-google"])

    @router.get("")
    async def google_login(
        state: Annotated[str | None, Query()] = None,
    ) -> RedirectResponse:
        if not google.configured:
            raise HTTPException(status_code=503, detail="Google login is not configured")
        # Signed, expiring state mitigates CSRF on the callback; any
        # caller-supplied state is ignored (never echoed back unsigned).
        url = google.authorize_url(state=google.make_state())
        return RedirectResponse(url=url, status_code=302)

    @router.get("/callback")
    async def google_callback(
        code: Annotated[str | None, Query()] = None,
        state: Annotated[str | None, Query()] = None,
        error: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        if error:
            raise HTTPException(status_code=400, detail=f"google oauth error: {error}")
        if not code:
            raise HTTPException(status_code=400, detail="missing authorization code")
        if not google.verify_state(state):
            raise HTTPException(status_code=400, detail="invalid or expired oauth state")
        try:
            info = google.exchange_code(code)
            pair = service.google_login(info)
        except GoogleOAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return _pair_to_dict(pair)

    @router.post("/mobile")
    async def google_mobile(body: MobileLoginRequest) -> dict[str, Any]:
        if not google.configured:
            raise HTTPException(status_code=503, detail="Google login is not configured")
        try:
            info = google.verify_id_token(body.id_token)
            pair = service.google_login(info)
        except GoogleOAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return _pair_to_dict(pair)

    return router


def _pair_to_dict(pair: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "access_token": pair.access_token,
        "refresh_token": pair.refresh_token,
        "token_type": pair.token_type,
        "expires_in": pair.expires_in,
        "is_new_user": pair.is_new_user,
    }
    if pair.user is not None:
        out["user"] = pair.user.model_dump(mode="json")
    return out


__all__ = ["build_router"]
