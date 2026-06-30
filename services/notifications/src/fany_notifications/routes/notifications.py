"""Notification route handlers (PLAN_ADDITION_1 §15.3).

Exposes the §15.3 surface:
    GET  /notifications                list notifications (paginated)
    POST /notifications/{id}/read      mark as read
    POST /notifications/read-all       mark all as read
    GET  /notifications/unread-count    unread count

Plus the supporting surface the billing ``NotificationSink`` + admin
broadcasts fan into:
    GET  /notifications/preferences     per-user notification preferences
    PUT  /notifications/preferences     update preferences (partial)
    POST /notifications/emit            service-to-service fan-in (admin only)

The service is never exposed to the browser; the portal BFF resolves the
bearer token to a principal and forwards it as ``X-User-Id`` / ``X-User-Role``
/ ``X-User-Org`` (the same scoping seam the admin/billing/teams services use).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from fany_notifications.auth import (
    NotificationsPrincipal,
    require_admin,
    require_principal,
)
from fany_notifications.models import (
    CreateNotificationRequest,
    UpdateNotificationPreferencesRequest,
)
from fany_notifications.services import NotificationService


def build_router(service: NotificationService) -> APIRouter:
    router = APIRouter(prefix="/notifications", tags=["notifications"])

    @router.get("")
    async def list_notifications(
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        response = service.list(user_id=principal.user_id, page=page, limit=limit)
        return response.model_dump(mode="json")

    @router.get("/unread-count")
    async def unread_count(
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        return {"unread": service.unread_count(user_id=principal.user_id)}

    @router.post("/read-all")
    async def read_all(
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        marked = service.mark_all_read(user_id=principal.user_id)
        return {"success": True, "marked": marked}

    @router.post("/{notification_id}/read")
    async def mark_read(
        notification_id: str,
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        notification = service.mark_read(user_id=principal.user_id, notification_id=notification_id)
        if notification is None:
            raise HTTPException(status_code=404, detail="notification not found")
        return notification.model_dump(mode="json")

    @router.get("/preferences")
    async def get_preferences(
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        prefs = service.get_preferences(user_id=principal.user_id)
        return prefs.model_dump(mode="json")

    @router.put("/preferences")
    async def update_preferences(
        body: UpdateNotificationPreferencesRequest,
        principal: Annotated[NotificationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        prefs = service.update_preferences(user_id=principal.user_id, body=body)
        return prefs.model_dump(mode="json")

    @router.post("/emit", status_code=201)
    async def emit(
        body: CreateNotificationRequest,
        principal: Annotated[NotificationsPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        # Service-to-service fan-in (billing ``NotificationSink`` + admin
        # system broadcasts). Admin-only at the API boundary; the production
        # upgrade adds a service-to-service token (mirrors AGENTS_18 API-key
        # middleware). The notification is only persisted if the recipient has
        # in-app notifications enabled (§15.1 ``in_app_enabled`` toggle).
        notification = service.emit(
            user_id=body.user_id,
            type=body.type,
            title=body.title,
            body=body.body,
            data=body.data,
        )
        if notification is None:
            return {"success": True, "persisted": False}
        return {"success": True, "persisted": True, "id": notification.id}

    return router


__all__ = ["build_router"]
