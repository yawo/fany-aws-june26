"""Webhook dispatcher (AGENTS_18 §2.4).

Async webhook delivery with HMAC signatures + exponential backoff retry. The
dispatcher is the single seam the event-integration helpers
(:func:`fany_integrations.events.emit_event`) call; it looks up active
webhooks subscribed to the event and delivers the payload with an
``X-Fany-Signature`` header.

Hermetic by default: the dispatcher uses an injectable ``httpx.AsyncClient``
so tests swap in ``httpx.MockTransport`` without monkeypatching; production
builds a fresh client lazily (mirrors the AGENTS_16 Stripe client pattern).

Retry strategy (AGENTS_18 §2.4):
  - Exponential backoff: 1m, 5m, 15m, 1h, 6h (configurable via
    ``WEBHOOK_RETRY_DELAYS``).
  - Max attempts: ``WEBHOOK_MAX_RETRIES`` (default 5).
  - Disable webhook after ``WEBHOOK_FAILURE_THRESHOLD`` consecutive failures
    (default 10).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fany_integrations.models import Webhook, WebhookDelivery
from fany_integrations.settings import IntegrationsSettings
from fany_integrations.storage import IntegrationsStore

log = logging.getLogger("fany_integrations.webhook")


def _now() -> datetime:
    return datetime.now(UTC)


def _now_iso() -> str:
    return _now().isoformat()


class WebhookDispatcher:
    """Async webhook delivery with HMAC signatures + retry (AGENTS_18 §2.4)."""

    def __init__(
        self,
        store: IntegrationsStore,
        *,
        settings: IntegrationsSettings | None = None,
        client: Any | None = None,
    ) -> None:
        self._store = store
        self._settings = settings or IntegrationsSettings()
        # ``client`` is an httpx.AsyncClient (or any object with a compatible
        # ``post``). Injected so tests swap in httpx.MockTransport.
        self._client = client

    @property
    def store(self) -> IntegrationsStore:
        return self._store

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    def compute_signature(self, secret: str, body: str) -> str:
        """Compute the HMAC-SHA256 signature for ``body`` with ``secret``."""
        return hmac.new(
            secret.encode("utf-8"),
            body.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    async def dispatch(self, event_type: str, payload: dict[str, Any]) -> list[WebhookDelivery]:
        """Deliver ``event_type`` to every active webhook subscribed to it.

        The dispatcher fans out across the organization(s) that have a webhook
        subscribed to ``event_type``. The event-integration helper
        (:func:`fany_integrations.events.emit_event`) is the single caller;
        it resolves the organization id before dispatching.
        """
        # Look up every webhook subscribed to this event (across orgs). The
        # dispatcher is org-scoped at the emit_event seam; here we iterate the
        # org's active webhooks for the event.
        deliveries: list[WebhookDelivery] = []
        organization_id = payload.get("organization_id")
        if not organization_id:
            log.warning("webhook dispatch skipped: payload missing organization_id")
            return deliveries
        webhooks = self._store.list_active_webhooks_for_event(
            organization_id=str(organization_id), event_type=event_type
        )
        for webhook in webhooks:
            delivery = await self._deliver(webhook, event_type, payload)
            deliveries.append(delivery)
        return deliveries

    async def dispatch_to_org(
        self,
        *,
        organization_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> list[WebhookDelivery]:
        """Deliver ``event_type`` to a specific organization's webhooks."""
        webhooks = self._store.list_active_webhooks_for_event(
            organization_id=organization_id, event_type=event_type
        )
        deliveries: list[WebhookDelivery] = []
        for webhook in webhooks:
            delivery = await self._deliver(webhook, event_type, payload)
            deliveries.append(delivery)
        return deliveries

    async def _deliver(
        self,
        webhook: Webhook,
        event_type: str,
        payload: dict[str, Any],
    ) -> WebhookDelivery:
        """Deliver a single webhook. Records a delivery row + schedules retry."""
        delivery = self._store.create_delivery(
            webhook_id=webhook.id,
            event_type=event_type,
            payload=dict(payload),
        )
        body = json.dumps(
            {
                "event": event_type,
                "timestamp": _now_iso(),
                "data": payload,
            },
            sort_keys=True,
            default=str,
        )
        signature = self.compute_signature(webhook.secret, body)
        client = self._ensure_client()
        try:
            response = await client.post(
                webhook.url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Fany-Signature": signature,
                    "X-Fany-Event": event_type,
                },
            )
            success = 200 <= response.status_code < 300
            self._store.update_delivery(
                delivery.id,
                {
                    "response_status": response.status_code,
                    "response_body": response.text[:1000],
                    "delivered_at": _now_iso(),
                },
            )
            self._store.mark_webhook_triggered(
                webhook.id, status=response.status_code, success=success
            )
            if success:
                self._store.reset_failure_count(webhook.id)
            else:
                self._handle_failure(webhook, delivery)
        except Exception as exc:
            log.warning("webhook %s delivery failed: %s", webhook.id, exc)
            self._store.update_delivery(
                delivery.id,
                {
                    "error_message": str(exc),
                    "delivered_at": _now_iso(),
                },
            )
            self._store.mark_webhook_triggered(webhook.id, status=None, success=False)
            self._handle_failure(webhook, delivery)
        return self._store.get_delivery(delivery.id) or delivery

    def _handle_failure(self, webhook: Webhook, delivery: WebhookDelivery) -> None:
        """Increment failure count + schedule a retry or disable the webhook."""
        failures = self._store.increment_failure_count(webhook.id)
        if failures >= self._settings.webhook_failure_threshold:
            log.warning(
                "webhook %s disabled after %d consecutive failures",
                webhook.id,
                failures,
            )
            self._store.disable_webhook(webhook.id)
            return
        self.schedule_retry(delivery)

    def schedule_retry(self, delivery: WebhookDelivery) -> None:
        """Schedule the next retry for ``delivery`` (AGENTS_18 §2.4).

        Records ``next_retry_at`` on the delivery row (mirrors the AGENTS_18
        dispatcher pseudo-code). No-op once the max-retries ceiling is hit.
        """
        next_retry = self._next_retry_at(delivery.attempts)
        if next_retry is not None:
            self._store.update_delivery(delivery.id, {"next_retry_at": next_retry})

    def _next_retry_at(self, attempts: int) -> str | None:
        """Return the ISO timestamp for the next retry, or ``None`` if exhausted."""
        delays = self._settings.webhook_retry_delays
        max_retries = self._settings.webhook_max_retries
        if attempts >= max_retries:
            return None
        idx = min(attempts - 1, len(delays) - 1) if delays else 0
        if not delays:
            return None
        delay_seconds = delays[idx]
        return (_now() + timedelta(seconds=delay_seconds)).isoformat()

    async def test_webhook(self, webhook: Webhook) -> dict[str, Any]:
        """Send a test payload to ``webhook`` (AGENTS_18 §6: test webhook endpoint)."""
        test_payload = {
            "event": "webhook.test",
            "timestamp": _now_iso(),
            "data": {"test": True, "webhook_id": webhook.id},
        }
        body = json.dumps(test_payload, sort_keys=True)
        signature = self.compute_signature(webhook.secret, body)
        client = self._ensure_client()
        try:
            response = await client.post(
                webhook.url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Fany-Signature": signature,
                    "X-Fany-Event": "webhook.test",
                },
            )
            success = 200 <= response.status_code < 300
            return {
                "success": success,
                "response_status": response.status_code,
                "error": None if success else f"HTTP {response.status_code}",
            }
        except Exception as exc:
            return {"success": False, "response_status": None, "error": str(exc)}


async def notify_pipeline_complete(
    dispatcher: WebhookDispatcher,
    deal_id: str,
    status: str,
    organization_id: str,
) -> int:
    """Dispatch a pipeline.completed webhook for a deal.

    # ponytail: stub for Year 2
    Convenience helper that formats the pipeline completion payload and
    dispatches it through the standard webhook infrastructure.
    """
    payload = {
        "organization_id": organization_id,
        "deal_id": deal_id,
        "status": status,
    }
    deliveries = await dispatcher.dispatch_to_org(
        organization_id=organization_id,
        event_type="pipeline.completed",
        payload=payload,
    )
    return len(deliveries)


__all__ = ["WebhookDispatcher", "notify_pipeline_complete"]
