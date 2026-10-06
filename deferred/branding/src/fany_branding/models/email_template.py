"""Email template models (AGENTS_19 §2.2 + §2.3).

``CustomEmailTemplate`` mirrors the ``custom_email_templates`` table; one row
per (organization_id, template_type). The renderer falls back to the platform
default templates when no custom row exists (AGENTS_19 §2.7).
"""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

#: Email template types the platform ships default templates for
#: (AGENTS_19 §2.7 ``DEFAULT_TEMPLATES`` keys). Mirrors the
#: ``template_type`` column check so the store + postgres backend agree.
EMAIL_TEMPLATE_TYPES: tuple[str, ...] = (
    "analysis_complete",
    "invite",
    "alert",
    "password_reset",
)


class CustomEmailTemplate(BaseModel):
    """One row from ``custom_email_templates`` (AGENTS_19 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    organization_id: ULID
    template_type: str
    subject_template: str
    body_template: str
    created_at: str
    updated_at: str


class EmailTemplateListItem(BaseModel):
    """One row of ``GET /settings/email-templates`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    type: str
    subject: str
    has_custom: bool
    last_updated: str | None = None


class EmailTemplateListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    templates: list[EmailTemplateListItem]


class EmailTemplateResponse(BaseModel):
    """Response of ``GET /settings/email-templates/{type}`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    type: str
    subject_template: str
    body_template: str
    variables: list[str]


class UpdateEmailTemplateRequest(BaseModel):
    """Body of ``PUT /settings/email-templates/{type}`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    subject_template: str = Field(min_length=1, max_length=1000)
    body_template: str = Field(min_length=1, max_length=100_000)


class PreviewEmailTemplateRequest(BaseModel):
    """Body of ``POST /settings/email-templates/{type}/preview`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    subject_template: str = Field(min_length=1, max_length=1000)
    body_template: str = Field(min_length=1, max_length=100_000)
    sample_data: dict[str, object] = Field(default_factory=dict)


class PreviewEmailTemplateResponse(BaseModel):
    """Response of ``POST /settings/email-templates/{type}/preview`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    body_html: str


__all__ = [
    "CustomEmailTemplate",
    "EMAIL_TEMPLATE_TYPES",
    "EmailTemplateListItem",
    "EmailTemplateListResponse",
    "EmailTemplateResponse",
    "PreviewEmailTemplateRequest",
    "PreviewEmailTemplateResponse",
    "UpdateEmailTemplateRequest",
]
