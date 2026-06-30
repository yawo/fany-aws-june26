"""FastAPI application for the admin service (AGENTS_14).

Exposes the AGENTS_14 surface:
    GET  /healthz /readyz                 Liveness + readiness (via fany_obs).
    GET  /admin/users                     Paginated user list + filters.
    POST /admin/users/invite              Invite a new (pending) user.
    PUT  /admin/users/{id}/role           Change a user's role.
    PUT  /admin/users/{id}/status         Activate / deactivate.
    POST /admin/users/{id}/reset-password Reset password (mock in tests).
    POST /admin/users/bulk-deactivate     Bulk deactivate.
    GET  /admin/users/export              CSV export.
    GET  /admin/organizations             Paginated org list + tier filter.
    POST /admin/organizations             Create org.
    PUT  /admin/organizations/{id}        Rename org.
    PUT  /admin/organizations/{id}/credits Adjust credits (set/add/subtract).
    PUT  /admin/organizations/{id}/tier   Change license tier.
    GET  /admin/organizations/{id}/users  Org's users.
    GET  /admin/organizations/{id}/deals  Org's deals.
    GET  /admin/licenses/tiers           License tier configurations.
    PUT  /admin/licenses/tiers/{name}     Update tier config.
    GET  /admin/features                  Feature flags + override counts.
    PUT  /admin/features/{id}             Toggle global + rollout %.
    PUT  /admin/features/{id}/orgs/{org}  Per-org override.
    DELETE /admin/features/{id}/orgs/{org} Remove per-org override.
    GET  /admin/audit-logs                Filterable admin audit logs.
    GET  /admin/audit-logs/stream         SSE stream of audit logs.
    GET  /admin/audit-logs/export         CSV export.
    GET  /admin/system/status             Service health grid.
    GET  /admin/system/storage            Storage usage.
    PUT  /admin/system/maintenance        Toggle maintenance mode.
    GET  /admin/system/maintenance        Current maintenance state.
    GET  /admin/system/llm-providers      LLM provider health.

All ``/admin/*`` endpoints require the ``admin`` role (AGENTS_14 §3). The
admin service is never exposed to the browser; the portal BFF resolves the
bearer token to a principal, looks up the role, and forwards it as
``X-User-Id`` / ``X-User-Role`` headers (mirrors the AGENTS_12/13 scoping
pattern). When maintenance mode is on, non-admin callers are blocked.

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13).
"""

from __future__ import annotations

import os
from typing import cast

from fastapi import FastAPI
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from fany_admin.routes import register_routes
from fany_admin.services.audit_emitter import (
    AuditEventSink,
    HttpAuditEventSink,
    NullAuditEventSink,
)
from fany_admin.storage import AdminStore, build_store


def _build_store() -> AdminStore:
    dsn = os.environ.get("ADMIN_DATABASE_URL")
    store = build_store(dsn=dsn)
    return cast("AdminStore", store)


def _build_sink() -> AuditEventSink:
    base = os.environ.get("AUDIT_BASE_URL")
    if not base:
        return NullAuditEventSink()
    return HttpAuditEventSink(base)


def create_app(
    *,
    store: AdminStore | None = None,
    sink: AuditEventSink | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("admin", ready_fn=lambda: True)
    app = base
    app.state.store = store
    app.state.sink = sink

    def _store() -> AdminStore:
        if app.state.store is not None:
            return cast("AdminStore", app.state.store)
        s = _build_store()
        app.state.store = s
        return s

    def _sink() -> AuditEventSink:
        if app.state.sink is not None:
            return cast("AuditEventSink", app.state.sink)
        sk = _build_sink()
        app.state.sink = sk
        return sk

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "admin"}

    @app.middleware("http")
    async def maintenance_gate(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # AGENTS_14 §8: "Maintenance mode blocks non-admin access". When
        # maintenance is on, every /admin/* endpoint is closed to non-admin
        # callers (503) so the platform reads "down for maintenance" to
        # analysts while admins keep working. The toggle endpoint itself
        # stays reachable so an admin can always turn maintenance back off.
        path = request.url.path
        if path.startswith("/admin/") and path.rstrip("/") != "/admin/system/maintenance":
            store_now = _store()
            try:
                on = store_now.is_maintenance_enabled()
            except Exception:
                on = False
            if on and request.headers.get("X-User-Role") != "admin":
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": "Fany is in maintenance mode; please retry later.",
                        "maintenance": True,
                    },
                    headers={"Retry-After": "300"},
                )
        response = await call_next(request)
        return response

    register_routes(app, store=_store(), sink=_sink())
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("ADMIN_PORT", "8092")))


__all__ = ["create_app", "app"]
