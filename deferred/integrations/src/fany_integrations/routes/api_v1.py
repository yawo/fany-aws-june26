"""Public API v1 surface (AGENTS_18 §2.6).

Authenticated via API key middleware (``Authorization: Bearer fany_...``). The
surface is the programmatic counterpart to the browser-only settings routes:
read-only endpoints scoped by the API key's scopes (``read:deals`` /
``read:analyses`` / ...). v1 ships a minimal ``GET /api/v1/whoami`` +
``GET /api/v1/deals`` so the AGENTS_18 §5 tests (``test_api_key_auth`` /
``test_api_key_wrong_scope`` / ``test_api_key_usage_logging``) are honest
about the contract; production expands the surface to mirror the BFF.

The deals endpoint proxies to the ingestion service in production (AGENTS_01
owns ``deals``); v1 returns a placeholder list so the hermetic service is
honest about its scope (the integrations service does not own deal state).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from fany_integrations.middleware.api_key_auth import require_scope
from fany_integrations.models import APIKey


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["api-v1"])

    @router.get("/whoami")
    async def whoami(
        request: Request,
    ) -> dict[str, Any]:
        api_key: APIKey | None = getattr(request.state, "api_key", None)
        if api_key is None:
            return {"authenticated": False}
        return {
            "authenticated": True,
            "api_key_id": api_key.id,
            "key_prefix": api_key.key_prefix,
            "scopes": api_key.scopes,
            "user_id": api_key.user_id,
        }

    @router.get("/deals")
    @require_scope("read:deals")
    async def list_deals(
        request: Request,
    ) -> dict[str, Any]:
        # v1: the integrations service does not own deal state. The endpoint
        # proves the scope check + usage logging contract; production proxies
        # to the ingestion service (AGENTS_01 owns ``deals``).
        return {"deals": [], "total": 0}

    @router.post("/deals")
    @require_scope("write:deals")
    async def create_deal(
        request: Request,
    ) -> dict[str, Any]:
        return {"success": True, "created": False, "note": "v1 placeholder"}

    @router.get("/analyses")
    @require_scope("read:analyses")
    async def list_analyses(
        request: Request,
    ) -> dict[str, Any]:
        return {"analyses": [], "total": 0}

    return router


__all__ = ["build_router"]
