"""Admin principal + ``require_admin`` dependency (AGENTS_14 §3).

The admin service is never exposed to the browser; the portal BFF resolves the
bearer token to a principal, looks up the user's role from the admin store,
and forwards it as ``X-User-Id`` / ``X-User-Role`` headers (server-side
scoping, mirroring AGENTS_12/13). A missing header is a 401; a non-admin role
is a 403 — exactly the AGENTS_14 success criteria ("Non-admin users receive
403 on all admin endpoints").

When AGENTS_15 lands, the header-based seam is replaced by a JWT verify against
the IdP JWKS + a role claim; route handlers keep depending on
``AdminPrincipal`` so the upgrade is mechanical.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException


@dataclass(frozen=True)
class AdminPrincipal:
    """The admin-scoped principal the admin service authorises per request."""

    user_id: str
    role: str
    ip_address: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _build_principal(
    x_user_id: str | None,
    x_user_role: str | None,
    x_forwarded_for: str | None,
) -> AdminPrincipal:
    if not x_user_id or not x_user_role:
        raise HTTPException(
            status_code=401,
            detail="admin requires X-User-Id and X-User-Role (set by the portal BFF)",
        )
    ip = x_forwarded_for.split(",")[0].strip() if x_forwarded_for else None
    return AdminPrincipal(user_id=x_user_id, role=x_user_role, ip_address=ip)


def require_admin(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> AdminPrincipal:
    """FastAPI dependency: resolve the principal and require the admin role.

    Returns the :class:`AdminPrincipal` on success; raises 401 when the BFF did
    not stamp the principal headers, 403 when the principal is not an admin.
    """
    principal = _build_principal(x_user_id, x_user_role, x_forwarded_for)
    if not principal.is_admin:
        raise HTTPException(
            status_code=403,
            detail="admin role required for this endpoint",
        )
    return principal


def optional_principal(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> AdminPrincipal | None:
    """Resolve the principal without requiring the admin role.

    Used by the maintenance-mode check so a non-admin caller gets a clear 503
    when maintenance is on (the require_admin dependency would 403 first, which
    is the wrong status for a maintenance gate).
    """
    if not x_user_id or not x_user_role:
        return None
    return _build_principal(x_user_id, x_user_role, x_forwarded_for)


# Re-export Depends so route modules can write ``Depends(require_admin)``.
__all__ = [
    "AdminPrincipal",
    "Depends",
    "optional_principal",
    "require_admin",
]
