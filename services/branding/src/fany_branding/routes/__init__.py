"""Branding route registration (AGENTS_19 §2.3).

Each route module owns one branding surface (branding / domains /
email-templates). :func:`register_routes` attaches them all to the FastAPI app
built in :mod:`fany_branding.api.app`. The asset-serving route (``GET
/branding/assets/{storage_key}``) is also registered here so the portal BFF
can proxy logo bytes back to the browser.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from fany_branding.services.domain_verifier import DomainVerifier
from fany_branding.services.template_renderer import EmailTemplateRenderer
from fany_branding.services.tls_provisioner import TLSProvisioner
from fany_branding.storage import BrandingStore
from fany_branding.storage.logo_store import LogoStore


class _RenderEmailRequest(BaseModel):
    """Request body for POST /branding/render-email (Year 2 stub)."""

    template_name: str
    context: dict[str, Any]
    brand_id: str


def register_routes(
    app: FastAPI,
    *,
    store: BrandingStore,
    logo_store: LogoStore,
    verifier: DomainVerifier,
    tls_provisioner: TLSProvisioner,
    renderer: EmailTemplateRenderer,
) -> None:
    """Attach the AGENTS_19 branding routes to ``app``."""
    from fany_branding.routes.branding import build_router as build_branding_router
    from fany_branding.routes.domains import build_router as build_domains_router
    from fany_branding.routes.templates import build_router as build_templates_router
    from fany_branding.settings import BrandingSettings

    settings: BrandingSettings = app.state.branding_settings
    app.include_router(build_branding_router(store=store, logo_store=logo_store, settings=settings))
    app.include_router(
        build_domains_router(store=store, verifier=verifier, tls_provisioner=tls_provisioner)
    )
    app.include_router(build_templates_router(store=store, renderer=renderer))

    @app.get("/branding/assets/{storage_key:path}")
    async def serve_brand_asset(storage_key: str) -> Response:
        """Serve a stored logo's bytes back to the browser (AGENTS_19 §2.3).

        The portal BFF proxies this path; the browser never sees a MinIO URL
        directly (mirrors the AGENTS_10 BFF posture). The asset store owns the
        bytes; this route is a thin read-only proxy.
        """
        blob = logo_store.get(storage_key)
        if blob is None:
            raise HTTPException(status_code=404, detail="brand asset not found")
        data, content_type = blob
        return Response(content=data, media_type=content_type)

    # ponytail: stub for Year 2 — white-label email notifications
    @app.post("/branding/render-email")
    async def render_email(body: _RenderEmailRequest) -> dict[str, str]:
        """Render a branded notification email (Year 2).

        Accepts a template name, context variables, and brand_id. Returns
        the rendered HTML with branding applied.
        """
        from fany_branding.services.template_renderer import render_notification_email

        # Resolve brand config from store (simplified: use brand_id as org lookup)
        brand_row = store.get_brand_config(body.brand_id)
        brand_config: dict[str, Any] = {}
        if brand_row is not None:
            brand_config = {
                "company_name": getattr(brand_row, "company_name", "Fany"),
                "primary_color": getattr(brand_row, "primary_color", "#1a56db"),
            }
        html = render_notification_email(body.template_name, body.context, brand_config)
        return {"html": html}


__all__ = ["register_routes"]
