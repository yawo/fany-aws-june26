"""Notification store backends (PLAN_ADDITION_1 §15.1).

:class:`InMemoryNotificationStore` is hermetic: thread-safe, seeds the
documented default notification preferences so the service is fully
functional without a live postgres (mirrors the AGENTS_13/14/15/16
hermetic-by-default posture). The in-memory store keeps notifications in
reverse-chronological insertion order so ``GET /notifications`` returns newest
first without a sort.

:class:`PostgresNotificationStore` is production; constructed lazily from
``NOTIFICATIONS_DATABASE_URL`` so the service boots without the container (the
API falls back to the in-memory store in dev). Schema lives in
``infra/init/notifications_schema.sql``.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from typing import Any, cast

from fany_config import new_id

from fany_notifications.models import (
    Notification,
    NotificationPreferences,
    NotificationType,
)
from fany_notifications.storage.types import NotificationStore

log = logging.getLogger("fany_notifications.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


#: Default per-user notification preferences (mirrors the §15.1 DB insert
#: defaults: email + in-app enabled, empty ``preferences`` JSONB).
DEFAULT_PREFERENCES: NotificationPreferences = NotificationPreferences()


class InMemoryNotificationStore:
    """Process-local notification store for tests + dev (thread-safe).

    The first ``get_preferences`` for an unseen user materialises the
    documented defaults, exactly like the ``DEFAULT '{}'`` JSONB columns would
    on ``INSERT``. Notifications are kept newest-first so the list endpoint
    returns them in reverse-chronological order without a sort pass.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._preferences: dict[str, NotificationPreferences] = {}
        self._by_user: dict[str, list[Notification]] = {}
        self._by_id: dict[str, Notification] = {}

    # ----------------------------------------------------------- preferences

    def get_preferences(self, user_id: str) -> NotificationPreferences:
        with self._lock:
            return self._preferences.get(user_id, DEFAULT_PREFERENCES.model_copy(deep=True))

    def update_preferences(
        self,
        user_id: str,
        *,
        email_enabled: bool | None = None,
        in_app_enabled: bool | None = None,
        preferences: dict[str, object] | None = None,
    ) -> NotificationPreferences:
        with self._lock:
            current = self._preferences.get(user_id, DEFAULT_PREFERENCES.model_copy(deep=True))
            merged = current.model_copy(deep=True)
            if email_enabled is not None:
                merged.email_enabled = email_enabled
            if in_app_enabled is not None:
                merged.in_app_enabled = in_app_enabled
            if preferences is not None:
                merged.preferences = {
                    **merged.preferences,
                    **preferences,
                }
            self._preferences[user_id] = merged
            return merged

    # ----------------------------------------------------------- notifications

    def create(
        self,
        *,
        user_id: str,
        type: NotificationType,
        title: str,
        body: str,
        data: dict[str, object],
    ) -> Notification:
        with self._lock:
            notification = Notification(
                id=new_id(),
                user_id=user_id,
                type=type,
                title=title,
                body=body,
                data=data,
                read_at=None,
                emailed_at=None,
                created_at=_now(),
            )
            self._by_id[notification.id] = notification
            # Newest-first: insert at the head of the per-user list.
            self._by_user.setdefault(user_id, []).insert(0, notification)
            return notification

    def list(
        self,
        *,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[Notification], int]:
        with self._lock:
            rows = self._by_user.get(user_id, [])
            total = len(rows)
            start = max(0, (page - 1) * limit)
            end = start + limit
            return list(rows[start:end]), total

    def get(self, notification_id: str) -> Notification | None:
        with self._lock:
            return self._by_id.get(notification_id)

    def mark_read(self, *, user_id: str, notification_id: str) -> Notification | None:
        with self._lock:
            notification = self._by_id.get(notification_id)
            if notification is None or notification.user_id != user_id:
                return None
            if notification.read_at is None:
                notification = notification.model_copy(update={"read_at": _now()})
                self._by_id[notification_id] = notification
                self._relink(notification)
            return notification

    def mark_all_read(self, *, user_id: str) -> int:
        with self._lock:
            rows = self._by_user.get(user_id, [])
            count = 0
            new_rows: list[Notification] = []
            for row in rows:
                if row.read_at is None:
                    row = row.model_copy(update={"read_at": _now()})
                    self._by_id[row.id] = row
                    count += 1
                new_rows.append(row)
            self._by_user[user_id] = new_rows
            return int(count)

    def unread_count(self, user_id: str) -> int:
        with self._lock:
            return sum(1 for n in self._by_user.get(user_id, []) if n.read_at is None)

    def close(self) -> None:
        with self._lock:
            self._preferences.clear()
            self._by_user.clear()
            self._by_id.clear()

    def _relink(self, notification: Notification) -> None:
        """Keep the per-user list in sync after a notification is mutated."""
        rows = self._by_user.get(notification.user_id)
        if not rows:
            return
        for idx, row in enumerate(rows):
            if row.id == notification.id:
                rows[idx] = notification
                return


class PostgresNotificationStore:
    """Production notification store backed by postgres (§15.1).

    Constructed lazily from the ``NOTIFICATIONS_DATABASE_URL`` so the service
    boots without a live postgres (the API falls back to the in-memory store
    in dev). Schema lives in ``infra/init/notifications_schema.sql``; writes
    are UPSERTs for preferences + plain inserts for notifications.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def get_preferences(self, user_id: str) -> NotificationPreferences:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT email_enabled, in_app_enabled, preferences
                   FROM notification_preferences WHERE user_id = %s""",
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return DEFAULT_PREFERENCES.model_copy(deep=True)
        return NotificationPreferences(
            email_enabled=bool(row[0]),
            in_app_enabled=bool(row[1]),
            preferences=_loads(row[2]),
        )

    def update_preferences(
        self,
        user_id: str,
        *,
        email_enabled: bool | None = None,
        in_app_enabled: bool | None = None,
        preferences: dict[str, object] | None = None,
    ) -> NotificationPreferences:  # pragma: no cover - integration only
        current = self.get_preferences(user_id)
        merged_email = current.email_enabled if email_enabled is None else email_enabled
        merged_in_app = current.in_app_enabled if in_app_enabled is None else in_app_enabled
        merged_prefs = dict(current.preferences)
        if preferences is not None:
            merged_prefs.update(preferences)
        prefs = NotificationPreferences(
            email_enabled=merged_email,
            in_app_enabled=merged_in_app,
            preferences=merged_prefs,
        )
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO notification_preferences
                   (user_id, email_enabled, in_app_enabled, preferences)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE SET
                     email_enabled = EXCLUDED.email_enabled,
                     in_app_enabled = EXCLUDED.in_app_enabled,
                     preferences = EXCLUDED.preferences,
                     updated_at = NOW()""",
                (
                    user_id,
                    prefs.email_enabled,
                    prefs.in_app_enabled,
                    json.dumps(prefs.preferences),
                ),
            )
            conn.commit()
        return prefs

    def create(
        self,
        *,
        user_id: str,
        type: NotificationType,
        title: str,
        body: str,
        data: dict[str, object],
    ) -> Notification:  # pragma: no cover - integration only
        notification = Notification(
            id=new_id(),
            user_id=user_id,
            type=type,
            title=title,
            body=body,
            data=data,
            read_at=None,
            emailed_at=None,
            created_at=_now(),
        )
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO notifications
                   (id, user_id, type, title, body, data, read_at, emailed_at, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, NULL, NULL, %s)""",
                (
                    notification.id,
                    notification.user_id,
                    notification.type,
                    notification.title,
                    notification.body,
                    json.dumps(notification.data),
                    notification.created_at,
                ),
            )
            conn.commit()
        return notification

    def list(
        self,
        *,
        user_id: str,
        page: int,
        limit: int,
    ) -> tuple[list[Notification], int]:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, user_id, type, title, body, data, read_at, emailed_at, created_at
                   FROM notifications WHERE user_id = %s
                   ORDER BY created_at DESC LIMIT %s OFFSET %s""",
                (user_id, limit, (page - 1) * limit),
            )
            rows = cur.fetchall()
            cur.execute("SELECT COUNT(*) FROM notifications WHERE user_id = %s", (user_id,))
            total = int(cur.fetchone()[0])
        notifications = [_row_to_notification(r) for r in rows]
        return notifications, total

    def get(self, notification_id: str) -> Notification | None:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, user_id, type, title, body, data, read_at, emailed_at, created_at
                   FROM notifications WHERE id = %s""",
                (notification_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return _row_to_notification(row)

    def mark_read(
        self, *, user_id: str, notification_id: str
    ) -> Notification | None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE notifications SET read_at = NOW()
                   WHERE id = %s AND user_id = %s AND read_at IS NULL""",
                (notification_id, user_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return self.get(notification_id) if self.get(notification_id) is not None else None
            conn.commit()
        notification = self.get(notification_id)
        assert notification is not None
        return notification

    def mark_all_read(self, *, user_id: str) -> int:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE notifications SET read_at = NOW()
                   WHERE user_id = %s AND read_at IS NULL""",
                (user_id,),
            )
            count = cur.rowcount
            conn.commit()
        return int(count)

    def unread_count(self, user_id: str) -> int:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id = %s AND read_at IS NULL",
                (user_id,),
            )
            return int(cur.fetchone()[0])

    def close(self) -> None:  # pragma: no cover - integration only
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def _loads(raw: Any) -> dict[str, Any]:
    """Normalise a JSONB cell into a dict (str -> json, already-dict passthrough)."""
    if raw is None:
        return {}
    if isinstance(raw, str):
        loaded = json.loads(raw)
        return cast(dict[str, Any], loaded)
    return cast(dict[str, Any], raw)


def _row_to_notification(row: Any) -> Notification:
    return Notification(
        id=str(row[0]),
        user_id=str(row[1]),
        type=cast(NotificationType, row[2]),
        title=str(row[3]),
        body=str(row[4]),
        data=_loads(row[5]),
        read_at=str(row[6]) if row[6] is not None else None,
        emailed_at=str(row[7]) if row[7] is not None else None,
        created_at=str(row[8]),
    )


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> NotificationStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/16).
    """
    if use_memory or not dsn:
        return InMemoryNotificationStore()
    return PostgresNotificationStore(dsn)


__all__ = [
    "DEFAULT_PREFERENCES",
    "InMemoryNotificationStore",
    "PostgresNotificationStore",
    "build_store",
]
