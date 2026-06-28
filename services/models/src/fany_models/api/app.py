"""FastAPI application for the financial models service (AGENTS_07).

Exposes:
    GET  /healthz /readyz        Liveness + readiness (via fany_obs).
    POST /models/dcf?deal_id=... Run the DCF for a deal; returns DCFResult.
    POST /models/lbo?deal_id=... Run the LBO for a deal; returns LBOResult.
    GET  /models/{run_id}/excel  Download the Excel export for a run.

The runner fetches adjusted financials from the agents harness (AGENTS_05) when
not supplied inline; hermetic tests inject an ``AdjustedFinancialsLoader``.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from fany_models.assumptions import NullAuditBus
from fany_models.dcf import DCFResult
from fany_models.excel_export import export_dcf, export_lbo
from fany_models.lbo import LBOResult
from fany_models.runners import AdjustedFinancialsLoader, ModelsRunner


class ModelRunRequest(BaseModel):
    adjusted_financials: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional AdjustedFinancials payload. When omitted the runner "
            "fetches it from the agents harness (AGENTS_05)."
        ),
    )
    country: str | None = "Germany"
    region: str | None = "Europe"
    sector: str | None = "Technology"
    entry_multiple: float | None = None
    debt_pct: float | None = None


class ExcelRef(BaseModel):
    run_id: str
    model: str
    url: str
    snapshot_version: str | None = None


def _make_loader() -> AdjustedFinancialsLoader | None:
    # In tests the runner is injected with an in-memory loader; in production
    # the HTTP loader is the default.
    return None


def create_app(runner: ModelsRunner | None = None) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("models", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    app.state.run_cache = {}

    def _runner() -> ModelsRunner:
        stored = getattr(app.state, "runner", None)
        if stored is not None:
            return stored  # type: ignore[no-any-return]
        r = ModelsRunner(audit_bus=NullAuditBus())
        app.state.runner = r
        return r

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "models"}

    @app.post("/models/dcf", response_model_exclude_none=True, status_code=201)
    async def run_dcf(
        body: ModelRunRequest,
        deal_id: Annotated[str, "Deal ULID to model"],
    ) -> dict[str, Any]:
        from fany_config import AdjustedFinancials, new_id

        runner = _runner()
        run_id = str(new_id())
        af = (
            AdjustedFinancials.model_validate(body.adjusted_financials)
            if body.adjusted_financials
            else None
        )
        try:
            result = runner.run_dcf(deal_id, run_id=run_id, af=af)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        app.state.run_cache[run_id] = result
        return result.to_dict()

    @app.post("/models/lbo", response_model_exclude_none=True, status_code=201)
    async def run_lbo(
        body: ModelRunRequest,
        deal_id: Annotated[str, "Deal ULID to model"],
    ) -> dict[str, Any]:
        from fany_config import AdjustedFinancials, new_id

        runner = _runner()
        run_id = str(new_id())
        af = (
            AdjustedFinancials.model_validate(body.adjusted_financials)
            if body.adjusted_financials
            else None
        )
        try:
            result = runner.run_lbo(deal_id, run_id=run_id, af=af)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        app.state.run_cache[run_id] = result
        return result.to_dict()

    @app.get("/models/{run_id}/excel")
    async def excel(run_id: str) -> Response:
        cache = getattr(app.state, "run_cache", {})
        cached = cache.get(run_id)
        if cached is None:
            raise HTTPException(status_code=404, detail=f"no model run {run_id}")
        if isinstance(cached, DCFResult):
            content = export_dcf(cached)
        elif isinstance(cached, LBOResult):
            content = export_lbo(cached)
        else:
            raise HTTPException(status_code=400, detail="unsupported model run")
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=fany_model_{run_id}.xlsx"},
        )

    @app.post("/models/damodaran/refresh")
    async def refresh_damodaran() -> dict[str, Any]:
        from fany_models.damodaran_refresh import refresh_datasets

        return refresh_datasets(audit_bus=_runner().audit_bus)

    return app


__all__ = ["create_app"]
