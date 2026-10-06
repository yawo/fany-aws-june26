"""FastAPI application for the dashboard service (AGENTS_12).

Exposes the dashboard aggregation surface:
    GET  /healthz /readyz                 Liveness + readiness (via fany_obs).
    GET  /dashboard/summary               Hero stats for the principal.
    GET  /dashboard/pipeline             Deal pipeline grouped by status.
    GET  /dashboard/recent-analyses      Last N runs with signal + one-page URL.
    GET  /dashboard/usage                Credit consumption for the quarter.
    POST /portfolio/companies             Register a portfolio company (AGENTS_27).
    GET  /portfolio/companies             Portfolio grid: sparklines + drift flags.
    POST /portfolio/{company_id}/snapshot  Record a Fany-normalised quarterly baseline.
    GET  /portfolio/{company_id}/snapshots List recurring snapshots.
    GET  /portfolio/{company_id}/delta     Quarterly delta memo (AGENTS_23 engine).
    GET  /portfolio/billing               Monitoring bill (EUR 800/company-month).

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


def _new_company_id() -> str:
    from fany_config.ids import new_id

    return new_id()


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
    # Header absent = all of the client's deals; present (even empty) = that list.
    deal_ids: frozenset[str] | None = None
    if deal_ids_header is not None:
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

    # -- Portfolio monitoring (AGENTS_27): the ARR product ------------------
    # A portfolio company is a drip-fed data room; each quarter's snapshot
    # re-uses the AGENTS_23 delta engine. See fany_dashboard.portfolio.

    @app.post("/portfolio/companies", response_model=None, status_code=201)
    async def register_company(body: dict[str, Any]) -> dict[str, Any]:
        """Register a portfolio company (fund_id, name[, currency, status])."""
        from fany_dashboard.portfolio import PortfolioCompany, get_store

        fund_id, name = body.get("fund_id"), body.get("name")
        if not fund_id or not name:
            raise HTTPException(422, "fund_id and name are required")
        try:
            company = get_store().add_company(
                PortfolioCompany(
                    id=body.get("id") or _new_company_id(),
                    fund_id=str(fund_id),
                    name=str(name),
                    currency=body.get("currency", "EUR"),
                    status=body.get("status", "active"),
                )
            )
        except PermissionError:
            raise HTTPException(409, "company id is already registered") from None
        return asdict(company)

    @app.get("/portfolio/companies", response_model=None)
    async def list_companies(fund_id: Annotated[str, Query()]) -> dict[str, Any]:
        """Portfolio grid: companies × quarters, EBITDA sparkline, drift flags."""
        from fany_dashboard.portfolio import get_store

        store = get_store()
        rows = []
        for company in store.list_companies(fund_id):
            delta = store.quarter_delta(company.id)
            rows.append(
                {
                    **asdict(company),
                    "sparkline": store.ebitda_sparkline(company.id),
                    "drift_flags": store.drift_flags(company.id),
                    "latest_delta": delta.model_dump() if delta is not None else None,
                }
            )
        return {"fund_id": fund_id, "companies": rows}

    @app.post("/portfolio/{company_id}/snapshot", response_model=None, status_code=201)
    async def portfolio_snapshot(
        company_id: str, body: dict[str, Any], fund_id: Annotated[str, Query()]
    ) -> dict[str, Any]:
        """Record a Fany-normalised baseline for a portfolio company.

        Body: ``{period, adjusted_financials, deal_id?}``. Re-uploading a
        period replaces its snapshot (a corrected file is not a new quarter).
        The payload is validated against ``AdjustedFinancials`` at write time.
        """
        from fany_dashboard.portfolio import get_store

        period = body.get("period")
        adjusted = body.get("adjusted_financials")
        if not period or not isinstance(adjusted, dict):
            raise HTTPException(422, "period and adjusted_financials are required")
        try:
            snap = get_store().record_snapshot(
                fund_id,
                company_id,
                period=str(period),
                adjusted_financials=adjusted,
                deal_id=body.get("deal_id"),
            )
        except LookupError:
            raise HTTPException(404, "unknown portfolio company") from None
        except ValueError as exc:
            raise HTTPException(422, f"invalid adjusted_financials: {exc}") from None
        return asdict(snap)

    @app.get("/portfolio/{company_id}/snapshots", response_model=None)
    async def list_portfolio_snapshots(
        company_id: str, fund_id: Annotated[str, Query()]
    ) -> dict[str, Any]:
        """List recurring snapshots for a portfolio company (oldest first)."""
        from fany_dashboard.portfolio import get_store

        try:
            snaps = get_store().list_snapshots(fund_id, company_id)
        except LookupError:
            raise HTTPException(404, "unknown portfolio company") from None
        return {"company_id": company_id, "snapshots": [asdict(s) for s in snaps]}

    @app.get("/portfolio/{company_id}/delta", response_model=None)
    async def portfolio_delta(company_id: str, fund_id: Annotated[str, Query()]) -> dict[str, Any]:
        """Quarterly delta memo between the two most recent snapshots."""
        from fany_dashboard.portfolio import get_store

        store = get_store()
        try:
            store.get_company(fund_id, company_id)
        except LookupError:
            raise HTTPException(404, "unknown portfolio company") from None
        delta = store.quarter_delta(company_id)
        if delta is None:
            raise HTTPException(404, "need at least two snapshots for a delta")
        return delta.model_dump()

    @app.get("/portfolio/billing", response_model=None)
    async def portfolio_billing(
        fund_id: Annotated[str, Query()],
        period: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None,
    ) -> dict[str, Any]:
        """Monitoring bill for a fund: active companies × EUR 800/company-month.

        ``period`` (YYYY-MM, default: current month) prorates companies that
        started monitoring mid-month. A pure function of state, so recomputing
        a period's bill is idempotent (the billing service turns
        ``charge_cents`` into a Stripe line item).
        """
        from datetime import UTC, datetime

        from fany_config import monitoring_charge_cents

        from fany_dashboard.portfolio import company_months, get_store

        period = period or datetime.now(UTC).strftime("%Y-%m")
        store = get_store()
        active = [c for c in store.list_companies(fund_id) if c.status == "active"]
        # REVIEW_OPUS_OCT H1: only engine-monitored companies are billed.
        companies = [c for c in active if store.is_billable(c.id)]
        months = company_months(companies, period)
        return {
            "fund_id": fund_id,
            "period": period,
            "active_companies": len(active),
            "billable_companies": len(companies),
            "company_months": months,
            "charge_cents": monitoring_charge_cents(months),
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
