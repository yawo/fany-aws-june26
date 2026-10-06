"""Integrations route registration (AGENTS_18 §2.3).

Each route module owns one integrations surface (webhooks /
webhook_deliveries / datarooms / api_keys). :func:`register_routes` attaches
them all to the FastAPI app built in :mod:`fany_integrations.api.app`.
"""

from __future__ import annotations

from fastapi import FastAPI

from fany_integrations.services import (
    APIKeyService,
    DataRoomSyncService,
    WebhookDispatcher,
)
from fany_integrations.storage import IntegrationsStore


def register_routes(
    app: FastAPI,
    *,
    store: IntegrationsStore,
    dispatcher: WebhookDispatcher,
    sync_service: DataRoomSyncService,
    key_service: APIKeyService,
) -> None:
    """Attach the AGENTS_18 integrations routes to ``app``."""
    from fany_integrations.routes.api_keys import build_router as build_api_keys_router
    from fany_integrations.routes.datarooms import build_router as build_datarooms_router
    from fany_integrations.routes.webhook_deliveries import (
        build_router as build_deliveries_router,
    )
    from fany_integrations.routes.webhooks import build_router as build_webhooks_router

    app.include_router(build_webhooks_router(dispatcher, store=store))
    app.include_router(build_deliveries_router(store=store))
    app.include_router(build_datarooms_router(sync_service, store=store))
    app.include_router(build_api_keys_router(key_service, store=store))


__all__ = ["register_routes"]
