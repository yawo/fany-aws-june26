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
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from fany_output.brand_loader import BrandLoader, build_brand_loader
from fany_output.contracts import (
    TEMPLATE_VERSION,
    OutputBundle,
    SensitivitySimulatorSpec,
)
from fany_output.generators import (
    delta_memo_pdf,
    llm_question_fn,
    meeting_pack_pdf,
    screening_pdf,
)
from fany_output.pack_service import (
    HttpAdjustedFinancialsLoader,
    HttpAuditExportLoader,
    HttpBenchmarkLoader,
    HttpCoverageLoader,
    HttpDiligenceLoader,
    HttpEvidenceLoader,
    HttpModelResultsLoader,
    NullPackStore,
    OutputPackService,
    PackStore,
)
from fany_output.render import BrandConfig, PackRenderer
from fany_output.sharing import ShareStore, get_share_store, watermark_pdf


class PackResponse(OutputBundle):
    """Alias for the published POST /output/pack response shape."""


class CreateShareRequest(BaseModel):
    """Body for ``POST /deals/{deal_id}/shares`` (AGENTS_26)."""

    artifact: str = Field(default="one_page", description="'one_page' | 'analysis_pack'.")
    recipient_email: str
    expires_in_days: int = Field(default=7, ge=1, le=90)
    watermark: bool = True


class DeltaMemoRequest(BaseModel):
    """Body for ``POST /deals/{deal_id}/diff/memo`` (AGENTS_23).

    Carries the two adjusted-financials snapshots to diff. Until snapshot
    versioning is queryable, the caller supplies both; the memo is rendered from
    the structured diff.
    """

    before: dict[str, Any]
    after: dict[str, Any]
    from_version: int = 1
    to_version: int = 2


def _build_service() -> OutputPackService:
    # AGENTS_25: wire the live benchmark loader so the adjustment-log chips are
    # populated in production (not just in tests). It needs the deal's anonymised
    # sector/size_band; a deployment supplies them via env (per-deal plumbing of
    # these dimensions from the deal record is the remaining integration).
    # ponytail: env-configured for now; thread from the deal record when the
    # output service gains a deal-metadata client.
    benchmark_loader = None
    sector = os.environ.get("FANY_BENCHMARK_SECTOR")
    size_band = os.environ.get("FANY_BENCHMARK_SIZE_BAND")
    if sector and size_band:
        benchmark_loader = HttpBenchmarkLoader(sector, size_band)
    return OutputPackService(
        af_loader=HttpAdjustedFinancialsLoader(),
        models_loader=HttpModelResultsLoader(),
        coverage_loader=HttpCoverageLoader(),
        audit_loader=HttpAuditExportLoader(),
        benchmark_loader=benchmark_loader,
        evidence_loader=HttpEvidenceLoader(),
        diligence_loader=HttpDiligenceLoader(),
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
    # Persist share links + access log to postgres when OUTPUT_DATABASE_URL is
    # set (Fable review P0 #1: revocation + access log are confidentiality
    # records that must survive a restart and be shared across replicas);
    # in-memory otherwise (hermetic tests + dev).
    app.state.shares = get_share_store(os.environ.get("OUTPUT_DATABASE_URL"))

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

    def _benchmark_loader_for(sector: str | None, size_band: str | None) -> Any | None:
        """Per-deal benchmark loader bound to THIS deal's sector/size_band
        (Fable review P2 #11). ``None`` -> build_context falls back to the
        deployment default (env-configured), preserving old behaviour."""
        if sector and size_band:
            return HttpBenchmarkLoader(sector, size_band)
        return None

    @app.post("/output/pack", response_model=PackResponse, status_code=201)
    async def build_pack(
        deal_id: Annotated[str, Query(description="Deal ULID to render the pack for.")],
        organization_id: Annotated[
            str | None, Query(description="Org ULID to resolve the white-label brand for.")
        ] = None,
        language: Annotated[
            str | None,
            Query(description="Report language code (en|fr); falls back to en."),
        ] = None,
        sector: Annotated[
            str | None, Query(description="Deal's anonymised sector for benchmark chips.")
        ] = None,
        size_band: Annotated[
            str | None, Query(description="Deal's anonymised size band for benchmark chips.")
        ] = None,
    ) -> dict[str, Any]:
        svc = _service()
        store = _store()
        try:
            ctx = svc.build_context(
                deal_id, benchmark_loader=_benchmark_loader_for(sector, size_band)
            )
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        # White-label brand (AGENTS_19 §2.9): resolve the org's brand config
        # from the branding service; fall back to the default when no org is
        # supplied or the branding service is unreachable.
        brand: BrandConfig | None = None
        if organization_id:
            brand = _brand_loader().load(organization_id)
        rendered = _renderer().render(ctx, brand=brand, language=language)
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
        # Build the waterfall from the assembled bridge (the same one the pack
        # renders). AGENTS_20 headline interaction: each adjustment step carries
        # its ``adjustment_id`` (== adj.ulid, from the step citation) so the
        # portal clicks the number through to the evidence panel
        # (GET /evidence/{id}). The reported/adjusted anchor steps are not
        # adjustments, so ``adjustment_id`` is None.
        steps: list[dict[str, Any]] = []
        for st in ctx.bridge.steps:
            is_anchor = st.is_reported or st.is_adjusted
            adjustment_id = st.citation.entity_ulid if (st.citation and not is_anchor) else None
            steps.append(
                {
                    "label": st.label,
                    "value": st.delta,
                    "cumulative": st.running,
                    "adjustment_id": adjustment_id,
                }
            )
        return {"deal_id": deal_id, "steps": steps}

    @app.get("/deals/{deal_id}/benchmark-context")
    async def benchmark_context(
        deal_id: str,
        sector: Annotated[str | None, Query()] = None,
        size_band: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        """AGENTS_25 whole-deal benchmark view: every adjustment's position vs
        the sector corpus (Fable review P2 #11). Deal-scoping is enforced at the
        BFF; this service resolves the pack context and returns the chips."""
        svc = _service()
        try:
            ctx = svc.build_context(
                deal_id, benchmark_loader=_benchmark_loader_for(sector, size_band)
            )
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        rows = [
            {
                "adjustment_id": a.citation.entity_ulid,
                "rule_id": a.rule_id,
                "label": a.canonical_label,
                "delta_amount": a.delta_amount,
                "benchmark": a.benchmark,
            }
            for a in ctx.adjustments
            if a.benchmark is not None
        ]
        return {"deal_id": deal_id, "sector": sector, "size_band": size_band, "adjustments": rows}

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

    # ---------------------------------------------- share links (AGENTS_26)

    def _shares() -> ShareStore:
        return app.state.shares  # type: ignore[no-any-return]

    def _artifact_bytes(deal_id: str, artifact: str) -> bytes | None:
        store = _store()
        base = getattr(store, "_base_url", "http://output:8088")
        return store.get(f"{base}/output/{deal_id}/{artifact}.pdf")

    @app.post("/deals/{deal_id}/shares", status_code=201)
    async def create_share(deal_id: str, body: CreateShareRequest) -> dict[str, Any]:
        if body.artifact not in {"one_page", "analysis_pack"}:
            raise HTTPException(422, f"unknown artifact {body.artifact!r}")
        link = _shares().create(
            deal_id,
            artifact=body.artifact,
            recipient_email=body.recipient_email,
            expires_in_days=body.expires_in_days,
            watermark=body.watermark,
        )
        return {
            "id": link.id,
            "token": link.token,
            "url": f"/shares/{link.token}",
            "expires_at": link.expires_at,
        }

    @app.get("/deals/{deal_id}/shares")
    async def list_shares(deal_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for link in _shares().list_for_deal(deal_id):
            accesses = _shares().accesses(link.id)
            out.append(
                {
                    **link.model_dump(exclude={"token"}),
                    "access_count": len(accesses),
                    "last_access": accesses[-1].accessed_at if accesses else None,
                }
            )
        return out

    @app.delete("/deals/{deal_id}/shares/{share_id}", status_code=204)
    async def revoke_share(deal_id: str, share_id: str) -> Response:
        if not _shares().revoke(deal_id, share_id):
            raise HTTPException(404, f"share {share_id!r} not found for deal {deal_id!r}")
        return Response(status_code=204)

    @app.get("/shares/{token}")
    async def serve_share(token: str, request: Request) -> Response:
        """Serve the watermarked artifact behind a share token; log the access.

        Returns 404 (not 403) for expired/revoked/unknown tokens so a probe
        cannot distinguish "never existed" from "expired" — both are dead.
        """
        ip = request.client.host if request.client else None
        link = _shares().resolve(token, ip=ip)
        if link is None:
            raise HTTPException(404, "share link not found or expired")
        content = _artifact_bytes(link.deal_id, link.artifact)
        if content is None:
            raise HTTPException(404, f"artifact {link.artifact!r} not available")
        if link.watermark:
            # The diagonal stamp carries the ACCESS timestamp (to the minute),
            # not just the share date, so each served copy is traceable to when
            # it was opened.
            served_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
            stamp = f"{link.recipient_email} · {link.deal_id} · {served_at}"
            footer = (
                f"Confidential — shared with {link.recipient_email} via Fany. "
                "Not for redistribution."
            )
            content = watermark_pdf(content, stamp, footer=footer)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'inline; filename="fany_{link.deal_id}_{link.artifact}.pdf"'
                )
            },
        )

    # ------------------------------------------ gate PDFs (AGENTS_22 / 23 / 24)

    def _pdf_response(content: bytes, name: str) -> Response:
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'},
        )

    def _resolve_brand(organization_id: str | None) -> BrandConfig | None:
        # White-label brand (AGENTS_19 §2.9): same resolution as the analysis
        # pack so every generated PDF shares the org's brand, not a hardcode.
        if not organization_id:
            return None
        return _brand_loader().load(organization_id)

    @app.post("/deals/{deal_id}/meeting-pack")
    async def meeting_pack(
        deal_id: str,
        language: Annotated[str, Query()] = "en",
        materiality_threshold: Annotated[float, Query(ge=0.0)] = 0.0,
        organization_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_22: ranked, source-referenced management questions + response boxes."""
        try:
            ctx = _service().build_context(deal_id)
        except ValueError as exc:
            raise HTTPException(502, str(exc)) from exc
        # P1 #10: LLM-written questions when the judgment model is configured
        # (fany_llm's own env var for the category); templated otherwise.
        question_fn = llm_question_fn() if os.environ.get("LLM_JUDGMENT_OPENAI_MODEL") else None
        pdf = meeting_pack_pdf(
            ctx,
            materiality_threshold=materiality_threshold,
            language=language,
            brand=_resolve_brand(organization_id),
            question_fn=question_fn,
        )
        return _pdf_response(pdf, f"fany_{deal_id}_meeting_pack")

    @app.post("/deals/{deal_id}/screening-pack")
    async def screening_pack(
        deal_id: str,
        language: Annotated[str, Query()] = "en",
        organization_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_24: 2-page screening scan with the NOT-FULL-FDD disclaimer."""
        try:
            ctx = _service().build_context(deal_id)
        except ValueError as exc:
            raise HTTPException(502, str(exc)) from exc
        pdf = screening_pdf(ctx, language=language, brand=_resolve_brand(organization_id))
        return _pdf_response(pdf, f"fany_{deal_id}_screening")

    @app.post("/deals/{deal_id}/diff/memo")
    async def diff_memo(
        deal_id: str,
        body: DeltaMemoRequest,
        language: Annotated[str, Query()] = "en",
        organization_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_23: one-page delta memo from two adjusted-financials snapshots."""
        from fany_config import AdjustedFinancials, diff_analyses

        try:
            before = AdjustedFinancials.model_validate(body.before)
            after = AdjustedFinancials.model_validate(body.after)
        except Exception as exc:
            raise HTTPException(422, f"invalid adjusted-financials snapshot: {exc}") from exc
        diff = diff_analyses(
            before, after, from_version=body.from_version, to_version=body.to_version
        )
        pdf = delta_memo_pdf(diff, language=language, brand=_resolve_brand(organization_id))
        return _pdf_response(pdf, f"fany_{deal_id}_delta_memo")

    @app.post("/deals/{deal_id}/disclosure-annex")
    async def disclosure_annex(
        deal_id: str,
        body: dict[str, Any],
        language: Annotated[str, Query()] = "en",
        organization_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_30: per-deal EU AI Act Art. 13 disclosure annex PDF.

        Body carries what actually ran (assembled by the caller from the deal's
        audit trail): ``models_by_category``, ``rule_versions`` and any
        overrides to the confidence/human-review/data-handling defaults.
        """
        from fany_output.compliance import DisclosureAnnex
        from fany_output.generators import disclosure_annex_pdf

        annex = DisclosureAnnex(
            deal_id=deal_id,
            models_by_category=body.get("models_by_category", {}),
            rule_versions=body.get("rule_versions", []),
            **{
                k: body[k]
                for k in ("confidence_method", "human_review_points", "data_handling")
                if k in body
            },
        )
        pdf = disclosure_annex_pdf(annex, language=language, brand=_resolve_brand(organization_id))
        return _pdf_response(pdf, f"fany_{deal_id}_disclosure_annex")

    @app.get("/compliance/vendor-security-pack")
    async def vendor_security_pack_route(
        format: Annotated[str, Query()] = "json",
        organization_id: Annotated[str | None, Query()] = None,
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_30: config-driven CISO/DORA answers (JSON, or ?format=pdf)."""
        from fany_output.compliance import vendor_security_pack
        from fany_output.generators import vendor_security_pack_pdf

        pack = vendor_security_pack()
        if format == "pdf":
            pdf = vendor_security_pack_pdf(
                pack, language=language, brand=_resolve_brand(organization_id)
            )
            return _pdf_response(pdf, "fany_vendor_security_pack")
        import json

        return Response(content=json.dumps(pack), media_type="application/json")

    @app.post("/deals/{deal_id}/request-list")
    async def request_list_pdf(
        deal_id: str,
        body: dict[str, Any],
        language: Annotated[str, Query()] = "en",
        organization_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_31: render a document request list (caller passes the items)."""
        from fany_output.generators import document_request_list_pdf

        items = body.get("items", [])
        pdf = document_request_list_pdf(
            deal_id, items, language=language, brand=_resolve_brand(organization_id)
        )
        return _pdf_response(pdf, f"fany_{deal_id}_request_list")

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
