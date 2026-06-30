"""fany-auth: auth & RBAC service (AGENTS_15).

Email/password, Google OAuth, JWT session management, and role-based access
control. Issues JWT access/refresh tokens (HS256 by default; RS256 is the
documented upgrade path) and exposes the closed permission vocabulary the
portal BFF + admin service verify against.

Hermetic by default: in-memory user + session stores when no live postgres is
configured (mirrors AGENTS_08/13/14). The seeded admin + analyst users share
ids with the AGENTS_14 admin store so the BFF, admin, and auth services agree
on the same principal ids in dev.

Public surface:
    create_app                 — FastAPI app (POST /auth/*).
    AuthService                — login / refresh / logout / OAuth / password flows.
    AuthStore                  — user + password-reset persistence protocol.
    InMemoryAuthStore          — hermetic tests + dev backend (seeds admin/analyst).
    PostgresAuthStore          — production backend (lazy; schema in
                                  infra/init/auth_schema.sql).
    SessionService             — refresh-session create/validate/revoke.
    InMemorySessionStore       — hermetic tests + dev session backend.
    PasswordService            — Argon2id hash + verify.
    GoogleOAuthService         — Google OAuth 2.0 / OIDC exchange.
    decode_access_token        — single JWT verify path (used by middleware).
    CurrentUser / get_current_user — JWT extraction dependency (§2.6).
    require_permission / require_role / require_org_access — RBAC deps (§2.6).
"""

from __future__ import annotations

from fany_auth.api import create_app
from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user
from fany_auth.middleware.rbac_middleware import (
    require_org_access,
    require_permission,
    require_role,
)
from fany_auth.models.session import TokenPair, UserPublic
from fany_auth.models.user import (
    ADMIN_PERMISSIONS,
    ANALYST_PERMISSIONS,
    ROLE_PERMISSIONS,
    AuthProvider,
    Role,
    User,
    UserCreate,
    UserStatus,
    UserUpdate,
    permissions_for_role,
)
from fany_auth.services import (
    GoogleOAuthService,
    GoogleUserInfo,
    InMemorySessionStore,
    PasswordService,
    SessionRecord,
    SessionService,
    SessionStore,
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_access_token,
)
from fany_auth.services.auth_service import AuthError, AuthService
from fany_auth.settings import AuthSettings
from fany_auth.storage import (
    AuthStore,
    InMemoryAuthStore,
    PostgresAuthStore,
    build_store,
)

__all__ = [
    "ADMIN_PERMISSIONS",
    "ANALYST_PERMISSIONS",
    "ANALYST_PERMISSIONS",
    "AuthError",
    "AuthProvider",
    "AuthSettings",
    "AuthService",
    "AuthStore",
    "CurrentUser",
    "GoogleOAuthService",
    "GoogleUserInfo",
    "InMemoryAuthStore",
    "InMemorySessionStore",
    "PasswordService",
    "PostgresAuthStore",
    "ROLE_PERMISSIONS",
    "Role",
    "SessionRecord",
    "SessionService",
    "SessionStore",
    "TokenError",
    "TokenPair",
    "User",
    "UserCreate",
    "UserPublic",
    "UserStatus",
    "UserUpdate",
    "build_store",
    "create_access_token",
    "create_app",
    "create_refresh_token",
    "decode_access_token",
    "get_current_user",
    "permissions_for_role",
    "require_org_access",
    "require_permission",
    "require_role",
]
