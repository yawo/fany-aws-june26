"""FastAPI application for the teams service (AGENTS_17 §2.1).

Exposes the AGENTS_17 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /teams                          List the caller's teams (scoped).
    POST /teams                          Create a team (admin).
    GET  /teams/{id}                     Team detail + members + my perms.
    PUT  /teams/{id}                     Update a team (lead+).
    DELETE /teams/{id}                   Delete a team (admin).
    GET  /teams/{id}/members             List members.
    POST /teams/{id}/members             Add a member (lead+).
    PUT  /teams/{id}/members/{user_id}   Change a member's role (lead+).
    DELETE /teams/{id}/members/{user_id} Remove a member (lead+).
    GET  /teams/{id}/members/available    Users available to add.
    GET  /teams/{id}/deals               Team's deals.
    POST /teams/{id}/deals               Assign deals to the team.
    DELETE /teams/{id}/deals/{deal_id}  Unassign a deal.
    GET  /teams/{id}/permissions         Direct team permission grants.
    POST /teams/{id}/permissions         Grant a permission (admin).
    DELETE /teams/{id}/permissions/{p}   Revoke a permission (admin).
    GET  /teams/permissions              Closed permission vocabulary (admin).

Hermetic by default: in-memory teams store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16). The service is the single source of truth for
team + membership + permission state; deal assignment updates the
``deals.team_id`` link (the ingestion service owns ``deals``; the teams store
keeps a mirror so the hermetic in-memory service answers without a live
ingestion service — the postgres backend fans the update out to ingestion in
production).
"""

from __future__ import annotations

import os
from typing import cast

from fastapi import FastAPI

from fany_teams.routes import register_routes
from fany_teams.services import MembershipService, PermissionResolver, TeamService
from fany_teams.settings import TeamsSettings
from fany_teams.storage import TeamsStore, build_store


def _build_store() -> TeamsStore:
    dsn = os.environ.get("TEAMS_DATABASE_URL", "")
    return build_store(dsn=dsn)


def create_app(
    *,
    settings: TeamsSettings | None = None,
    store: TeamsStore | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("teams", ready_fn=lambda: True)
    app = base
    s = settings or TeamsSettings()
    app.state.teams_settings = s
    app.state.store = store

    def _store() -> TeamsStore:
        if app.state.store is not None:
            return cast(TeamsStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    teams_store = _store()
    resolver = PermissionResolver(teams_store)
    memberships = MembershipService(teams_store)
    teams = TeamService(teams_store, memberships=memberships, resolver=resolver)
    app.state.teams_resolver = resolver
    app.state.teams_memberships = memberships
    app.state.teams_service = teams

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "teams"}

    register_routes(
        app,
        store=teams_store,
        teams=teams,
        memberships=memberships,
        resolver=resolver,
    )
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("TEAMS_PORT", "8095")))


__all__ = ["app", "create_app"]
