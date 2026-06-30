"""Integrations middleware (AGENTS_18 §2.6).

API key authentication middleware for the public API surface
(``/api/v1/*``). The settings surface (``/settings/*``) is browser-only behind
the portal BFF.
"""

from fany_integrations.middleware.api_key_auth import (
    authenticate_api_key,
    build_api_key_middleware,
    require_scope,
)

__all__ = [
    "authenticate_api_key",
    "build_api_key_middleware",
    "require_scope",
]
