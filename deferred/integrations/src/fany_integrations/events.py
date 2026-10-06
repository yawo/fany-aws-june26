"""Webhook event emission (AGENTS_18 §3).

The single seam other services use to emit webhook events. ``emit_event``
resolves the organization id from the payload and fans the event out to the
webhook dispatcher. The dispatcher is injectable so tests swap in a
no-op/null dispatcher without touching the emitting service.

The event types + payloads mirror the AGENTS_18 §2.4 table so the dispatcher
filters active webhooks by event subscription.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from fany_integrations.models import WEBHOOK_EVENTS

log = logging.getLogger("fany_integrations.events")


class WebhookDispatcherLike(Protocol):
    """Minimal dispatcher contract ``emit_event`` depends on."""

    async def dispatch_to_org(
        self,
        *,
        organization_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> list[Any]: ...


def validate_event(event_type: str) -> None:
    """Validate that ``event_type`` is a known webhook event (AGENTS_18 §2.4)."""
    if event_type not in WEBHOOK_EVENTS:
        raise ValueError(
            f"unknown webhook event {event_type!r}; allowed: {', '.join(WEBHOOK_EVENTS)}"
        )


async def emit_event(
    event_type: str,
    payload: dict[str, Any],
    *,
    dispatcher: WebhookDispatcherLike | None,
    organization_id: str | None = None,
) -> int:
    """Emit a webhook event to the dispatcher (AGENTS_18 §3).

    Returns the number of deliveries dispatched. ``dispatcher`` is optional so
    emitting services can call ``emit_event`` without a wired dispatcher
    (no-op; the event is logged but not delivered). ``organization_id`` is
    resolved from the payload when not supplied (AGENTS_18 §3 examples pass it
    in the payload).
    """
    validate_event(event_type)
    org_id = organization_id or payload.get("organization_id")
    if not org_id:
        log.warning(
            "webhook event %s skipped: no organization_id (payload=%s)",
            event_type,
            payload,
        )
        return 0
    if dispatcher is None:
        log.info("webhook event %s emitted (no dispatcher wired)", event_type)
        return 0
    deliveries = await dispatcher.dispatch_to_org(
        organization_id=str(org_id),
        event_type=event_type,
        payload=dict(payload),
    )
    return len(deliveries)


__all__ = ["WebhookDispatcherLike", "emit_event", "validate_event"]
