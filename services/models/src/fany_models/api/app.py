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
from fany_models.excel_export import export_combined, export_dcf, export_lbo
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
    # DD M9: optional LBO review inputs (provenance/hurdle/case). Omitted =
    # legacy LBO response unchanged.
    model_review: dict[str, Any] | None = None
    reliability_gate: str = "not_assessed"


class ExcelRef(BaseModel):
    run_id: str
    model: str
    url: str
    snapshot_version: str | None = None


class _RunCache:
    """In-memory run cache with JSON persistence to disk (survives restarts)."""

    def __init__(self, cache_dir: str | None = None) -> None:
        import pathlib

        self._mem: dict[str, Any] = {}
        self._dir = pathlib.Path(cache_dir or "/tmp/fany-models-cache")
        self._dir.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self) -> None:
        import json

        for f in self._dir.glob("*.json"):
            try:
                data = json.loads(f.read_text())
                # ponytail: store raw dicts; re-hydration into typed objects on GET
                self._mem[f.stem] = data
            except Exception:
                pass

    def get(self, run_id: str) -> Any:
        return self._mem.get(run_id)

    def get_typed(self, run_id: str) -> tuple[str | None, Any]:
        """Return (model_type, data) — works for both dataclass and rehydrated dict."""
        val = self._mem.get(run_id)
        if val is None:
            return (None, None)
        if isinstance(val, DCFResult):
            return ("dcf", val)
        if isinstance(val, LBOResult):
            return ("lbo", val)
        # Rehydrated from JSON — detect by shape.
        if isinstance(val, dict):
            if "wacc" in val:
                return ("dcf", val)
            if "scenarios" in val:
                return ("lbo", val)
        return (None, val)

    def put(self, run_id: str, result: Any) -> None:
        import json

        self._mem[run_id] = result
        try:
            path = self._dir / f"{run_id}.json"
            path.write_text(json.dumps(result.to_dict()))
        except Exception:
            pass

    def values(self) -> Any:
        return self._mem.values()


def _make_loader() -> AdjustedFinancialsLoader | None:
    return None


def create_app(runner: ModelsRunner | None = None) -> FastAPI:
    import os

    from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics

    base = build_health_app("models", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    app.state.run_cache = _RunCache(os.environ.get("MODELS_CACHE_DIR"))
    # FULL_REVIEW_1 D3: mount /metrics/llm so any models-side LLM spend is
    # observable (the Damodaran refresh + DCF/LBO assumptions path).
    try:
        mount_llm_metrics(app, LLMCostTracker())
    except Exception:  # pragma: no cover - mount must never break boot
        pass

    def _runner() -> ModelsRunner:
        stored = getattr(app.state, "runner", None)
        if stored is not None:
            return stored  # type: ignore[no-any-return]
        r = ModelsRunner(audit_bus=NullAuditBus())
        app.state.runner = r
        return r

    def _load_adjustments(deal_id: str | None) -> list[Any] | None:
        """Adjustment lines for the Excel adjustment-log sheet, best-effort.

        The log sheet is a nicety on the export; a failed/absent adjusted-
        financials load must never break the download.
        """
        if not deal_id:
            return None
        try:
            return list(_runner().load_adjusted_financials(deal_id).adjustments)
        except Exception:  # pragma: no cover - network/absence is non-fatal
            return None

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
            result = runner.run_dcf(
                deal_id,
                run_id=run_id,
                af=af,
                country=body.country,
                region=body.region,
                sector=body.sector,
            )
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        app.state.run_cache.put(run_id, result)
        return result.to_dict()

    @app.post("/models/lbo", response_model_exclude_none=True, status_code=201)
    async def run_lbo(
        body: ModelRunRequest,
        deal_id: Annotated[str, "Deal ULID to model"],
    ) -> dict[str, Any]:
        from fany_config import AdjustedFinancials, new_id

        from fany_models.lbo import LBOModel

        runner = _runner()
        run_id = str(new_id())
        af = (
            AdjustedFinancials.model_validate(body.adjusted_financials)
            if body.adjusted_financials
            else None
        )
        # Forward entry_multiple/debt_pct when provided (L5-G4).
        lbo = runner.lbo
        if body.entry_multiple is not None or body.debt_pct is not None:
            lbo = LBOModel(
                hold=lbo.hold,
                entry_multiple=body.entry_multiple
                if body.entry_multiple is not None
                else lbo.entry_multiple,
                debt_pct=body.debt_pct if body.debt_pct is not None else lbo.debt_pct,
                debt_rate=lbo.debt_rate,
                amort=lbo.amort,
                sweep=lbo.sweep,
                growth=lbo.growth,
                fees=lbo.fees,
            )
        af = af or runner.load_adjusted_financials(deal_id)
        try:
            if body.model_review is not None:
                from fany_models.lbo_review import review_lbo

                result, assessment = review_lbo(
                    af,
                    run_id=run_id,
                    model_inputs=body.model_review,
                    reliability_gate=body.reliability_gate,
                    audit_bus=runner.audit_bus,
                )
                app.state.run_cache.put(run_id, result)
                return {**result.to_dict(), "model_review": assessment.model_dump(mode="json")}
            result = lbo.run(af, run_id=run_id, audit_bus=runner.audit_bus)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        app.state.run_cache.put(run_id, result)
        return result.to_dict()

    @app.get("/models/{run_id}/excel")
    async def excel(run_id: str) -> Response:
        model_type, cached = app.state.run_cache.get_typed(run_id)
        if cached is None:
            raise HTTPException(status_code=404, detail=f"no model run {run_id}")
        if isinstance(cached, dict):
            if model_type == "dcf":
                cached = DCFResult.from_dict(cached)
            elif model_type == "lbo":
                cached = LBOResult.from_dict(cached)
        adjustments = _load_adjustments(getattr(cached, "deal_id", None))
        if model_type == "dcf":
            content = export_dcf(cached, adjustments)
        elif model_type == "lbo":
            content = export_lbo(cached, adjustments)
        else:
            raise HTTPException(status_code=400, detail="unsupported model run")
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=fany_model_{run_id}.xlsx"},
        )

    @app.get("/models/{deal_id}/excel/combined")
    async def excel_combined(deal_id: str) -> Response:
        dcf_result = None
        lbo_result = None
        for v in app.state.run_cache.values():
            v_deal = v.get("deal_id") if isinstance(v, dict) else getattr(v, "deal_id", None)
            if v_deal != deal_id:
                continue
            if isinstance(v, DCFResult) or (isinstance(v, dict) and "wacc" in v):
                dcf_result = v
            elif isinstance(v, LBOResult) or (isinstance(v, dict) and "scenarios" in v):
                lbo_result = v
        if dcf_result is None or lbo_result is None:
            raise HTTPException(
                status_code=404,
                detail=f"need both DCF and LBO runs for deal {deal_id}",
            )
        if isinstance(dcf_result, dict):
            dcf_result = DCFResult.from_dict(dcf_result)
        if isinstance(lbo_result, dict):
            lbo_result = LBOResult.from_dict(lbo_result)
        content = export_combined(dcf_result, lbo_result, _load_adjustments(deal_id))
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=fany_combined_{deal_id}.xlsx"},
        )

    @app.post("/models/damodaran/refresh")
    async def refresh_damodaran() -> dict[str, Any]:
        from fany_models.damodaran_refresh import refresh_datasets

        return refresh_datasets(audit_bus=_runner().audit_bus)

    return app


__all__ = ["create_app"]
