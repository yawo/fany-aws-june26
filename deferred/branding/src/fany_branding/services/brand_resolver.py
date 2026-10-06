"""Brand configuration resolution (AGENTS_19 §2.4).

:class:`BrandResolver` is the single seam the PDF generator + the portal BFF
talk to when they need a brand config for a deal/organization. It reads the
org-scoped ``brand_configurations`` row and falls back to the platform default
brand when no custom row exists (AGENTS_19 §2.4 ``get_default_brand``).

The resolver also exposes :meth:`resolve_by_domain` so the custom-domain
nginx/BFF path can look up the brand for a request's ``Host`` header
(AGENTS_19 §2.4 ``resolve_by_domain`` + §3 domain routing).
"""

from __future__ import annotations

from typing import Any

from fany_branding.settings import (
    DEFAULT_ACCENT_COLOR,
    DEFAULT_EMAIL_FROM_NAME,
    DEFAULT_EMAIL_REPLY_TO,
    DEFAULT_FONT_FAMILY,
    DEFAULT_PRIMARY_COLOR,
    DEFAULT_REPORT_FOOTER_TEXT,
    DEFAULT_SECONDARY_COLOR,
)
from fany_branding.storage import BrandingStore


def get_default_brand() -> dict[str, Any]:
    """Platform default brand (AGENTS_19 §2.4 ``get_default_brand``)."""
    return {
        "logo_url": "/static/logo.svg",
        "logo_url_dark": "/static/logo-dark.svg",
        "primary_color": DEFAULT_PRIMARY_COLOR,
        "secondary_color": DEFAULT_SECONDARY_COLOR,
        "accent_color": DEFAULT_ACCENT_COLOR,
        "font_family": DEFAULT_FONT_FAMILY,
        "custom_css": None,
        "report_footer_text": DEFAULT_REPORT_FOOTER_TEXT,
        "report_footer_logo_url": None,
        "email_from_name": DEFAULT_EMAIL_FROM_NAME,
        "email_reply_to": DEFAULT_EMAIL_REPLY_TO,
    }


class BrandResolver:
    """Resolve a brand config for an organization / custom domain."""

    def __init__(self, store: BrandingStore) -> None:
        self._store = store

    @property
    def store(self) -> BrandingStore:
        return self._store

    def get_brand_config(self, organization_id: str) -> dict[str, Any]:
        """Return the merged brand config for ``organization_id``.

        Falls back to :func:`get_default_brand` when no custom row exists, but
        always layers the configured colors / fonts on top of the defaults so
        a partial config is still a complete config (mirrors the
        ``get_default_brand`` fallback in AGENTS_19 §2.4).
        """
        config = self._store.get_brand_config(organization_id)
        base = get_default_brand()
        if config is None:
            return base
        return {
            "logo_url": config.logo_url if config.logo_url is not None else base["logo_url"],
            "logo_url_dark": (
                config.logo_url_dark if config.logo_url_dark is not None else base["logo_url_dark"]
            ),
            "primary_color": config.primary_color or DEFAULT_PRIMARY_COLOR,
            "secondary_color": config.secondary_color or DEFAULT_SECONDARY_COLOR,
            "accent_color": config.accent_color or DEFAULT_ACCENT_COLOR,
            "font_family": config.font_family or DEFAULT_FONT_FAMILY,
            "custom_css": config.custom_css,
            "report_footer_text": (
                config.report_footer_text
                if config.report_footer_text is not None
                else base["report_footer_text"]
            ),
            "report_footer_logo_url": config.report_footer_logo_url,
            "email_from_name": config.email_from_name or DEFAULT_EMAIL_FROM_NAME,
            "email_reply_to": config.email_reply_to or DEFAULT_EMAIL_REPLY_TO,
        }

    def resolve_by_domain(self, domain: str) -> dict[str, Any] | None:
        """Resolve a brand config from a custom-domain ``Host`` header.

        Returns ``None`` when no ``active`` custom domain matches (AGENTS_19
        §2.4 ``resolve_by_domain``; only ``active`` domains have a provisioned
        TLS certificate, so non-active domains never serve the portal).
        """
        custom_domain = self._store.find_active_domain(domain)
        if custom_domain is None:
            return None
        return self.get_brand_config(custom_domain.organization_id)


__all__ = ["BrandResolver", "get_default_brand"]
