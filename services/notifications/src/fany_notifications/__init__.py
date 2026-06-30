"""fany-notifications: notification service (PLAN_ADDITION_1 §15).

Owns the per-user notification inbox + preferences: the ``notifications`` +
``notification_preferences`` tables (§15.1), the closed §15.2 notification
type vocabulary, and the §15.3 endpoints. The billing service's
``NotificationSink`` fans billing events (``billing.payment_failed``,
``credit.low``) into this service; admin broadcasts use the same ``/emit``
seam for ``system.maintenance``.

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16).

Public surface:
    create_app              — FastAPI app (``/notifications/*``).
    NotificationsSettings   — env-driven notification service settings.
    NotificationStore       — notification persistence protocol.
    InMemoryNotificationStore — hermetic tests + dev backend (seeds defaults).
    PostgresNotificationStore — production backend (lazy; schema in
                                  ``infra/init/notifications_schema.sql``).
    NotificationService     — inbox + preferences domain layer.
    NotificationsPrincipal  — principal resolved from BFF-stamped headers.
    require_principal       — per-request auth dependency.
    require_admin           — admin-only dependency (system broadcasts).
    NotificationType        — closed §15.2 notification type vocabulary.
    Notification / NotificationPreferences — Pydantic row models.
"""

from __future__ import annotations

from fany_notifications.api import create_app
from fany_notifications.auth import (
    NotificationsPrincipal,
    require_admin,
    require_principal,
)
from fany_notifications.models import (
    NOTIFICATION_CHANNELS,
    CreateNotificationRequest,
    Notification,
    NotificationListResponse,
    NotificationPreferences,
    NotificationType,
    UnreadCountResponse,
    UpdateNotificationPreferencesRequest,
)
from fany_notifications.services import NotificationService
from fany_notifications.settings import NotificationsSettings
from fany_notifications.storage import (
    DEFAULT_PREFERENCES,
    InMemoryNotificationStore,
    NotificationStore,
    PostgresNotificationStore,
    build_store,
)

__all__ = [
    "CreateNotificationRequest",
    "DEFAULT_PREFERENCES",
    "InMemoryNotificationStore",
    "NOTIFICATION_CHANNELS",
    "Notification",
    "NotificationListResponse",
    "NotificationPreferences",
    "NotificationService",
    "NotificationStore",
    "NotificationType",
    "NotificationsPrincipal",
    "NotificationsSettings",
    "PostgresNotificationStore",
    "UnreadCountResponse",
    "UpdateNotificationPreferencesRequest",
    "build_store",
    "create_app",
    "require_admin",
    "require_principal",
]
