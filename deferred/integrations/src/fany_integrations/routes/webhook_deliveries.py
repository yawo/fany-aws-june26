"""Webhook delivery history routes (AGENTS_18 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_integrations.auth import IntegrationsPrincipal, require_principal
from fany_integrations.models.webhook import WebhookDeliveryListResponse
from fany_integrations.storage import IntegrationsStore


def _delivery_status(delivery: Any) -> str:
    if delivery.delivered_at is None and delivery.next_retry_at is not None:
        return "pending"
    if delivery.error_message is not None and delivery.response_status is None:
        return "failed"
    if delivery.response_status is not None and 200 <= delivery.response_status < 300:
        return "success"
    if delivery.next_retry_at is not None:
        return "pending"
    return "failed"


def build_router(
    *,
    store: IntegrationsStore,
) -> APIRouter:
    router = APIRouter(prefix="/settings/webhooks", tags=["webhooks-deliveries"])

    @router.get("/{webhook_id}/deliveries", response_model=WebhookDeliveryListResponse)
    async def list_deliveries(
        webhook_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        webhook = store.get_webhook(webhook_id)
        if webhook is None:
            raise HTTPException(404, f"webhook {webhook_id!r} not found")
        if webhook.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's webhooks")
        deliveries = store.list_deliveries(webhook_id)
        return {
            "deliveries": [
                {
                    "id": d.id,
                    "event_type": d.event_type,
                    "status": _delivery_status(d),
                    "response_status": d.response_status,
                    "delivered_at": d.delivered_at,
                    "attempts": d.attempts,
                }
                for d in deliveries
            ],
            "total": len(deliveries),
        }

    return router


__all__ = ["build_router"]
