"""FastAPI application for the notifications service (PLAN_ADDITION_1 §15).

Exposes the §15.3 surface:
    GET  /healthz /readyz                 Liveness + readiness (via fany_obs).
    GET  /notifications                   List notifications (paginated).
    POST /notifications/{id}/read         Mark a notification as read.
    POST /notifications/read-all          Mark all as read.
    GET  /notifications/unread-count       Unread count.
    GET  /notifications/preferences        Per-user notification preferences.
    PUT  /notifications/preferences        Update preferences (partial).
    POST /notifications/emit              Service-to-service fan-in (admin).

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16). The service is the single source of truth
for the per-user notification inbox; the billing service's ``NotificationSink``
fans ``billing.payment_failed`` + ``credit.low`` events into it (the documented
production seam the §15.3 ``/emit`` endpoint realises).
"""

from __future__ import annotations

import os
from typing import cast

from fastapi import FastAPI

from fany_notifications.routes import register_routes
from fany_notifications.services import NotificationService
from fany_notifications.settings import NotificationsSettings
from fany_notifications.storage import NotificationStore, build_store


def _build_store() -> NotificationStore:
    dsn = os.environ.get("NOTIFICATIONS_DATABASE_URL", "")
    return build_store(dsn=dsn)


def create_app(
    *,
    settings: NotificationsSettings | None = None,
    store: NotificationStore | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("notifications", ready_fn=lambda: True)
    app = base
    s = settings or NotificationsSettings()
    app.state.notifications_settings = s
    app.state.store = store

    def _store() -> NotificationStore:
        if app.state.store is not None:
            return cast(NotificationStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    notification_store = _store()
    service = NotificationService(notification_store)
    app.state.notifications_service = service

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "notifications"}

    register_routes(app, store=notification_store, service=service)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("NOTIFICATIONS_PORT", "8098")))


__all__ = ["app", "create_app"]
