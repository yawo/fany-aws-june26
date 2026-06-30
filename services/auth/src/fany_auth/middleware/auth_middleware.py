"""JWT extraction + verification dependency (AGENTS_15 §2.6).

The BFF + admin service previously trusted a signed HMAC bearer token
(AGENTS_10). AGENTS_15 replaces that with a JWT issued by this service;
``get_current_user`` is the single verify path every protected route depends
on. A missing / malformed / expired token returns 401.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from fany_auth.services.jwt_service import TokenError, decode_access_token
from fany_auth.settings import AuthSettings

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """The authenticated principal resolved from the access token.

    Mirrors the §2.4 claim set; ``permissions`` is the closed vocabulary the
    RBAC dependencies check membership in.
    """

    user_id: str
    email: str
    role: str
    org_id: str | None
    permissions: list[str]


def _settings_from(request: Request) -> AuthSettings:
    """Resolve the auth settings stashed on the app state by ``create_app``."""
    settings = getattr(request.app.state, "auth_settings", None)
    if settings is None:  # pragma: no cover - app always sets it
        settings = AuthSettings()
    return settings


def _to_user(payload: dict[str, Any]) -> CurrentUser:
    return CurrentUser(
        user_id=str(payload.get("sub", "")),
        email=str(payload.get("email", "")),
        role=str(payload.get("role", "")),
        org_id=payload.get("org_id"),
        permissions=list(payload.get("permissions", [])),
    )


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    """Resolve the bearer token to a ``CurrentUser``; 401 on any failure."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="missing bearer token")
    settings = _settings_from(request)
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return _to_user(payload)


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser | None:
    """Resolve the principal without requiring a token (for public endpoints)."""
    if credentials is None or not credentials.credentials:
        return None
    settings = _settings_from(request)
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except TokenError:
        return None
    return _to_user(payload)


__all__ = ["CurrentUser", "get_current_user", "get_optional_user"]
