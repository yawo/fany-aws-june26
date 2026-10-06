"""Branding store protocol (AGENTS_19 §2.2).

The store owns the ``brand_configurations``, ``custom_domains``,
``custom_email_templates``, and ``brand_assets`` tables. The ``organizations``
table is owned by the admin service (AGENTS_14 admin_schema.sql); the branding
service reads organization ids through the brand / domain / template rows it
owns (mirrors the AGENTS_16/17/18 billing + teams + integrations store
posture: hermetic in-memory seeds so the service is usable without a live
admin service).

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16/17/18). The postgres backend is constructed
lazily so the service boots without the container; schema lives in
``infra/init/branding_schema.sql``.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fany_branding.models import (
    BrandAsset,
    BrandConfiguration,
    CustomDomain,
    CustomEmailTemplate,
)


@runtime_checkable
class BrandingStore(Protocol):
    """Persistence for brand configs, custom domains, email templates, assets."""

    # --- brand configuration --------------------------------------------
    def get_brand_config(self, organization_id: str) -> BrandConfiguration | None: ...

    def upsert_brand_config(
        self,
        *,
        organization_id: str,
        fields: dict[str, Any],
    ) -> BrandConfiguration: ...

    def set_logo_url(
        self,
        *,
        organization_id: str,
        asset_type: str,
        logo_url: str | None,
    ) -> BrandConfiguration: ...

    # --- brand assets ---------------------------------------------------
    def create_brand_asset(
        self,
        *,
        organization_id: str,
        asset_type: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        storage_key: str,
    ) -> BrandAsset: ...

    def get_brand_asset(self, asset_id: str) -> BrandAsset | None: ...

    def list_brand_assets(
        self, *, organization_id: str, asset_type: str | None = None
    ) -> list[BrandAsset]: ...

    def delete_brand_asset(self, asset_id: str) -> bool: ...

    # --- custom domains -------------------------------------------------
    def create_custom_domain(
        self,
        *,
        organization_id: str,
        domain: str,
        verification_token: str,
        cname_target: str,
    ) -> CustomDomain: ...

    def get_custom_domain(self, domain_id: str) -> CustomDomain | None: ...

    def list_custom_domains(self, *, organization_id: str) -> list[CustomDomain]: ...

    def update_custom_domain(self, domain_id: str, patch: dict[str, Any]) -> CustomDomain: ...

    def delete_custom_domain(self, domain_id: str) -> bool: ...

    def find_active_domain(self, domain: str) -> CustomDomain | None: ...

    # --- email templates ------------------------------------------------
    def get_email_template(
        self, *, organization_id: str, template_type: str
    ) -> CustomEmailTemplate | None: ...

    def upsert_email_template(
        self,
        *,
        organization_id: str,
        template_type: str,
        subject_template: str,
        body_template: str,
    ) -> CustomEmailTemplate: ...

    def delete_email_template(self, *, organization_id: str, template_type: str) -> bool: ...

    def list_email_templates(self, *, organization_id: str) -> list[CustomEmailTemplate]: ...

    def close(self) -> None: ...


__all__ = ["BrandingStore"]
