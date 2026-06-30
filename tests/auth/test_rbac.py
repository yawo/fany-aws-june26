"""RBAC enforcement (AGENTS_15 §2.5/§2.6 + §5 tests).

The closed permission vocabulary + role/permission/org-access dependencies are
exercised through a small set of guarded endpoints mounted on the auth app.
Analyst tokens lack the admin-only permissions; admin tokens satisfy them;
cross-org access is 403.
"""

from __future__ import annotations

from fany_auth.middleware.rbac_middleware import (
    require_org_access,
    require_permission,
    require_role,
)
from fastapi import FastAPI

from tests.auth.conftest import (
    SEED_ADMIN_EMAIL,
    SEED_ADMIN_PASSWORD,
    SEED_ANALYST_EMAIL,
    SEED_ANALYST_PASSWORD,
    auth_headers,
    login_as,
)


def _mount_rbac_test_routes(app: FastAPI) -> None:
    """Attach tiny endpoints guarded by each RBAC dependency."""
    from fany_auth.middleware.auth_middleware import CurrentUser
    from fastapi import APIRouter, Depends

    router = APIRouter(prefix="/_test")

    @router.get("/admin-only")
    async def admin_only(
        user: CurrentUser = Depends(require_permission("manage:system")),
    ) -> dict:
        return {"user_id": user.user_id}

    @router.get("/admin-role")
    async def admin_role(
        user: CurrentUser = Depends(require_role("admin")),
    ) -> dict:
        return {"user_id": user.user_id}

    @router.get("/orgs/{org_id}/members")
    async def org_members(
        user: CurrentUser = Depends(require_org_access("org_id")),
    ) -> dict:
        return {"user_id": user.user_id, "org_id": user.org_id}

    @router.get("/deals-read")
    async def deals_read(
        user: CurrentUser = Depends(require_permission("read:deals")),
    ) -> dict:
        return {"user_id": user.user_id}

    app.include_router(router)


def test_analyst_cannot_access_admin_endpoint(client) -> None:
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]
    resp = client.get("/_test/admin-only", headers=auth_headers(token))
    assert resp.status_code == 403


def test_admin_can_access_admin_endpoint(client) -> None:
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    resp = client.get("/_test/admin-only", headers=auth_headers(token))
    assert resp.status_code == 200


def test_analyst_can_access_shared_permission(client) -> None:
    """read:deals is granted to both analyst + admin (AGENTS_15 §2.5)."""
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]
    resp = client.get("/_test/deals-read", headers=auth_headers(token))
    assert resp.status_code == 200


def test_admin_role_dependency_allows_admin(client) -> None:
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    resp = client.get("/_test/admin-role", headers=auth_headers(token))
    assert resp.status_code == 200


def test_analyst_role_dependency_denies_analyst(client) -> None:
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]
    resp = client.get("/_test/admin-role", headers=auth_headers(token))
    assert resp.status_code == 403


def test_org_access_blocks_other_org(client) -> None:
    """An analyst scoped to org A cannot access org B's resources."""
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]
    # Seeded analyst's org is SEED_ORG_ID; a different org id must 403.
    resp = client.get(
        "/_test/orgs/01HK153X000000000000000099/members",
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_org_access_allows_own_org(client) -> None:
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ANALYST_EMAIL, SEED_ANALYST_PASSWORD)["access_token"]
    resp = client.get(
        "/_test/orgs/01HK153X000000000000000009/members",
        headers=auth_headers(token),
    )
    assert resp.status_code == 200


def test_admin_bypasses_org_access(client) -> None:
    """Admin is org-less and may access any org's resources (§2.6)."""
    _mount_rbac_test_routes(client.app)
    token = login_as(client, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)["access_token"]
    resp = client.get(
        "/_test/orgs/01HK153X000000000000000099/members",
        headers=auth_headers(token),
    )
    assert resp.status_code == 200


def test_unauthenticated_request_to_guarded_route_returns_401(client) -> None:
    _mount_rbac_test_routes(client.app)
    resp = client.get("/_test/admin-only")
    assert resp.status_code == 401
