"""Brand asset models (AGENTS_19 §2.2).

``BrandAsset`` mirrors the ``brand_assets`` table; one row per uploaded logo
or other branded asset. Assets are stored in object storage (the storage_key
column) and referenced by URL from ``brand_configurations``.
"""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict

#: Asset types the branding service stores (AGENTS_19 §2.2 ``asset_type``).
ASSET_TYPES: tuple[str, ...] = ("logo", "logo_dark", "report_footer_logo")


class BrandAsset(BaseModel):
    """One row from ``brand_assets`` (AGENTS_19 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    asset_type: str
    filename: str
    content_type: str
    size_bytes: int
    storage_key: str
    created_at: str


__all__ = ["ASSET_TYPES", "BrandAsset"]
