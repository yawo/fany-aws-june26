"""Preference route handlers (AGENTS_13).

The :func:`register_routes` helper attaches the ``GET /settings`` +
``PUT /settings/<section>`` handlers to a FastAPI app. Each PUT accepts the
section model body (so FastAPI returns 422 on invalid enum values) and merges
the supplied fields over the persisted section so partial updates keep the
documented defaults for any omitted field.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException

from fany_settings.models import (
    AnalysisDefaults,
    Appearance,
    ExportFormats,
    Notifications,
    Preferences,
)
from fany_settings.storage import PreferenceStore

_USER_HEADER = "X-User-Id"


def _user_id(x_user_id: str | None) -> str:
    """Resolve the principal the BFF stamped on the request.

    The settings service is never exposed to the browser; the portal BFF
    resolves the bearer token to a user id and forwards it as ``X-User-Id``.
    A missing header is a 401 so the contract is honest about the missing
    principal (mirrors the AGENTS_12 dashboard ``X-Principal-Id`` requirement).
    """
    if not x_user_id:
        raise HTTPException(
            status_code=401,
            detail="settings requires X-User-Id (set by the portal BFF)",
        )
    return x_user_id


def register_routes(
    app: FastAPI,
    *,
    store: PreferenceStore,
) -> None:
    """Attach the AGENTS_13 preference routes to ``app``."""

    @app.get("/settings", response_model=Preferences)
    async def get_settings(
        x_user_id: Annotated[str | None, Header(alias=_USER_HEADER)] = None,
    ) -> Preferences:
        user_id = _user_id(x_user_id)
        return store.get(user_id)

    @app.put("/settings/notifications")
    async def put_notifications(
        body: Notifications,
        x_user_id: Annotated[str | None, Header(alias=_USER_HEADER)] = None,
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        store.update_section(user_id, "notifications", body.model_dump())
        return {"success": True}

    @app.put("/settings/analysis")
    async def put_analysis(
        body: AnalysisDefaults,
        x_user_id: Annotated[str | None, Header(alias=_USER_HEADER)] = None,
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        store.update_section(user_id, "analysis_defaults", body.model_dump())
        return {"success": True}

    @app.put("/settings/exports")
    async def put_exports(
        body: ExportFormats,
        x_user_id: Annotated[str | None, Header(alias=_USER_HEADER)] = None,
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        store.update_section(user_id, "export_formats", body.model_dump())
        return {"success": True}

    @app.put("/settings/appearance")
    async def put_appearance(
        body: Appearance,
        x_user_id: Annotated[str | None, Header(alias=_USER_HEADER)] = None,
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        store.update_section(user_id, "appearance", body.model_dump())
        return {"success": True}


__all__ = ["register_routes"]
