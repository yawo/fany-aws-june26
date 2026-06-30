"""Notification store protocol (PLAN_ADDITION_1 §15.1).

The store owns the ``notification_preferences`` + ``notifications`` tables. The
``users`` table is owned by the auth service (AGENTS_15); the notifications
store reads user ids through the rows it owns (mirrors the AGENTS_16 billing
store posture: hermetic in-memory so the service is usable without a live
auth service).

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16). The postgres backend is constructed lazily so
the service boots without the container; schema lives in
``infra/init/notifications_schema.sql``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from fany_notifications.models import (
    Notification,
    NotificationPreferences,
    NotificationType,
)


@runtime_checkable
class NotificationStore(Protocol):
    """Persistence for per-user notification preferences + the inbox."""

    # --- preferences -----------------------------------------------------
    def get_preferences(self, user_id: str) -> NotificationPreferences: ...

    def update_preferences(
        self,
        user_id: str,
        *,
        email_enabled: bool | None = None,
        in_app_enabled: bool | None = None,
        preferences: dict[str, object] | None = None,
    ) -> NotificationPreferences: ...

    # --- notifications ---------------------------------------------------
    def create(
        self,
        *,
        user_id: str,
        type: NotificationType,
        title: str,
        body: str,
        data: dict[str, object],
    ) -> Notification: ...

    def list(
        self,
        *,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[Notification], int]: ...

    def get(self, notification_id: str) -> Notification | None: ...

    def mark_read(self, *, user_id: str, notification_id: str) -> Notification | None: ...

    def mark_all_read(self, *, user_id: str) -> int: ...

    def unread_count(self, user_id: str) -> int: ...

    def close(self) -> None: ...


__all__ = ["NotificationStore"]
