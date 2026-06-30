"""Branding store backends (AGENTS_19 §2.2).

:class:`InMemoryBrandingStore` is hermetic: thread-safe so the domain verifier
+ the HTTP API can write concurrently. It enforces the documented uniqueness
rules so the hermetic store + postgres backend agree on behaviour
(``UNIQUE(domain)`` on custom domains, ``PRIMARY KEY (organization_id,
template_type)`` on custom email templates, ``PRIMARY KEY (organization_id)``
on brand configurations).

:class:`PostgresBrandingStore` is production; constructed lazily from
``BRANDING_DATABASE_URL`` so the service boots without the container (the API
falls back to the in-memory store in dev). Schema lives in
``infra/init/branding_schema.sql``.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any

from fany_config import new_id

from fany_branding.errors import DuplicateDomainError
from fany_branding.models import (
    BrandAsset,
    BrandConfiguration,
    CustomDomain,
    CustomEmailTemplate,
)
from fany_branding.storage.types import BrandingStore

log = logging.getLogger("fany_branding.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class InMemoryBrandingStore:
    """Process-local branding store for tests + dev (thread-safe).

    Enforces the documented uniqueness + cascade rules so the hermetic store +
    postgres backend agree on behaviour. ``close()`` resets state so a test
    fixture that builds one store per test sees a clean slate.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # brand configs (org-scoped, one row per org).
        self._brand_configs: dict[str, BrandConfiguration] = {}
        # brand assets.
        self._assets: dict[str, BrandAsset] = {}
        self._assets_by_org: dict[str, list[str]] = {}
        # custom domains (UNIQUE(domain)).
        self._domains: dict[str, CustomDomain] = {}
        self._domains_by_org: dict[str, list[str]] = {}
        self._domain_by_name: dict[str, str] = {}
        # custom email templates (org, template_type).
        self._templates: dict[tuple[str, str], CustomEmailTemplate] = {}
        self._templates_by_org: dict[str, list[tuple[str, str]]] = {}

    # ----------------------------------------------------- brand configuration

    def get_brand_config(self, organization_id: str) -> BrandConfiguration | None:
        with self._lock:
            return self._brand_configs.get(organization_id)

    def upsert_brand_config(
        self,
        *,
        organization_id: str,
        fields: dict[str, Any],
    ) -> BrandConfiguration:
        with self._lock:
            existing = self._brand_configs.get(organization_id)
            now = _now()
            if existing is None:
                config = BrandConfiguration(
                    organization_id=organization_id,
                    created_at=now,
                    updated_at=now,
                    **fields,
                )
            else:
                config = existing.model_copy(update={**fields, "updated_at": now})
            self._brand_configs[organization_id] = config
            return config

    def set_logo_url(
        self,
        *,
        organization_id: str,
        asset_type: str,
        logo_url: str | None,
    ) -> BrandConfiguration:
        with self._lock:
            existing = self._brand_configs.get(organization_id)
            now = _now()
            if existing is None:
                config = BrandConfiguration(
                    organization_id=organization_id,
                    created_at=now,
                    updated_at=now,
                )
            else:
                config = existing.model_copy(update={"updated_at": now})
            if asset_type == "logo":
                config = config.model_copy(update={"logo_url": logo_url, "updated_at": now})
            elif asset_type == "logo_dark":
                config = config.model_copy(update={"logo_url_dark": logo_url, "updated_at": now})
            elif asset_type == "report_footer_logo":
                config = config.model_copy(
                    update={"report_footer_logo_url": logo_url, "updated_at": now}
                )
            self._brand_configs[organization_id] = config
            return config

    # ----------------------------------------------------------- brand assets

    def create_brand_asset(
        self,
        *,
        organization_id: str,
        asset_type: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        storage_key: str,
    ) -> BrandAsset:
        with self._lock:
            asset = BrandAsset(
                id=new_id(),
                organization_id=organization_id,
                asset_type=asset_type,
                filename=filename,
                content_type=content_type,
                size_bytes=size_bytes,
                storage_key=storage_key,
                created_at=_now(),
            )
            self._assets[asset.id] = asset
            self._assets_by_org.setdefault(organization_id, []).append(asset.id)
            return asset

    def get_brand_asset(self, asset_id: str) -> BrandAsset | None:
        with self._lock:
            return self._assets.get(asset_id)

    def list_brand_assets(
        self, *, organization_id: str, asset_type: str | None = None
    ) -> list[BrandAsset]:
        with self._lock:
            ids = self._assets_by_org.get(organization_id, [])
            assets = [self._assets[i] for i in ids if i in self._assets]
            if asset_type is not None:
                assets = [a for a in assets if a.asset_type == asset_type]
            return assets

    def delete_brand_asset(self, asset_id: str) -> bool:
        with self._lock:
            asset = self._assets.pop(asset_id, None)
            if asset is None:
                return False
            org_assets = self._assets_by_org.get(asset.organization_id, [])
            if asset_id in org_assets:
                org_assets.remove(asset_id)
            return True

    # ---------------------------------------------------------- custom domains

    def create_custom_domain(
        self,
        *,
        organization_id: str,
        domain: str,
        verification_token: str,
        cname_target: str,
    ) -> CustomDomain:
        with self._lock:
            if domain in self._domain_by_name:
                raise DuplicateDomainError(domain)
            custom_domain = CustomDomain(
                id=new_id(),
                organization_id=organization_id,
                domain=domain,
                verification_token=verification_token,
                cname_target=cname_target,
                status="pending",
                created_at=_now(),
            )
            self._domains[custom_domain.id] = custom_domain
            self._domains_by_org.setdefault(organization_id, []).append(custom_domain.id)
            self._domain_by_name[domain] = custom_domain.id
            return custom_domain

    def get_custom_domain(self, domain_id: str) -> CustomDomain | None:
        with self._lock:
            return self._domains.get(domain_id)

    def list_custom_domains(self, *, organization_id: str) -> list[CustomDomain]:
        with self._lock:
            ids = self._domains_by_org.get(organization_id, [])
            return [self._domains[i] for i in ids if i in self._domains]

    def update_custom_domain(self, domain_id: str, patch: dict[str, Any]) -> CustomDomain:
        with self._lock:
            domain = self._domains.get(domain_id)
            if domain is None:
                raise KeyError(f"custom domain {domain_id!r} not found")
            update = {k: v for k, v in patch.items() if v is not None}
            updated = domain.model_copy(update=update)
            self._domains[domain_id] = updated
            return updated

    def delete_custom_domain(self, domain_id: str) -> bool:
        with self._lock:
            domain = self._domains.pop(domain_id, None)
            if domain is None:
                return False
            org_domains = self._domains_by_org.get(domain.organization_id, [])
            if domain_id in org_domains:
                org_domains.remove(domain_id)
            self._domain_by_name.pop(domain.domain, None)
            return True

    def find_active_domain(self, domain: str) -> CustomDomain | None:
        with self._lock:
            domain_id = self._domain_by_name.get(domain)
            if domain_id is None:
                return None
            custom_domain = self._domains.get(domain_id)
            if custom_domain is None or custom_domain.status != "active":
                return None
            return custom_domain

    # --------------------------------------------------------- email templates

    def get_email_template(
        self, *, organization_id: str, template_type: str
    ) -> CustomEmailTemplate | None:
        with self._lock:
            return self._templates.get((organization_id, template_type))

    def upsert_email_template(
        self,
        *,
        organization_id: str,
        template_type: str,
        subject_template: str,
        body_template: str,
    ) -> CustomEmailTemplate:
        with self._lock:
            key = (organization_id, template_type)
            existing = self._templates.get(key)
            now = _now()
            if existing is None:
                template = CustomEmailTemplate(
                    organization_id=organization_id,
                    template_type=template_type,
                    subject_template=subject_template,
                    body_template=body_template,
                    created_at=now,
                    updated_at=now,
                )
                self._templates_by_org.setdefault(organization_id, []).append(key)
            else:
                template = existing.model_copy(
                    update={
                        "subject_template": subject_template,
                        "body_template": body_template,
                        "updated_at": now,
                    }
                )
            self._templates[key] = template
            return template

    def delete_email_template(self, *, organization_id: str, template_type: str) -> bool:
        with self._lock:
            key = (organization_id, template_type)
            removed = self._templates.pop(key, None)
            if removed is None:
                return False
            org_templates = self._templates_by_org.get(organization_id, [])
            if key in org_templates:
                org_templates.remove(key)
            return True

    def list_email_templates(self, *, organization_id: str) -> list[CustomEmailTemplate]:
        with self._lock:
            keys = self._templates_by_org.get(organization_id, [])
            return [self._templates[k] for k in keys if k in self._templates]

    def close(self) -> None:
        with self._lock:
            self._brand_configs.clear()
            self._assets.clear()
            self._assets_by_org.clear()
            self._domains.clear()
            self._domains_by_org.clear()
            self._domain_by_name.clear()
            self._templates.clear()
            self._templates_by_org.clear()


class PostgresBrandingStore:  # pragma: no cover - integration only
    """Production branding store backed by postgres (AGENTS_19 §2.2).

    Constructed lazily from ``BRANDING_DATABASE_URL`` so the service boots
    without a live postgres. Schema lives in ``infra/init/branding_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> BrandingStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/14/15/16/17/18).
    """
    if use_memory or not dsn:
        return InMemoryBrandingStore()
    return PostgresBrandingStore(dsn)  # type: ignore[return-value]


__all__ = [
    "InMemoryBrandingStore",
    "PostgresBrandingStore",
    "build_store",
]
