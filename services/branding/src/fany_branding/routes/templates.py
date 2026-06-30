"""Email template routes (AGENTS_19 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_branding.auth import BrandingPrincipal, require_principal
from fany_branding.errors import UnknownTemplateTypeError
from fany_branding.models import (
    EMAIL_TEMPLATE_TYPES,
    EmailTemplateListResponse,
    EmailTemplateResponse,
    PreviewEmailTemplateRequest,
    PreviewEmailTemplateResponse,
    UpdateEmailTemplateRequest,
)
from fany_branding.services.template_renderer import EmailTemplateRenderer
from fany_branding.storage import BrandingStore


def build_router(
    *,
    store: BrandingStore,
    renderer: EmailTemplateRenderer,
) -> APIRouter:
    router = APIRouter(prefix="/settings/email-templates", tags=["email-templates"])

    def _require_known_type(template_type: str) -> None:
        if template_type not in EMAIL_TEMPLATE_TYPES:
            raise HTTPException(
                status_code=404,
                detail=f"unknown template type {template_type!r}",
            )

    @router.get("", response_model=EmailTemplateListResponse)
    async def list_templates(
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.org_or_user
        custom_templates = {
            t.template_type: t for t in store.list_email_templates(organization_id=org_id)
        }
        items: list[dict[str, Any]] = []
        for template_type in EMAIL_TEMPLATE_TYPES:
            custom = custom_templates.get(template_type)
            items.append(
                {
                    "type": template_type,
                    "subject": (
                        custom.subject_template
                        if custom is not None
                        else _default_subject(template_type)
                    ),
                    "has_custom": custom is not None,
                    "last_updated": custom.updated_at if custom is not None else None,
                }
            )
        return {"templates": items}

    @router.get("/{template_type}", response_model=EmailTemplateResponse)
    async def get_template(
        template_type: str,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        _require_known_type(template_type)
        org_id = principal.org_or_user
        custom = store.get_email_template(organization_id=org_id, template_type=template_type)
        if custom is not None:
            subject_template = custom.subject_template
            body_template = custom.body_template
        else:
            subject_template, body_template = _default_templates(template_type)
        return {
            "type": template_type,
            "subject_template": subject_template,
            "body_template": body_template,
            "variables": renderer.variables_for(
                organization_id=org_id, template_type=template_type
            ),
        }

    @router.put("/{template_type}")
    async def update_template(
        template_type: str,
        body: UpdateEmailTemplateRequest,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        _require_known_type(template_type)
        org_id = principal.org_or_user
        # Variables are not validated at save time (AGENTS_19 §5).
        store.upsert_email_template(
            organization_id=org_id,
            template_type=template_type,
            subject_template=body.subject_template,
            body_template=body.body_template,
        )
        return {"success": True}

    @router.delete("/{template_type}")
    async def delete_template(
        template_type: str,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        _require_known_type(template_type)
        org_id = principal.org_or_user
        store.delete_email_template(organization_id=org_id, template_type=template_type)
        return {"success": True}

    @router.post("/{template_type}/preview", response_model=PreviewEmailTemplateResponse)
    async def preview_template(
        template_type: str,
        body: PreviewEmailTemplateRequest,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        _require_known_type(template_type)
        try:
            subject, body_html = renderer.preview(
                template_type=template_type,
                subject_template=body.subject_template,
                body_template=body.body_template,
                sample_data=body.sample_data,
            )
        except UnknownTemplateTypeError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"subject": subject, "body_html": body_html}

    return router


def _default_templates(template_type: str) -> tuple[str, str]:
    from fany_branding.services.template_renderer import DEFAULT_TEMPLATES

    default = DEFAULT_TEMPLATES[template_type]
    return default["subject"], default["body"]


def _default_subject(template_type: str) -> str:
    return _default_templates(template_type)[0]


__all__ = ["build_router"]
