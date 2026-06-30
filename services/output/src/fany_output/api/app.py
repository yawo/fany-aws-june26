"""FastAPI application for the output service (AGENTS_09).

Exposes:
    GET  /healthz /readyz                   Liveness + readiness (via fany_obs).
    POST /output/pack?deal_id=...           Render the one-page + analysis pack.
    GET  /output/{deal_id}/simulator        Embeddable sensitivity-simulator spec.
    GET  /output/{deal_id}/{kind}.pdf       Download a rendered PDF.
    GET  /output/{deal_id}/audit.json       Download the audit JSON ref.

``POST /output/pack`` is the AGENTS_09 contract: it returns
``{one_page_pdf_url, analysis_pack_pdf_url, audit_json_url, excel_url,
generated_at, template_version}`` (AGENTS_09 "Contracts you publish").

Hermetic by default: an in-memory :class:`NullPackStore` serves rendered
PDFs back over GET URLs so tests need no live object storage. In production a
MinIO-backed store replaces it.
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response

from fany_output.brand_loader import BrandLoader, build_brand_loader
from fany_output.contracts import (
    TEMPLATE_VERSION,
    OutputBundle,
    SensitivitySimulatorSpec,
)
from fany_output.pack_service import (
    HttpAdjustedFinancialsLoader,
    HttpAuditExportLoader,
    HttpCoverageLoader,
    HttpModelResultsLoader,
    NullPackStore,
    OutputPackService,
    PackStore,
)
from fany_output.render import BrandConfig, PackRenderer


class PackResponse(OutputBundle):
    """Alias for the published POST /output/pack response shape."""


def _build_service() -> OutputPackService:
    return OutputPackService(
        af_loader=HttpAdjustedFinancialsLoader(),
        models_loader=HttpModelResultsLoader(),
        coverage_loader=HttpCoverageLoader(),
        audit_loader=HttpAuditExportLoader(),
    )


def create_app(
    *,
    service: OutputPackService | None = None,
    store: PackStore | None = None,
    renderer: PackRenderer | None = None,
    brand_loader: BrandLoader | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("output", ready_fn=lambda: True)
    app = base
    app.state.service = service
    app.state.store = store
    app.state.renderer = renderer
    app.state.brand_loader = brand_loader

    def _service() -> OutputPackService:
        if app.state.service is not None:
            return app.state.service  # type: ignore[no-any-return]
        svc = _build_service()
        app.state.service = svc
        return svc

    def _store() -> PackStore:
        if app.state.store is not None:
            return app.state.store  # type: ignore[no-any-return]
        st = NullPackStore(base_url=os.environ.get("OUTPUT_BASE_URL", "http://output:8088"))
        app.state.store = st
        return st

    def _renderer() -> PackRenderer:
        if app.state.renderer is not None:
            return app.state.renderer  # type: ignore[no-any-return]
        r = PackRenderer()
        app.state.renderer = r
        return r

    def _brand_loader() -> BrandLoader:
        if app.state.brand_loader is not None:
            return app.state.brand_loader  # type: ignore[no-any-return]
        bl = build_brand_loader(os.environ.get("BRANDING_BASE_URL", ""))
        app.state.brand_loader = bl
        return bl

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "output"}

    @app.post("/output/pack", response_model=PackResponse, status_code=201)
    async def build_pack(
        deal_id: Annotated[str, Query(description="Deal ULID to render the pack for.")],
        organization_id: Annotated[
            str | None, Query(description="Org ULID to resolve the white-label brand for.")
        ] = None,
        language: Annotated[
            str | None,
            Query(description="Target language code for report labels (Year 2 stub)."),
        ] = None,  # ponytail: stub for Year 2
    ) -> dict[str, Any]:
        svc = _service()
        store = _store()
        try:
            ctx = svc.build_context(deal_id)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        # White-label brand (AGENTS_19 §2.9): resolve the org's brand config
        # from the branding service; fall back to the default when no org is
        # supplied or the branding service is unreachable.
        brand: BrandConfig | None = None
        if organization_id:
            brand = _brand_loader().load(organization_id)
        rendered = _renderer().render(ctx, brand=brand)
        one_url = store.put_pdf(deal_id, "one_page", rendered.one_page_pdf)
        pack_url = store.put_pdf(deal_id, "analysis_pack", rendered.analysis_pack_pdf)
        audit_json = _audit_json_bytes(ctx.audit_ref)
        audit_url = store.put_audit_json(deal_id, audit_json)
        return {
            "deal_id": deal_id,
            "one_page_pdf_url": one_url,
            "analysis_pack_pdf_url": pack_url,
            "audit_json_url": audit_url,
            "excel_url": ctx.excel_url,
            "generated_at": ctx.generated_at,
            "template_version": TEMPLATE_VERSION,
        }

    @app.get("/output/{deal_id}/simulator", response_model=SensitivitySimulatorSpec)
    async def simulator(
        deal_id: Annotated[str, "Deal ULID"],
        model: Annotated[str, Query(description="'dcf' | 'lbo'.")] = "dcf",
    ) -> dict[str, Any]:
        if model not in {"dcf", "lbo"}:
            raise HTTPException(400, "model must be 'dcf' or 'lbo'")
        spec = _service().build_simulator_spec(deal_id, model=model)
        return spec.model_dump(mode="json")

    @app.get("/output/ebitda-bridge/{deal_id}")
    async def ebitda_bridge(deal_id: str) -> dict[str, Any]:
        """EBITDA bridge waterfall for a deal.

        Returns reported EBITDA, each adjustment step, and the final
        adjusted EBITDA as a cumulative waterfall series.
        """
        svc = _service()
        try:
            ctx = svc.build_context(deal_id)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        af = ctx.adjusted_financials
        reported_ebitda = af.reported.ebitda or 0.0
        # ponytail: build waterfall from adjustments — each step is one delta
        steps: list[dict[str, Any]] = []
        cumulative = reported_ebitda
        steps.append({"label": "Reported EBITDA", "value": 0, "cumulative": cumulative})
        for adj in af.adjustments:
            cumulative += adj.delta_amount
            steps.append({
                "label": f"Adj: {adj.rationale[:50]}",
                "value": adj.delta_amount,
                "cumulative": cumulative,
            })
        steps.append({"label": "Adjusted EBITDA", "value": 0, "cumulative": cumulative})
        return {"deal_id": deal_id, "steps": steps}

    @app.get("/output/{deal_id}/{kind}")
    async def download(deal_id: str, kind: str) -> Response:
        store = _store()
        if kind.endswith(".pdf"):
            kind = kind[:-4]
        if kind not in {"one_page", "analysis_pack"}:
            # The audit JSON + other kinds are served via their own URLs.
            raise HTTPException(404, f"unknown output kind {kind!r}")
        url = f"{getattr(store, '_base_url', 'http://output:8088')}/output/{deal_id}/{kind}.pdf"
        content = store.get(url)
        if content is None:
            raise HTTPException(404, f"output {kind!r} for {deal_id!r} not found")
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="fany_{deal_id}_{kind}.pdf"'},
        )

    return app


def _audit_json_bytes(audit_ref: Any) -> bytes:
    import json

    payload = {
        "deal_id": audit_ref.deal_id,
        "audit_json_url": audit_ref.audit_json_url,
        "schema_version": audit_ref.schema_version,
        "signature": audit_ref.signature,
        "exported_at": audit_ref.exported_at,
        "event_count": audit_ref.event_count,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("OUTPUT_PORT", "8088")))
