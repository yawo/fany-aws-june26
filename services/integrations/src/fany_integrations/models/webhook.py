"""Webhook models (AGENTS_18 §2.2 + §2.3).

``Webhook`` mirrors the ``webhooks`` table; ``WebhookDelivery`` mirrors
``webhook_deliveries``. The models round-trip through both the in-memory store
(hermetic tests) and the postgres backend (production; schema in
``infra/init/integrations_schema.sql``).
"""

from __future__ import annotations

from typing import Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

#: Webhook event types the platform emits (AGENTS_18 §2.4). Mirrors the table
#: in §2.4 so the dispatcher filters active webhooks by event subscription.
WEBHOOK_EVENTS: tuple[str, ...] = (
    "analysis.completed",
    "analysis.failed",
    "flag.detected",
    "deal.created",
    "deal.status_changed",
    "document.uploaded",
    "credit.low",
    "pipeline.completed",  # ponytail: stub for Year 2
)


class Webhook(BaseModel):
    """One row from ``webhooks`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    name: str
    url: str
    secret: str
    events: list[str] = Field(default_factory=list)
    enabled: bool = True
    last_triggered_at: str | None = None
    last_status: int | None = None
    failure_count: int = 0
    created_at: str
    updated_at: str


class CreateWebhookRequest(BaseModel):
    """Body of ``POST /settings/webhooks`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=500)
    events: list[str] = Field(min_length=1)
    secret: str | None = Field(default=None, max_length=255)


class CreateWebhookResponse(BaseModel):
    """Response of ``POST /settings/webhooks`` (returns the secret once)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    secret: str


class UpdateWebhookRequest(BaseModel):
    """Body of ``PUT /settings/webhooks/{id}`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=500)
    events: list[str] = Field(min_length=1)
    enabled: bool = True


class WebhookListItem(BaseModel):
    """One row of ``GET /settings/webhooks`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    url: str
    events: list[str]
    enabled: bool
    last_triggered_at: str | None = None
    last_status: int | None = None
    failure_count: int = 0


class WebhookListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    webhooks: list[WebhookListItem]


DeliveryStatus = str  # "success" | "failed" | "pending"


class WebhookDelivery(BaseModel):
    """One row from ``webhook_deliveries`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    webhook_id: ULID
    event_type: str
    payload: dict[str, Any]
    response_status: int | None = None
    response_body: str | None = None
    delivered_at: str | None = None
    attempts: int = 1
    next_retry_at: str | None = None
    error_message: str | None = None
    created_at: str


class WebhookDeliveryListItem(BaseModel):
    """One row of ``GET /settings/webhooks/{id}/deliveries``."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    event_type: str
    status: DeliveryStatus
    response_status: int | None = None
    delivered_at: str | None = None
    attempts: int


class WebhookDeliveryListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deliveries: list[WebhookDeliveryListItem]
    total: int


class WebhookTestResponse(BaseModel):
    """Response of ``POST /settings/webhooks/{id}/test``."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    response_status: int | None = None
    error: str | None = None


__all__ = [
    "CreateWebhookRequest",
    "CreateWebhookResponse",
    "DeliveryStatus",
    "UpdateWebhookRequest",
    "WEBHOOK_EVENTS",
    "Webhook",
    "WebhookDelivery",
    "WebhookDeliveryListItem",
    "WebhookDeliveryListResponse",
    "WebhookListItem",
    "WebhookListResponse",
    "WebhookTestResponse",
]
