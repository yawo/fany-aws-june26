"""FastAPI application for the integrations service (AGENTS_18 §2.1).

Exposes the AGENTS_18 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /settings/webhooks             List webhooks.
    POST /settings/webhooks             Create a webhook (returns secret once).
    PUT  /settings/webhooks/{id}        Update a webhook.
    DELETE /settings/webhooks/{id}      Delete a webhook.
    GET  /settings/webhooks/{id}/deliveries   Delivery history.
    POST /settings/webhooks/{id}/test   Send a test payload.
    GET  /settings/data-rooms            List data room connections.
    POST /settings/data-rooms            Create a data room connection.
    GET  /settings/data-rooms/{id}       Connection detail.
    DELETE /settings/data-rooms/{id}     Delete a connection.
    POST /settings/data-rooms/{id}/sync  Sync documents from the provider.
    GET  /settings/data-rooms/{id}/documents   List synced documents.
    POST /settings/data-rooms/{id}/documents/import  Import to a deal.
    GET  /settings/api-keys              List API keys.
    POST /settings/api-keys              Create an API key (returns full key once).
    DELETE /settings/api-keys/{id}       Revoke an API key.
    GET  /settings/api-keys/{id}/usage   API key usage history.
    GET  /api/v1/whoami                  API key auth check.
    GET  /api/v1/deals                   read:deals scoped (placeholder).

Hermetic by default: in-memory integrations store + mock data room providers
when no live postgres / provider tokens are configured (mirrors
AGENTS_08/13/14/15/16/17). The settings surface is browser-only behind the
portal BFF; the public API surface (``/api/v1/*``) is authenticated via API
key middleware (``Authorization: Bearer fany_...``).
"""

from __future__ import annotations

import os
import time
from collections import deque
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fany_integrations.middleware.api_key_auth import build_api_key_middleware
from fany_integrations.routes import register_routes
from fany_integrations.routes.api_v1 import build_router as build_api_v1_router
from fany_integrations.services import (
    APIKeyService,
    DataRoomSyncService,
    WebhookDispatcher,
)
from fany_integrations.settings import IntegrationsSettings
from fany_integrations.storage import IntegrationsStore, build_store


def _build_store() -> IntegrationsStore:
    dsn = os.environ.get("INTEGRATIONS_DATABASE_URL", "")
    return build_store(dsn=dsn)


def _build_dispatcher(
    store: IntegrationsStore, *, settings: IntegrationsSettings, client: Any | None = None
) -> WebhookDispatcher:
    return WebhookDispatcher(store, settings=settings, client=client)


def create_app(
    *,
    settings: IntegrationsSettings | None = None,
    store: IntegrationsStore | None = None,
    dispatcher: WebhookDispatcher | None = None,
    sync_service: DataRoomSyncService | None = None,
    key_service: APIKeyService | None = None,
    webhook_client: Any | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("integrations", ready_fn=lambda: True)
    app = base
    s = settings or IntegrationsSettings()
    app.state.integrations_settings = s
    app.state.store = store
    app.state.dispatcher = dispatcher
    app.state.sync_service = sync_service
    app.state.key_service = key_service

    def _store() -> IntegrationsStore:
        if app.state.store is not None:
            return cast(IntegrationsStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    def _dispatcher() -> WebhookDispatcher:
        if app.state.dispatcher is not None:
            return cast(WebhookDispatcher, app.state.dispatcher)
        disp = _build_dispatcher(_store(), settings=s, client=webhook_client)
        app.state.dispatcher = disp
        return disp

    def _sync_service() -> DataRoomSyncService:
        if app.state.sync_service is not None:
            return cast(DataRoomSyncService, app.state.sync_service)
        sync = DataRoomSyncService(_store())
        app.state.sync_service = sync
        return sync

    def _key_service() -> APIKeyService:
        if app.state.key_service is not None:
            return cast(APIKeyService, app.state.key_service)
        ks = APIKeyService(_store(), settings=s)
        app.state.key_service = ks
        return ks

    integrations_store = _store()
    integrations_dispatcher = _dispatcher()
    integrations_sync = _sync_service()
    integrations_keys = _key_service()
    app.state.integrations_dispatcher = integrations_dispatcher
    app.state.integrations_sync = integrations_sync
    app.state.integrations_keys = integrations_keys

    @app.on_event("startup")
    def _validate_integrations_secrets() -> None:
        s.validate_production()

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "integrations"}

    register_routes(
        app,
        store=integrations_store,
        dispatcher=integrations_dispatcher,
        sync_service=integrations_sync,
        key_service=integrations_keys,
    )
    app.include_router(build_api_v1_router())

    # API key middleware on the public API surface (/api/v1/*). The settings
    # surface (/settings/*) is browser-only behind the portal BFF (mirrors the
    # AGENTS_16/17 posture).
    app.middleware("http")(build_api_key_middleware(integrations_keys))

    # Q7: rate limiting on /api/v1/* and /settings/* endpoints
    _integ_rl_enabled = os.environ.get("INTEGRATIONS_RATE_LIMIT_ENABLED", "1") == "1"
    _integ_rl_max = int(os.environ.get("INTEGRATIONS_RATE_LIMIT_MAX", "60"))
    _integ_rl_hits: dict[str, deque[float]] = {}

    @app.middleware("http")
    async def integrations_rate_limit(request: Request, call_next: Any) -> Any:
        """Per-IP rate limiting on API endpoints (Q7, 60 req/min default)."""
        if not _integ_rl_enabled:
            return await call_next(request)
        path = request.url.path
        # ponytail: only rate-limit API and settings routes
        if not (path.startswith("/api/") or path.startswith("/settings/")):
            return await call_next(request)
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        q = _integ_rl_hits.setdefault(ip, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= _integ_rl_max:
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded"},
                headers={"Retry-After": "60"},
            )
        q.append(now)
        return await call_next(request)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("INTEGRATIONS_PORT", "8096")))


__all__ = ["app", "create_app"]
