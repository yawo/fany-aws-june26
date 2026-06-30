"""Notification store (PLAN_ADDITION_1 §15.1).

Two backends, mirroring the AGENTS_08/13/14/15/16 store pattern:
  - :class:`InMemoryNotificationStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresNotificationStore` — production (schema in
    ``infra/init/notifications_schema.sql``); constructed lazily so the
    service boots without the container.
"""

from fany_notifications.storage.repository import (
    DEFAULT_PREFERENCES,
    InMemoryNotificationStore,
    PostgresNotificationStore,
    build_store,
)
from fany_notifications.storage.types import NotificationStore

__all__ = [
    "DEFAULT_PREFERENCES",
    "InMemoryNotificationStore",
    "NotificationStore",
    "PostgresNotificationStore",
    "build_store",
]
