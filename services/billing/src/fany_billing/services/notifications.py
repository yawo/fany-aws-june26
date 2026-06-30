"""Billing notification emitter (AGENTS_16 §2.10).

AGENTS_16 §2.10 lists the billing events that emit notifications: payment
failure (``billing.payment_failed``) and low credit (``credit.low``). The
emitter is best-effort: a failed publish (no live notification sink) is
logged but never crashes the billing action (mirrors the
``NullAuditEventSink`` posture used across fany).

v1 ships the ``NullNotificationSink`` (hermetic) + the
``HttpNotificationSink`` (production) pointed at the standalone notifications
service (PLAN_ADDITION_1 §15) ``POST /notifications/emit`` endpoint. The local
``billing_accounts`` row + ``billing_history`` row are the source of truth;
the notification is a fan-out into the per-user inbox the notifications service
owns.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

log = logging.getLogger("fany_billing.notifications")


class NotificationSink(Protocol):
    """Sink for billing notification fan-out (AGENTS_16 §2.10)."""

    def emit(
        self,
        *,
        user_id: str | None,
        type: str,
        title: str,
        body: str,
    ) -> None: ...


class NullNotificationSink:
    """No-op sink for hermetic tests (no live notification service)."""

    def emit(
        self,
        *,
        user_id: str | None,
        type: str,
        title: str,
        body: str,
    ) -> None:
        log.debug("notification(%s) for user=%s: %s", type, user_id, title)
        return None


class HttpNotificationSink:
    """Publishes billing notifications over HTTP into the notifications service.

    Points at the standalone notifications service (PLAN_ADDITION_1 §15)
    ``POST /notifications/emit`` endpoint. The endpoint is admin-gated at the
    API boundary; the production upgrade adds a service-to-service token
    (mirrors the AGENTS_18 API-key middleware) so the billing service is not
    trusted as an admin principal. The ``/emit`` contract is the documented
    production seam and is stable.
    """

    def __init__(
        self,
        base_url: str,
        *,
        admin_user_id: str = "fany-billing-internal",
        timeout: float = 5.0,
    ) -> None:  # pragma: no cover - integration only
        self._base_url = base_url.rstrip("/")
        self._admin_user_id = admin_user_id
        self._timeout = timeout
        self._client: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.Client(base_url=self._base_url, timeout=self._timeout)
        return self._client

    def emit(
        self,
        *,
        user_id: str | None,
        type: str,
        title: str,
        body: str,
    ) -> None:  # pragma: no cover - integration
        if not user_id:
            return
        try:
            client = self._connect()
            resp = client.post(
                "/notifications/emit",
                json={
                    "user_id": user_id,
                    "type": type,
                    "title": title,
                    "body": body,
                },
                headers={
                    "X-User-Id": self._admin_user_id,
                    "X-User-Role": "admin",
                },
            )
            resp.raise_for_status()
        except Exception as exc:
            log.warning("billing notification %r failed: %s", type, exc)


def emit_notification(
    sink: NotificationSink,
    *,
    user_id: str | None,
    type: str,
    title: str,
    body: str,
) -> None:
    """Emit a billing notification (best-effort; never raises)."""
    try:
        sink.emit(user_id=user_id, type=type, title=title, body=body)
    except Exception as exc:
        log.warning("billing notification %r failed: %s", type, exc)


__all__ = [
    "HttpNotificationSink",
    "NullNotificationSink",
    "NotificationSink",
    "emit_notification",
]
