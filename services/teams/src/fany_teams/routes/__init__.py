"""Teams route registration (AGENTS_17 §2.3).

Each route module owns one teams surface (teams / members / deals /
permissions). :func:`register_routes` attaches them all to the FastAPI app
built in :mod:`fany_teams.api.app`.
"""

from __future__ import annotations

from fastapi import FastAPI

from fany_teams.services import MembershipService, PermissionResolver, TeamService
from fany_teams.storage import TeamsStore


def register_routes(
    app: FastAPI,
    *,
    store: TeamsStore,
    teams: TeamService,
    memberships: MembershipService,
    resolver: PermissionResolver,
) -> None:
    """Attach the AGENTS_17 teams routes to ``app``."""
    from fany_teams.routes.deals import build_router as build_deals_router
    from fany_teams.routes.members import build_router as build_members_router
    from fany_teams.routes.permissions import build_router as build_permissions_router
    from fany_teams.routes.teams import build_router as build_teams_router

    app.include_router(build_teams_router(teams, memberships, resolver, store=store))
    app.include_router(build_members_router(memberships, resolver, store=store))
    app.include_router(build_deals_router(teams, resolver, store=store))
    app.include_router(build_permissions_router(resolver, store=store))


__all__ = ["register_routes"]
