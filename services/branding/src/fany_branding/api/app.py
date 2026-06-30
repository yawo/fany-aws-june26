"""FastAPI application for the branding service (AGENTS_19 §2.1).

Exposes the AGENTS_19 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /settings/branding              Brand configuration.
    PUT  /settings/branding             Update brand configuration.
    POST /settings/branding/logo         Upload a logo.
    POST /settings/branding/logo-dark    Upload a dark-mode logo.
    DELETE /settings/branding/logo        Remove the logo.
    DELETE /settings/branding/logo-dark   Remove the dark-mode logo.
    GET  /settings/domains               List custom domains.
    POST /settings/domains               Create a custom domain (DNS instructions).
    POST /settings/domains/{id}/verify   Verify the published DNS records.
    DELETE /settings/domains/{id}         Delete a custom domain.
    GET  /settings/domains/{id}/tls-status TLS provisioning status.
    GET  /settings/email-templates        List email template types.
    GET  /settings/email-templates/{type}  Get a template (custom or default).
    PUT  /settings/email-templates/{type}  Override a template.
    DELETE /settings/email-templates/{type} Revert to the default template.
    POST /settings/email-templates/{type}/preview  Render against sample data.
    GET  /branding/assets/{key}            Serve a stored logo back to the browser.

Hermetic by default: in-memory branding store + hermetic logo store + hermetic
ACME client when no live postgres / MinIO / Let's Encrypt account is
configured (mirrors AGENTS_08/13/14/15/16/17/18). The settings surface is
browser-only behind the portal BFF (the BFF resolves the bearer token to a
principal and forwards ``X-User-Id`` / ``X-User-Role`` / ``X-User-Org``
headers).
"""

from __future__ import annotations

import os
from typing import cast

from fastapi import FastAPI

from fany_branding.routes import register_routes
from fany_branding.services import (
    BrandResolver,
    DomainVerifier,
    EmailTemplateRenderer,
    TLSProvisioner,
)
from fany_branding.settings import BrandingSettings
from fany_branding.storage import BrandingStore, build_store
from fany_branding.storage.logo_store import LogoStore, build_logo_store


def _build_store() -> BrandingStore:
    dsn = os.environ.get("BRANDING_DATABASE_URL", "")
    return build_store(dsn=dsn)


def _build_logo_store(settings: BrandingSettings) -> LogoStore:
    # The branding service reads the storage URL from its own env
    # (``BRANDING_ASSETS_STORAGE``); the settings object is the single source.
    storage_url = os.environ.get("BRANDING_ASSETS_STORAGE", "")
    return build_logo_store(storage_url)


def create_app(
    *,
    settings: BrandingSettings | None = None,
    store: BrandingStore | None = None,
    logo_store: LogoStore | None = None,
    resolver: BrandResolver | None = None,
    verifier: DomainVerifier | None = None,
    tls_provisioner: TLSProvisioner | None = None,
    renderer: EmailTemplateRenderer | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("branding", ready_fn=lambda: True)
    app = base
    s = settings or BrandingSettings()
    app.state.branding_settings = s
    app.state.store = store
    app.state.logo_store = logo_store
    app.state.resolver = resolver
    app.state.verifier = verifier
    app.state.tls_provisioner = tls_provisioner
    app.state.renderer = renderer

    def _store() -> BrandingStore:
        if app.state.store is not None:
            return cast(BrandingStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    def _logo_store() -> LogoStore:
        if app.state.logo_store is not None:
            return cast(LogoStore, app.state.logo_store)
        ls = _build_logo_store(s)
        app.state.logo_store = ls
        return ls

    def _resolver() -> BrandResolver:
        if app.state.resolver is not None:
            return cast(BrandResolver, app.state.resolver)
        r = BrandResolver(_store())
        app.state.resolver = r
        return r

    def _verifier() -> DomainVerifier:
        if app.state.verifier is not None:
            return cast(DomainVerifier, app.state.verifier)
        v = DomainVerifier(
            _store(),
            custom_domain_base=s.custom_domain_base,
        )
        app.state.verifier = v
        return v

    def _tls_provisioner() -> TLSProvisioner:
        if app.state.tls_provisioner is not None:
            return cast(TLSProvisioner, app.state.tls_provisioner)
        t = TLSProvisioner(
            _store(),
            acme_directory=s.acme_directory,
            acme_account_key_path=s.acme_account_key_path,
        )
        app.state.tls_provisioner = t
        return t

    def _renderer() -> EmailTemplateRenderer:
        if app.state.renderer is not None:
            return cast(EmailTemplateRenderer, app.state.renderer)
        r = EmailTemplateRenderer(_store())
        app.state.renderer = r
        return r

    branding_store = _store()
    branding_logo_store = _logo_store()
    branding_resolver = _resolver()
    branding_verifier = _verifier()
    branding_tls = _tls_provisioner()
    branding_renderer = _renderer()
    app.state.branding_resolver = branding_resolver
    app.state.branding_verifier = branding_verifier
    app.state.branding_tls = branding_tls
    app.state.branding_renderer = branding_renderer

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "branding"}

    register_routes(
        app,
        store=branding_store,
        logo_store=branding_logo_store,
        verifier=branding_verifier,
        tls_provisioner=branding_tls,
        renderer=branding_renderer,
    )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("BRANDING_PORT", "8097")))


__all__ = ["app", "create_app"]
