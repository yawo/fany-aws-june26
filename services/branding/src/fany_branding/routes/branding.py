"""Branding configuration + logo routes (AGENTS_19 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)

from fany_branding.auth import BrandingPrincipal, require_principal
from fany_branding.errors import (
    BrandingError,
    LogoTooLargeError,
    UnsupportedLogoTypeError,
)
from fany_branding.models import (
    BrandConfigResponse,
    LogoUploadResponse,
    UpdateBrandConfigRequest,
)
from fany_branding.settings import BrandingSettings
from fany_branding.storage import BrandingStore
from fany_branding.storage.logo_store import LogoStore

#: Asset types the logo upload endpoints map to (AGENTS_19 §2.3).
_LOGO_ASSET_TYPES: dict[str, str] = {
    "logo": "logo",
    "logo-dark": "logo_dark",
}


def _validate_logo(*, content_type: str | None, size_bytes: int, settings: BrandingSettings) -> str:
    """Validate the uploaded logo content type + size; return the content type."""
    if content_type is None or content_type not in settings.allowed_logo_types:
        raise UnsupportedLogoTypeError(content_type or "unknown")
    max_bytes = settings.max_logo_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise LogoTooLargeError()
    return content_type


def build_router(
    *,
    store: BrandingStore,
    logo_store: LogoStore,
    settings: BrandingSettings,
) -> APIRouter:
    router = APIRouter(prefix="/settings/branding", tags=["branding"])

    @router.get("", response_model=BrandConfigResponse)
    async def get_branding(
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.org_or_user
        config = store.get_brand_config(org_id)
        if config is None:
            from fany_branding.services.brand_resolver import get_default_brand

            return get_default_brand()
        return {
            "logo_url": config.logo_url,
            "logo_url_dark": config.logo_url_dark,
            "primary_color": config.primary_color,
            "secondary_color": config.secondary_color,
            "accent_color": config.accent_color,
            "font_family": config.font_family,
            "custom_css": config.custom_css,
            "report_footer_text": config.report_footer_text,
            "report_footer_logo_url": config.report_footer_logo_url,
            "email_from_name": config.email_from_name,
            "email_reply_to": config.email_reply_to,
        }

    @router.put("")
    async def update_branding(
        body: UpdateBrandConfigRequest,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        org_id = principal.org_or_user
        store.upsert_brand_config(organization_id=org_id, fields=body.model_dump())
        return {"success": True}

    async def _upload_logo(
        *,
        asset_kind: str,
        file: UploadFile,
        principal: BrandingPrincipal,
    ) -> dict[str, Any]:
        org_id = principal.org_or_user
        data = await file.read()
        content_type = _validate_logo(
            content_type=file.content_type, size_bytes=len(data), settings=settings
        )
        asset_type = _LOGO_ASSET_TYPES[asset_kind]
        # The storage key is opaque; the logo store returns the URL the portal
        # proxies back to the branding service.
        storage_key = f"{org_id}/{asset_type}/{file.filename or 'logo'}"
        url = logo_store.put(storage_key=storage_key, content_type=content_type, data=data)
        store.create_brand_asset(
            organization_id=org_id,
            asset_type=asset_type,
            filename=file.filename or "logo",
            content_type=content_type,
            size_bytes=len(data),
            storage_key=storage_key,
        )
        store.set_logo_url(organization_id=org_id, asset_type=asset_type, logo_url=url)
        return {"logo_url": url, "size_bytes": len(data)}

    @router.post("/logo", response_model=LogoUploadResponse)
    async def upload_logo(
        file: Annotated[UploadFile, File(description="The logo image")],
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        try:
            return await _upload_logo(asset_kind="logo", file=file, principal=principal)
        except BrandingError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    @router.post("/logo-dark", response_model=LogoUploadResponse)
    async def upload_logo_dark(
        file: Annotated[UploadFile, File(description="The dark-mode logo image")],
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        try:
            return await _upload_logo(asset_kind="logo-dark", file=file, principal=principal)
        except BrandingError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    @router.delete("/logo")
    async def delete_logo(
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        org_id = principal.org_or_user
        store.set_logo_url(organization_id=org_id, asset_type="logo", logo_url=None)
        return {"success": True}

    @router.delete("/logo-dark")
    async def delete_logo_dark(
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        org_id = principal.org_or_user
        store.set_logo_url(organization_id=org_id, asset_type="logo_dark", logo_url=None)
        return {"success": True}

    return router


__all__ = ["build_router"]
