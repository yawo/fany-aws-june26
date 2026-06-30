"""FastAPI application for the dashboard service (AGENTS_12).

Exposes the dashboard aggregation surface:
    GET  /healthz /readyz                 Liveness + readiness (via fany_obs).
    GET  /dashboard/summary               Hero stats for the principal.
    GET  /dashboard/pipeline             Deal pipeline grouped by status.
    GET  /dashboard/recent-analyses      Last N runs with signal + one-page URL.
    GET  /dashboard/usage                Credit consumption for the quarter.
    POST /portfolio/{company_id}/snapshot  Record a Fany-normalised baseline (year-2 stub).
    GET  /portfolio/{company_id}/snapshots List recurring snapshots (year-2 stub).

The dashboard service is a pure aggregator: it fans out to ingestion, agents,
audit, and output (see :mod:`fany_dashboard.service`) and owns no database
state of its own. It is not exposed to the browser; the portal BFF proxies
authenticated, principal-scoped calls to it via ``/bff/dashboard/*``.

Principal resolution: the portal BFF resolves the bearer token to a
:class:`~fany_dashboard.service.PrincipalContext` and forwards it as
``X-Principal-Id`` / ``X-Client-Id`` / ``X-Deal-Ids`` headers (comma-joined).
When invoked directly (e.g. in tests) the headers carry the same contract.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException, Query

from fany_dashboard.clients import EnvLicenseSource, HttpDashboardClients
from fany_dashboard.service import (
    DashboardService,
    PrincipalContext,
)


def _principal_from_headers(
    principal_id: str | None,
    client_id: str | None,
    deal_ids_header: str | None,
) -> PrincipalContext:
    if not principal_id or not client_id:
        raise HTTPException(
            status_code=401,
            detail="dashboard requires X-Principal-Id and X-Client-Id (set by the portal BFF)",
        )
    deal_ids: frozenset[str] = frozenset()
    if deal_ids_header:
        deal_ids = frozenset(d.strip() for d in deal_ids_header.split(",") if d.strip())
    return PrincipalContext(
        principal_id=principal_id,
        client_id=client_id,
        deal_ids=deal_ids,
    )


def _build_service() -> DashboardService:
    clients = HttpDashboardClients.from_env()
    return DashboardService(
        ingestion=clients.ingestion,
        agents=clients.agents,
        audit=clients.audit,
        output=clients.output,
        license_source=EnvLicenseSource(),
        teams=clients.teams,
    )


def create_app(service: DashboardService | None = None) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("dashboard", ready_fn=lambda: True)
    app = base
    app.state.service = service

    def _service() -> DashboardService:
        if app.state.service is not None:
            return app.state.service  # type: ignore[no-any-return]
        svc = _build_service()
        app.state.service = svc
        return svc

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "dashboard"}

    @app.get("/dashboard/summary", response_model=None)
    async def summary(
        x_principal_id: Annotated[str | None, Header(alias="X-Principal-Id")] = None,
        x_client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
        x_deal_ids: Annotated[str | None, Header(alias="X-Deal-Ids")] = None,
    ) -> dict[str, Any]:
        ctx = _principal_from_headers(x_principal_id, x_client_id, x_deal_ids)
        resp = _service().summary(ctx)
        return _to_dict(resp)

    @app.get("/dashboard/pipeline", response_model=None)
    async def pipeline(
        x_principal_id: Annotated[str | None, Header(alias="X-Principal-Id")] = None,
        x_client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
        x_deal_ids: Annotated[str | None, Header(alias="X-Deal-Ids")] = None,
        team_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        ctx = _principal_from_headers(x_principal_id, x_client_id, x_deal_ids)
        resp = _service().pipeline(ctx, team_id=team_id)
        return _to_dict(resp)

    @app.get("/dashboard/recent-analyses", response_model=None)
    async def recent_analyses(
        x_principal_id: Annotated[str | None, Header(alias="X-Principal-Id")] = None,
        x_client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
        x_deal_ids: Annotated[str | None, Header(alias="X-Deal-Ids")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
    ) -> dict[str, Any]:
        ctx = _principal_from_headers(x_principal_id, x_client_id, x_deal_ids)
        resp = _service().recent_analyses(ctx, limit=limit)
        return _to_dict(resp)

    @app.get("/dashboard/usage", response_model=None)
    async def usage(
        x_principal_id: Annotated[str | None, Header(alias="X-Principal-Id")] = None,
        x_client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
        x_deal_ids: Annotated[str | None, Header(alias="X-Deal-Ids")] = None,
    ) -> dict[str, Any]:
        ctx = _principal_from_headers(x_principal_id, x_client_id, x_deal_ids)
        resp = _service().usage(ctx)
        return _to_dict(resp)

    @app.post("/portfolio/{company_id}/snapshot", status_code=503)
    async def portfolio_snapshot(company_id: str) -> dict[str, Any]:
        """Record a Fany-normalised baseline for a portfolio company (FULL_REVIEW_1 A1).

        The PRD's year-2 recurring revenue line + Moat 3 (workflow lock-in)
        depend on a recurring-snapshot data model that did not exist. The
        schema is scaffolded in ``infra/init/portfolio_schema.sql``; this
        endpoint returns 503 Not Implemented until the snapshot writer lands
        (the year-2 migration is a config change, not a schema rewrite).
        """
        raise HTTPException(
            503,
            "portfolio monitoring snapshot writer is not implemented (year-2); "
            "schema is in infra/init/portfolio_schema.sql",
        )

    @app.get("/portfolio/{company_id}/snapshots", response_model=None)
    async def list_portfolio_snapshots(company_id: str) -> dict[str, Any]:
        """List recurring snapshots for a portfolio company (FULL_REVIEW_1 A1).

        Returns an empty list until the snapshot writer lands; the contract is
        stable so the portal BFF can wire the surface today.
        """
        return {"company_id": company_id, "snapshots": [], "status": "not_implemented"}

    # ponytail: stub for Year 2 — portfolio monitoring via dedicated module
    @app.get("/dashboard/portfolio/{company_id}", response_model=None)
    async def dashboard_portfolio(company_id: str) -> dict[str, Any]:
        """Portfolio monitoring endpoint (Year 2).

        Returns stored metric snapshots for a portfolio company.
        """
        from fany_dashboard.portfolio import get_snapshots

        snapshots = get_snapshots(company_id)
        return {
            "company_id": company_id,
            "snapshots": [
                {
                    "company_id": s.company_id,
                    "deal_id": s.deal_id,
                    "metrics": s.metrics,
                    "captured_at": s.captured_at,
                }
                for s in snapshots
            ],
        }

    # ponytail: stub for Year 2 — comparative deal analytics
    @app.get("/dashboard/compare", response_model=None)
    async def dashboard_compare(
        deal_ids: Annotated[str, Query(description="Comma-separated deal ULIDs")],
        metrics: Annotated[str, Query(description="Comma-separated metric names")],
    ) -> dict[str, Any]:
        """Comparative deal analytics endpoint (Year 2).

        Returns a comparison matrix for the specified deals and metrics.
        """
        from fany_dashboard.comparatives import compare_deals

        ids = [d.strip() for d in deal_ids.split(",") if d.strip()]
        metric_list = [m.strip() for m in metrics.split(",") if m.strip()]
        return compare_deals(ids, metric_list)

    return app


def _to_dict(resp: Any) -> dict[str, Any]:
    """Convert a dataclass response to a JSON-serialisable dict.

    Uses ``dataclasses.asdict`` which recurses into nested dataclasses; the
    only non-trivial field is the pipeline ``columns`` list of column
    dataclasses, which asdict handles natively.
    """
    return asdict(resp)


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("DASHBOARD_PORT", "8090")))
