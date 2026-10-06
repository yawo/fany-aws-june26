"""Brand configuration models (AGENTS_19 §2.2 + §2.3).

``BrandConfiguration`` mirrors the ``brand_configurations`` table; one row per
organization (org id is the primary key). The models round-trip through both
the in-memory store (hermetic tests) and the postgres backend (production;
schema in ``infra/init/branding_schema.sql``).
"""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

from fany_branding.settings import (
    DEFAULT_ACCENT_COLOR,
    DEFAULT_FONT_FAMILY,
    DEFAULT_PRIMARY_COLOR,
    DEFAULT_SECONDARY_COLOR,
)

#: Maximum lengths mirror the schema VARCHAR bounds (AGENTS_19 §2.2).
MAX_COLOR_LEN: int = 7
MAX_FONT_LEN: int = 100
MAX_FROM_NAME_LEN: int = 100
MAX_REPLY_TO_LEN: int = 255
MAX_URL_LEN: int = 500


class BrandConfiguration(BaseModel):
    """One row from ``brand_configurations`` (AGENTS_19 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    organization_id: ULID
    logo_url: str | None = None
    logo_url_dark: str | None = None
    primary_color: str = DEFAULT_PRIMARY_COLOR
    secondary_color: str = DEFAULT_SECONDARY_COLOR
    accent_color: str = DEFAULT_ACCENT_COLOR
    font_family: str = DEFAULT_FONT_FAMILY
    custom_css: str | None = None
    report_footer_text: str | None = None
    report_footer_logo_url: str | None = None
    email_from_name: str | None = None
    email_reply_to: str | None = None
    created_at: str
    updated_at: str


class BrandConfigResponse(BaseModel):
    """Response of ``GET /settings/branding`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    logo_url: str | None = None
    logo_url_dark: str | None = None
    primary_color: str
    secondary_color: str
    accent_color: str
    font_family: str
    custom_css: str | None = None
    report_footer_text: str | None = None
    report_footer_logo_url: str | None = None
    email_from_name: str | None = None
    email_reply_to: str | None = None


class UpdateBrandConfigRequest(BaseModel):
    """Body of ``PUT /settings/branding`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    primary_color: str = Field(min_length=7, max_length=7)
    secondary_color: str = Field(min_length=7, max_length=7)
    accent_color: str = Field(min_length=7, max_length=7)
    font_family: str = Field(min_length=1, max_length=MAX_FONT_LEN)
    custom_css: str | None = Field(default=None, max_length=50_000)
    report_footer_text: str | None = Field(default=None, max_length=1000)
    email_from_name: str | None = Field(default=None, max_length=MAX_FROM_NAME_LEN)
    email_reply_to: str | None = Field(default=None, max_length=MAX_REPLY_TO_LEN)


class LogoUploadResponse(BaseModel):
    """Response of ``POST /settings/branding/logo[-dark]`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    logo_url: str
    size_bytes: int


__all__ = [
    "BrandConfigResponse",
    "BrandConfiguration",
    "LogoUploadResponse",
    "UpdateBrandConfigRequest",
]
