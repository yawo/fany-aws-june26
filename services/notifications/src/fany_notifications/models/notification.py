"""Notification models (PLAN_ADDITION_1 §15).

Mirrors the ``notifications`` + ``notification_preferences`` tables seeded by
``infra/init/notifications_schema.sql``: the in-memory store (hermetic tests)
+ postgres backend (production) both round-trip through these models. The
notification type vocabulary is the closed §15.2 set so a writer cannot emit
an unlisted type.
"""

from __future__ import annotations

from typing import Any, Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

#: Closed notification type vocabulary (§15.2). A writer emitting anything
#: outside this set is a programming error, not a user input.
NotificationType = Literal[
    "analysis.completed",
    "analysis.preliminary_ready",  # AGENTS_23: partial answer before the full run finishes
    "deal.delta_ready",  # AGENTS_23: incremental re-run produced a delta memo
    "flag.detected",
    "deal.invited",
    "team.invited",
    "credit.low",
    "credit.expiring",  # AGENTS_29.2: unused retainer credits expire at period end
    "margin.guard_breached",  # AGENTS_28: a run's LLM spend ate too much of its price
    "billing.payment_failed",
    "billing.renewal",
    "system.maintenance",
]

#: The §15.2 type -> channels matrix (email + in-app for every v1 type).
NOTIFICATION_CHANNELS: dict[NotificationType, tuple[bool, bool]] = {
    "analysis.completed": (True, True),
    "analysis.preliminary_ready": (False, True),  # in-app only; not worth an email
    "deal.delta_ready": (True, True),
    "flag.detected": (True, True),
    "deal.invited": (True, True),
    "team.invited": (True, True),
    "credit.low": (True, True),
    "credit.expiring": (True, True),
    "margin.guard_breached": (True, True),
    "billing.payment_failed": (True, True),
    "billing.renewal": (True, True),
    "system.maintenance": (True, True),
}


class Notification(BaseModel):
    """One row from the ``notifications`` table (§15.1)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    user_id: ULID
    type: NotificationType
    title: str
    body: str
    data: dict[str, Any] = Field(default_factory=dict)
    read_at: str | None = None
    emailed_at: str | None = None
    created_at: str


class CreateNotificationRequest(BaseModel):
    """Body of ``POST /notifications/emit`` (service-to-service fan-in)."""

    model_config = ConfigDict(extra="forbid")

    user_id: ULID
    type: NotificationType
    title: str
    body: str
    data: dict[str, Any] = Field(default_factory=dict)


class NotificationPreferences(BaseModel):
    """One row from the ``notification_preferences`` table (§15.1)."""

    model_config = ConfigDict(extra="forbid")

    email_enabled: bool = True
    in_app_enabled: bool = True
    preferences: dict[str, Any] = Field(default_factory=dict)


class UpdateNotificationPreferencesRequest(BaseModel):
    """Body of ``PUT /notifications/preferences`` (partial update)."""

    model_config = ConfigDict(extra="forbid")

    email_enabled: bool | None = None
    in_app_enabled: bool | None = None
    preferences: dict[str, Any] | None = None


class NotificationListResponse(BaseModel):
    """``GET /notifications`` (paginated) (§15.3)."""

    model_config = ConfigDict(extra="forbid")

    notifications: list[Notification]
    total: int
    unread: int
    page: int
    limit: int


class UnreadCountResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unread: int


__all__ = [
    "CreateNotificationRequest",
    "NOTIFICATION_CHANNELS",
    "Notification",
    "NotificationListResponse",
    "NotificationPreferences",
    "NotificationType",
    "UnreadCountResponse",
    "UpdateNotificationPreferencesRequest",
]
