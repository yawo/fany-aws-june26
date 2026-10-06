"""Auth dependency for teams routes (AGENTS_17 §2.5).

Mirrors the AGENTS_14/16 BFF-stamped-header seam: the portal BFF resolves the
JWT (AGENTS_15) to a principal and forwards ``X-User-Id`` / ``X-User-Role`` /
``X-User-Org`` headers. The teams service trusts those headers (the BFF is
the single verifier in production) and the route layer builds a
:class:`TeamsPrincipal` from them.

``require_team_permission`` is the RBAC dependency: it resolves the principal,
looks up the path's ``team_id``, runs the :class:`PermissionResolver`, and
returns the principal + resolved permissions on success; 403 on any failure
(non-member, missing permission).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, cast

from fastapi import Depends, Header, HTTPException, Request

from fany_teams.services.permission_resolver import PermissionResolver


@dataclass(frozen=True)
class TeamsPrincipal:
    """The principal the teams service authorises per request."""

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
) -> TeamsPrincipal:
    if not x_user_id or not x_user_role:
        raise HTTPException(
            status_code=401,
            detail="teams requires X-User-Id and X-User-Role (set by the portal BFF)",
        )
    ip = x_forwarded_for.split(",")[0].strip() if x_forwarded_for else None
    return TeamsPrincipal(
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
) -> TeamsPrincipal:
    """Resolve the principal from the BFF-stamped headers; 401 if absent."""
    return _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)


def require_admin(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_user_org: str | None = Header(default=None, alias="X-User-Org"),
    x_forwarded_for: str | None = Header(default=None, alias="X-Forwarded-For"),
) -> TeamsPrincipal:
    """Resolve the principal and require the admin role (AGENTS_17 §2.5)."""
    principal = _build_principal(x_user_id, x_user_role, x_user_org, x_forwarded_for)
    if not principal.is_admin:
        raise HTTPException(
            status_code=403,
            detail="admin role required for this endpoint",
        )
    return principal


def resolver_from(request: Request) -> PermissionResolver:
    """Resolve the :class:`PermissionResolver` stashed on the app state."""
    resolver = getattr(request.app.state, "teams_resolver", None)
    if resolver is None:  # pragma: no cover - app always sets it
        raise HTTPException(status_code=500, detail="teams resolver not configured")
    return cast(PermissionResolver, resolver)


def require_team_permission(permission: str) -> Any:
    """Return a dependency that requires ``permission`` for the path's team.

    Reads ``team_id`` from ``request.path_params`` so the dependency works for
    any ``/teams/{team_id}/...`` route shape. Admins short-circuit to success
    (they hold the full permission vocabulary). Non-members get 403; members
    without the permission get 403.
    """

    async def _checker(
        request: Request,
        principal: Annotated[TeamsPrincipal, Depends(require_principal)],
    ) -> TeamsPrincipal:
        team_id = request.path_params.get("team_id")
        if team_id is None:
            # No team context: only the org-level permission check applies,
            # which the BFF already enforced. Allow through.
            return principal
        resolver = resolver_from(request)
        if not resolver.check_permission(
            user_id=principal.user_id,
            permission=permission,
            team_id=str(team_id),
            org_role=principal.role,
        ):
            raise HTTPException(
                status_code=403,
                detail=f"missing team permission: {permission}",
            )
        return principal

    return _checker


def require_org_membership(
    request: Request,
    principal: Annotated[TeamsPrincipal, Depends(require_principal)],
) -> TeamsPrincipal:
    """Require the principal's org to match the path's ``org_id`` (admins bypass)."""
    target = request.path_params.get("org_id")
    if (
        not principal.is_admin
        and target is not None
        and principal.organization_id is not None
        and principal.organization_id != target
    ):
        raise HTTPException(
            status_code=403,
            detail="cannot access another organization's teams",
        )
    return principal


__all__ = [
    "Depends",
    "TeamsPrincipal",
    "require_admin",
    "require_org_membership",
    "require_principal",
    "require_team_permission",
]
