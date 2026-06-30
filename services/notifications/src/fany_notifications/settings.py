"""Notification service settings (PLAN_ADDITION_1 §15).

Env-driven; deliberately does not import ``fany_config.Settings`` (which
requires DB/MinIO creds the notifications service does not own) so the
notifications service stays focused on the inbox + preferences. The shared
``ULID`` + ``new_id`` helpers come from ``fany_config`` so ids stay canonical
across the platform.

Hermetic by default: when ``NOTIFICATIONS_DATABASE_URL`` is unset the
:class:`InMemoryNotificationStore` is used so the service + tests boot
without a live postgres (mirrors AGENTS_08/13/14/15/16).
"""

from __future__ import annotations

import os


class NotificationsSettings:
    """Env-driven notification service settings.

    Each field reads the environment at construction time; the constructor
    accepts overrides so tests can pin a value without touching ``os.environ``.
    """

    def __init__(
        self,
        *,
        database_url: str | None = None,
    ) -> None:
        self.database_url = (
            database_url
            if database_url is not None
            else (os.environ.get("NOTIFICATIONS_DATABASE_URL", ""))
        )


__all__ = ["NotificationsSettings"]
