"""RBAC dependencies (AGENTS_15 §2.6).

``require_permission`` / ``require_role`` / ``require_org_access`` build on
``get_current_user`` so route handlers stay declarative. A missing permission
or role returns 403; cross-org access returns 403 (the spec maps it to 403,
matching the AGENTS_12/13/14 scoping pattern).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request

from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user

#: A dependency callable that resolves to the authenticated principal.
PrincipalDep = Callable[..., Awaitable[CurrentUser]]


def require_permission(permission: str) -> PrincipalDep:
    """Return a dependency that requires ``permission`` in the principal's set."""

    async def _checker(
        user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        if permission not in user.permissions:
            raise HTTPException(status_code=403, detail=f"missing permission: {permission}")
        return user

    return _checker


def require_role(role: str) -> PrincipalDep:
    """Return a dependency that requires ``role`` (admin satisfies any role)."""

    async def _checker(
        user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        if user.role != role and user.role != "admin":
            raise HTTPException(status_code=403, detail=f"requires role: {role}")
        return user

    return _checker


def require_org_access(org_id_param: str = "org_id") -> PrincipalDep:
    """Return a dependency that requires the principal's org to match the path.

    Admins bypass the org check (mirrors §2.6: ``admin`` is organisationless).
    The target org id is read from ``request.path_params[org_id_param]`` so the
    dependency works for any ``/orgs/{org_id}/...`` route shape.
    """

    async def _checker(
        request: Request,
        user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        target = request.path_params.get(org_id_param)
        if user.role != "admin" and target is not None and user.org_id != target:
            raise HTTPException(
                status_code=403,
                detail="cannot access another organization's resources",
            )
        return user

    return _checker


__all__ = [
    "PrincipalDep",
    "require_org_access",
    "require_permission",
    "require_role",
]
