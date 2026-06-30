"""Notification route registration (PLAN_ADDITION_1 §15.3)."""

from __future__ import annotations

from fastapi import FastAPI

from fany_notifications.services import NotificationService
from fany_notifications.storage import NotificationStore


def register_routes(
    app: FastAPI,
    *,
    store: NotificationStore,
    service: NotificationService,
) -> None:
    """Attach the §15.3 notification routes to ``app``."""
    from fany_notifications.routes.notifications import build_router

    app.include_router(build_router(service))


__all__ = ["register_routes"]
