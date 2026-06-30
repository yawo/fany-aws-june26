"""Admin route registration (AGENTS_14 §2.3).

Each route module owns one admin resource (users / organizations / licenses /
features / audit / system). :func:`register_routes` attaches them all to the
FastAPI app built in :mod:`fany_admin.api.app`.
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI

from fany_admin.services import (
    AuditService,
    FeatureService,
    OrganizationService,
    UserService,
)
from fany_admin.services.audit_emitter import AuditEventSink, NullAuditEventSink
from fany_admin.storage import AdminStore


def register_routes(
    app: FastAPI,
    *,
    store: AdminStore,
    sink: AuditEventSink | None = None,
) -> None:
    """Attach the AGENTS_14 admin routes to ``app``."""
    audit_sink = sink or NullAuditEventSink()
    user_service = UserService(store, audit_sink)
    org_service = OrganizationService(store, audit_sink)
    feature_service = FeatureService(store, audit_sink)
    audit_service = AuditService(store)

    app.include_router(_users_router(user_service, store=store))
    app.include_router(_organizations_router(org_service, store=store))
    app.include_router(_licenses_router(org_service, store=store))
    app.include_router(_features_router(feature_service))
    app.include_router(_audit_router(audit_service))
    app.include_router(_system_router(store, org_service))


def _users_router(service: UserService, *, store: AdminStore) -> APIRouter:
    from fany_admin.routes.users import build_router

    return build_router(service, store=store)


def _organizations_router(service: OrganizationService, *, store: AdminStore) -> APIRouter:
    from fany_admin.routes.organizations import build_router

    return build_router(service, store=store)


def _licenses_router(service: OrganizationService, *, store: AdminStore) -> APIRouter:
    from fany_admin.routes.licenses import build_router

    return build_router(service, store=store)


def _features_router(service: FeatureService) -> APIRouter:
    from fany_admin.routes.features import build_router

    return build_router(service)


def _audit_router(service: AuditService) -> APIRouter:
    from fany_admin.routes.audit import build_router

    return build_router(service)


def _system_router(store: AdminStore, org_service: OrganizationService) -> APIRouter:
    from fany_admin.routes.system import build_router

    return build_router(store, org_service)


__all__ = ["register_routes"]
