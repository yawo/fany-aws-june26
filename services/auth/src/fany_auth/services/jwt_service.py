"""JWT creation + verification (AGENTS_15 §2.4/§3).

Access tokens carry the §2.4 claim set (``sub``, ``email``, ``role``,
``org_id``, ``permissions``, ``iat``, ``exp``); refresh tokens carry only
``sub`` + a session id (``sid``) + ``exp`` so a leaked refresh token cannot
be turned into identity on its own. HS256 by default (HMAC over the secret);
the spec allows RS256 as a documented upgrade.

``decode_access_token`` is the single verify path used by the auth middleware
and the RBAC seam.
"""

from __future__ import annotations

import time
from typing import Any

import jwt

from fany_auth.models.user import permissions_for_role
from fany_auth.settings import AuthSettings


class TokenError(ValueError):
    """Raised when a token is missing, malformed, expired, or bad."""


def _now() -> int:
    return int(time.time())


def _permissions(role: str) -> list[str]:
    return sorted(permissions_for_role(role))


def _signing_key(settings: AuthSettings) -> str:
    """Return the key used for signing (private key for RS256, secret for HS256)."""
    # S6: use private key for RS256 when available
    if settings.jwt_algorithm == "RS256" and settings.jwt_private_key:
        return settings.jwt_private_key
    return settings.jwt_secret


def _verify_key(settings: AuthSettings) -> str:
    """Return the key used for verification (public key for RS256, secret for HS256)."""
    # S6: use public key for RS256 when available
    if settings.jwt_algorithm == "RS256" and settings.jwt_public_key:
        return settings.jwt_public_key
    return settings.jwt_secret


def create_access_token(
    *,
    user_id: str,
    email: str,
    role: str,
    org_id: str | None,
    settings: AuthSettings,
    now: int | None = None,
) -> str:
    """Return a signed JWT access token for ``user_id`` (§2.4)."""
    issued_at = now if now is not None else _now()
    exp = issued_at + settings.access_token_expire_minutes * 60
    from fany_config import new_id

    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "role": role,
        "org_id": org_id,
        "permissions": _permissions(role),
        "iat": issued_at,
        "exp": exp,
        "jti": new_id(),
        "type": "access",
    }
    return jwt.encode(payload, _signing_key(settings), algorithm=settings.jwt_algorithm)


def create_refresh_token(
    *,
    user_id: str,
    session_id: str,
    settings: AuthSettings,
    now: int | None = None,
) -> str:
    """Return a signed JWT refresh token (carries ``sub`` + ``sid`` only)."""
    issued_at = now if now is not None else _now()
    exp = issued_at + settings.refresh_token_expire_days * 86_400
    from fany_config import new_id

    payload: dict[str, Any] = {
        "sub": user_id,
        "sid": session_id,
        "iat": issued_at,
        "exp": exp,
        "jti": new_id(),
        "type": "refresh",
    }
    return jwt.encode(payload, _signing_key(settings), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: AuthSettings) -> dict[str, Any]:
    """Verify + decode an access token; raise ``TokenError`` on any failure."""
    if not token:
        raise TokenError("empty token")
    try:
        payload = jwt.decode(
            token,
            _verify_key(settings),
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("expired token") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError(f"invalid token: {exc}") from exc
    if payload.get("type") != "access":
        raise TokenError("not an access token")
    return payload


def decode_refresh_token(token: str, settings: AuthSettings) -> dict[str, Any]:
    """Verify + decode a refresh token; raise ``TokenError`` on any failure."""
    if not token:
        raise TokenError("empty token")
    try:
        payload = jwt.decode(
            token,
            _verify_key(settings),
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("expired token") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError(f"invalid token: {exc}") from exc
    if payload.get("type") != "refresh":
        raise TokenError("not a refresh token")
    return payload


__all__ = [
    "TokenError",
    "create_access_token",
    "create_refresh_token",
    "decode_access_token",
    "decode_refresh_token",
]
