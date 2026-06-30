"""Auth + RBAC middleware (AGENTS_15 §2.6).

``get_current_user`` is the single JWT verify path (mirrors the spec's
``verify_token`` helper). RBAC dependencies (``require_permission`` /
``require_role`` / ``require_org_access``) build on it so route handlers stay
thin. When the portal BFF adopts this service, the BFF's signed-token
``verify_token`` is replaced by these JWT verifies; the route handlers do
not change.
"""

from fany_auth.middleware.auth_middleware import (
    CurrentUser,
    get_current_user,
    get_optional_user,
)
from fany_auth.middleware.rbac_middleware import (
    require_org_access,
    require_permission,
    require_role,
)

__all__ = [
    "CurrentUser",
    "get_current_user",
    "get_optional_user",
    "require_org_access",
    "require_permission",
    "require_role",
]
