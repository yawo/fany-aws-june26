"""Auth dependency for notifications routes (PLAN_ADDITION_1 §15.3).

Mirrors the AGENTS_13/14/16/17 BFF-stamped-header seam: the portal BFF
resolves the JWT (AGENTS_15) to a principal and forwards ``X-User-Id`` /
``X-User-Role`` / ``X-User-Org`` headers. The notifications service trusts
those headers (the BFF is the single verifier in production) and the route
layer builds a :class:`NotificationsPrincipal` from them.

``require_principal`` is the per-request auth dependency; a missing principal
is a 401 so the contract is honest about the missing user (mirrors the
AGENTS_13 settings ``X-User-Id`` requirement).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, HTTPException


@dataclass(frozen=True)
class NotificationsPrincipal:
    """The principal the notifications service authorises per request."""

    user_id: str
    role: str
    organization_id: str | None = None
    ip_address: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _build_principal(
    x_user_id: str | None,
    x_user_role: str | None,
    x_user_org: str | None,
    x_forwarded_for: str | None,
) -> NotificationsPrincipal:
    if not x_user_id or not x_user_role:
        raise HTTPException(
            status_code=401,
            detail="notifications requires X-User-Id and X-User-Role (set by the portal BFF)",
        )
    ip = x_forwarded_for.split(",")[0].strip() if x_forwarded_for else None
    return NotificationsPrincipal(
        user_id=x_user_id,
        role=x_user_role,
        organization_id=x_user_org,
        ip_address=ip,
    )


def require_principal(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_user_org: str | None = Header(default=None, alias="X-User-Org"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> NotificationsPrincipal:
    """Resolve the principal from the BFF-stamped headers; 401 if absent."""
    return _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)


def require_admin(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_user_org: str | None = Header(default=None, alias="X-User-Org"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> NotificationsPrincipal:
    """Resolve the principal and require the admin role (system broadcasts)."""
    principal = _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)
    if not principal.is_admin:
        raise HTTPException(
            status_code=403,
            detail="admin role required for this endpoint",
        )
    return principal


__all__ = [
    "NotificationsPrincipal",
    "require_admin",
    "require_principal",
]
