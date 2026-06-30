"""Notification service layer (PLAN_ADDITION_1 §15).

A thin domain layer over the store so route handlers stay free of business
rules: preferences defaulting, in-app gating (a user who disabled in-app
notifications does not get a row in the inbox), and pagination defaults. The
service is the single seam the BFF + billing ``NotificationSink`` call into.
"""

from __future__ import annotations

import logging

from fany_notifications.models import (
    Notification,
    NotificationListResponse,
    NotificationPreferences,
    NotificationType,
    UpdateNotificationPreferencesRequest,
)
from fany_notifications.storage import NotificationStore

log = logging.getLogger("fany_notifications.service")


class NotificationService:
    """Notification inbox + preferences (PLAN_ADDITION_1 §15)."""

    def __init__(self, store: NotificationStore) -> None:
        self._store = store

    # ----------------------------------------------------------- preferences

    def get_preferences(self, *, user_id: str) -> NotificationPreferences:
        return self._store.get_preferences(user_id)

    def update_preferences(
        self,
        *,
        user_id: str,
        body: UpdateNotificationPreferencesRequest,
    ) -> NotificationPreferences:
        return self._store.update_preferences(
            user_id,
            email_enabled=body.email_enabled,
            in_app_enabled=body.in_app_enabled,
            preferences=body.preferences,
        )

    # ----------------------------------------------------------- notifications

    def emit(
        self,
        *,
        user_id: str,
        type: NotificationType,
        title: str,
        body: str,
        data: dict[str, object] | None = None,
    ) -> Notification | None:
        """Persist a notification to the inbox if the user allows in-app.

        Honours the §15.1 ``in_app_enabled`` toggle: a user who turned off
        in-app notifications gets no row (the email fan-out is a separate,
        future seam — §15 says "Email, in-app, and webhook notifications";
        v1 ships the in-app inbox + the persistence seam the email/webhook
        worker will read from). Returns ``None`` when in-app is disabled.
        """
        prefs = self._store.get_preferences(user_id)
        if not prefs.in_app_enabled:
            log.debug(
                "notification %s suppressed for user=%s (in_app_enabled=False)",
                type,
                user_id,
            )
            return None
        return self._store.create(
            user_id=user_id,
            type=type,
            title=title,
            body=body,
            data=data or {},
        )

    def list(
        self,
        *,
        user_id: str,
        page: int = 1,
        limit: int = 20,
    ) -> NotificationListResponse:
        rows, total = self._store.list(user_id=user_id, page=page, limit=limit)
        return NotificationListResponse(
            notifications=rows,
            total=total,
            unread=self._store.unread_count(user_id),
            page=page,
            limit=limit,
        )

    def mark_read(self, *, user_id: str, notification_id: str) -> Notification | None:
        return self._store.mark_read(user_id=user_id, notification_id=notification_id)

    def mark_all_read(self, *, user_id: str) -> int:
        return self._store.mark_all_read(user_id=user_id)

    def unread_count(self, *, user_id: str) -> int:
        return self._store.unread_count(user_id)


__all__ = ["NotificationService"]
