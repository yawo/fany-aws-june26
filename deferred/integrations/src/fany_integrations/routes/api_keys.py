"""API key management routes (AGENTS_18 §2.3)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from fany_integrations.auth import IntegrationsPrincipal, require_principal
from fany_integrations.errors import IntegrationsError
from fany_integrations.models.api_key import (
    APIKeyListResponse,
    APIKeyUsageResponse,
    CreateAPIKeyRequest,
    CreateAPIKeyResponse,
)
from fany_integrations.services import APIKeyService
from fany_integrations.storage import IntegrationsStore


def build_router(
    key_service: APIKeyService,
    *,
    store: IntegrationsStore,
) -> APIRouter:
    router = APIRouter(prefix="/settings/api-keys", tags=["api-keys"])

    @router.get("", response_model=APIKeyListResponse)
    async def list_api_keys(
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        api_keys = store.list_api_keys(user_id=principal.user_id)
        return {
            "api_keys": [
                {
                    "id": k.id,
                    "name": k.name,
                    "key_prefix": k.key_prefix,
                    "scopes": k.scopes,
                    "expires_at": k.expires_at,
                    "last_used_at": k.last_used_at,
                    "created_at": k.created_at,
                }
                for k in api_keys
            ]
        }

    @router.post("", response_model=CreateAPIKeyResponse, status_code=201)
    async def create_api_key(
        body: CreateAPIKeyRequest,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, str]:
        try:
            api_key, raw_key = key_service.create_key(
                user_id=principal.user_id,
                name=body.name,
                scopes=body.scopes,
                expires_at=body.expires_at,
            )
        except IntegrationsError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {
            "id": api_key.id,
            "name": api_key.name,
            "key": raw_key,
            "key_prefix": api_key.key_prefix,
        }

    @router.delete("/{api_key_id}")
    async def delete_api_key(
        api_key_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        api_key = store.get_api_key_by_id(api_key_id)
        if api_key is None:
            raise HTTPException(404, f"api key {api_key_id!r} not found")
        if api_key.user_id != principal.user_id and not principal.is_admin:
            raise HTTPException(403, "cannot revoke another user's api key")
        store.delete_api_key(api_key_id)
        return {"success": True}

    @router.get("/{api_key_id}/usage", response_model=APIKeyUsageResponse)
    async def get_usage(
        api_key_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
        from_ts: Annotated[str | None, Query(alias="from")] = None,
        to_ts: Annotated[str | None, Query(alias="to")] = None,
    ) -> dict[str, Any]:
        api_key = store.get_api_key_by_id(api_key_id)
        if api_key is None:
            raise HTTPException(404, f"api key {api_key_id!r} not found")
        if api_key.user_id != principal.user_id and not principal.is_admin:
            raise HTTPException(403, "cannot view another user's api key usage")
        records = store.list_api_key_usage(api_key_id, from_ts=from_ts, to_ts=to_ts)
        summary = key_service.usage_summary(api_key_id, from_ts=from_ts, to_ts=to_ts)
        return {
            "usage": [
                {
                    "endpoint": r.endpoint,
                    "method": r.method,
                    "status_code": r.status_code,
                    "response_time_ms": r.response_time_ms,
                    "created_at": r.created_at,
                }
                for r in records
            ],
            "summary": summary,
        }

    return router


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


__all__ = ["build_router"]
