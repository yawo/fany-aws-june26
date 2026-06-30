"""FastAPI application for the settings service (AGENTS_13).

Exposes the AGENTS_13 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /settings                      Full preference envelope.
    PUT  /settings/notifications        Notifications section.
    PUT  /settings/analysis             Analysis defaults section.
    PUT  /settings/exports              Export formats section.
    PUT  /settings/appearance           Appearance section.

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08). The service is not exposed to the browser; the portal BFF
resolves the bearer token to a user id and forwards it as ``X-User-Id``.
"""

from __future__ import annotations

import os

from fastapi import FastAPI

from fany_settings.routes import register_routes
from fany_settings.storage import PreferenceStore, build_store


def _build_store() -> PreferenceStore:
    dsn = os.environ.get("SETTINGS_DATABASE_URL")
    return build_store(dsn=dsn)


def create_app(*, store: PreferenceStore | None = None) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("settings", ready_fn=lambda: True)
    app = base
    app.state.store = store

    def _store() -> PreferenceStore:
        if app.state.store is not None:
            return app.state.store  # type: ignore[no-any-return]
        s = _build_store()
        app.state.store = s
        return s

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "settings"}

    register_routes(app, store=_store())
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("SETTINGS_PORT", "8091")))
