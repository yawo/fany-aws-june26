"""Auth dependency for billing routes (AGENTS_16 §2.5).

Billing public routes resolve the principal from the JWT issued by the auth
service (AGENTS_15). The billing service does **not** re-verify the JWT
itself (it would need the auth service's secret); instead, the portal BFF
verifies the JWT and forwards the principal as ``X-User-Id`` /
``X-User-Role`` / ``X-User-Org`` headers — the same server-side scoping seam
the admin service uses (AGENTS_14 §3). When the billing service is hit
directly (tests, internal calls) those headers are trusted; the BFF is the
single verifier in production.

This mirrors the AGENTS_14 ``require_admin`` seam: route handlers depend on
:class:`BillingPrincipal`, not on the verification mechanism, so swapping the
header seam for an in-process JWT verify (when the billing service is folded
into the auth service) is mechanical.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException


@dataclass(frozen=True)
class BillingPrincipal:
    """The principal the billing service authorises per request."""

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
) -> BillingPrincipal:
    if not x_user_id or not x_user_role:
        raise HTTPException(
            status_code=401,
            detail="billing requires X-User-Id and X-User-Role (set by the portal BFF)",
        )
    ip = x_forwarded_for.split(",")[0].strip() if x_forwarded_for else None
    return BillingPrincipal(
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
) -> BillingPrincipal:
    """Resolve the principal from the BFF-stamped headers; 401 if absent."""
    return _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)


def require_admin(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_user_org: str | None = Header(default=None, alias="X-User-Org"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> BillingPrincipal:
    """Resolve the principal and require the admin role (AGENTS_16 §2.5 admin)."""
    principal = _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)
    if not principal.is_admin:
        raise HTTPException(
            status_code=403,
            detail="admin role required for this endpoint",
        )
    return principal


__all__ = ["BillingPrincipal", "Depends", "require_admin", "require_principal"]
