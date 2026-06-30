"""Webhook CRUD routes (AGENTS_18 §2.3)."""

from __future__ import annotations

import ipaddress
import secrets
import urllib.parse as _urlparse
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_integrations.auth import IntegrationsPrincipal, require_principal
from fany_integrations.errors import IntegrationsError
from fany_integrations.models import WEBHOOK_EVENTS
from fany_integrations.models.webhook import (
    CreateWebhookRequest,
    CreateWebhookResponse,
    UpdateWebhookRequest,
    WebhookListResponse,
    WebhookTestResponse,
)
from fany_integrations.services import WebhookDispatcher
from fany_integrations.storage import IntegrationsStore


def _validate_webhook_url(url: str) -> None:
    """Reject webhook URLs targeting private/internal networks (SSRF protection)."""
    import os

    parsed = _urlparse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "webhook URL must use http or https")
    host = parsed.hostname
    if not host:
        raise HTTPException(400, "webhook URL must have a hostname")
    # ponytail: skip DNS resolution in dev/test — only enforce in production
    if os.environ.get("FANY_ENV", "production") == "dev":
        return
    import socket

    try:
        resolved = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise HTTPException(400, f"cannot resolve webhook hostname: {host}") from exc
    for _, _, _, _, addr in resolved:
        ip = ipaddress.ip_address(addr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(400, "webhook URL must not target private/internal networks")


def _validate_events(events: list[str]) -> None:
    for event in events:
        if event not in WEBHOOK_EVENTS:
            raise HTTPException(
                status_code=400,
                detail=f"unknown event {event!r}; allowed: {', '.join(WEBHOOK_EVENTS)}",
            )


def build_router(
    dispatcher: WebhookDispatcher,
    *,
    store: IntegrationsStore,
) -> APIRouter:
    router = APIRouter(prefix="/settings/webhooks", tags=["webhooks"])

    @router.get("", response_model=WebhookListResponse)
    async def list_webhooks(
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        webhooks = store.list_webhooks(organization_id=org_id)
        return {
            "webhooks": [
                {
                    "id": w.id,
                    "name": w.name,
                    "url": w.url,
                    "events": w.events,
                    "enabled": w.enabled,
                    "last_triggered_at": w.last_triggered_at,
                    "last_status": w.last_status,
                    "failure_count": w.failure_count,
                }
                for w in webhooks
            ]
        }

    @router.post("", response_model=CreateWebhookResponse, status_code=201)
    async def create_webhook(
        body: CreateWebhookRequest,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, str]:
        _validate_events(body.events)
        _validate_webhook_url(body.url)
        org_id = principal.organization_id or principal.user_id
        secret = body.secret or _generate_secret()
        webhook = store.create_webhook(
            organization_id=org_id,
            name=body.name,
            url=body.url,
            secret=secret,
            events=body.events,
        )
        return {"id": webhook.id, "name": webhook.name, "secret": secret}

    @router.put("/{webhook_id}")
    async def update_webhook(
        webhook_id: str,
        body: UpdateWebhookRequest,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        _validate_events(body.events)
        if body.url:
            _validate_webhook_url(body.url)
        webhook = store.get_webhook(webhook_id)
        if webhook is None:
            raise HTTPException(404, f"webhook {webhook_id!r} not found")
        if webhook.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's webhooks")
        store.update_webhook(
            webhook_id,
            name=body.name,
            url=body.url,
            events=body.events,
            enabled=body.enabled,
        )
        return {"success": True}

    @router.delete("/{webhook_id}")
    async def delete_webhook(
        webhook_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        webhook = store.get_webhook(webhook_id)
        if webhook is None:
            raise HTTPException(404, f"webhook {webhook_id!r} not found")
        if webhook.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's webhooks")
        store.delete_webhook(webhook_id)
        return {"success": True}

    @router.post("/{webhook_id}/test", response_model=WebhookTestResponse)
    async def test_webhook(
        webhook_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        webhook = store.get_webhook(webhook_id)
        if webhook is None:
            raise HTTPException(404, f"webhook {webhook_id!r} not found")
        if webhook.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's webhooks")
        try:
            result = await dispatcher.test_webhook(webhook)
        except IntegrationsError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return result

    return router


def _generate_secret() -> str:
    """Generate a fresh webhook signing secret (AGENTS_18 §2.3)."""
    return secrets.token_hex(24)


__all__ = ["build_router"]
