"""Brand configuration loader for the output service (AGENTS_19 §2.9).

The output service does not own brand state; it resolves a brand config from
the branding service over HTTP (production) and falls back to the platform
default brand when no branding service is configured (hermetic tests + dev).
The loader is the single seam :class:`PackRenderer` consumes via
:class:`BrandConfig`; the renderer never imports the branding package directly
(so the output service stays decoupled from the branding service).

Hermetic by default: :class:`NullBrandLoader` returns ``None`` so the renderer
falls back to :data:`DEFAULT_BRAND` (mirrors the AGENTS_18 lazy-client pattern).
"""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

from fany_output.render import BrandConfig

log = logging.getLogger("fany_output.brand_loader")


@runtime_checkable
class BrandLoader(Protocol):
    """Resolve a :class:`BrandConfig` for an organization (AGENTS_19 §2.4)."""

    def load(self, organization_id: str) -> BrandConfig | None: ...


class NullBrandLoader:
    """Hermetic loader: returns ``None`` so the renderer uses the default."""

    def load(self, organization_id: str) -> BrandConfig | None:
        return None


class HttpBrandLoader:  # pragma: no cover - integration only
    """Production loader: GET /settings/branding from the branding service.

    Constructed lazily so the output service boots without a live branding
    service (the renderer falls back to the default brand). The branding
    service is browser-only behind the BFF; the output service calls it
    server-side with the BFF-stamped scoping headers (mirrors the
    AGENTS_18 server-to-server seam).
    """

    def __init__(self, base_url: str, *, timeout: float = 5.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client: Any = None

    def _connect(self) -> Any:
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.Client(base_url=self._base_url, timeout=self._timeout)
        return self._client

    def load(self, organization_id: str) -> BrandConfig | None:
        try:
            client = self._connect()
            resp = client.get(
                "/settings/branding",
                headers={
                    "X-User-Id": organization_id,
                    "X-User-Role": "admin",
                    "X-User-Org": organization_id,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return BrandConfig.model_validate(data)
        except Exception as exc:
            log.warning("brand load for %s failed: %s", organization_id, exc)
            return None


def build_brand_loader(base_url: str | None = None) -> BrandLoader:
    """Factory: ``HttpBrandLoader`` when a base URL is set, else hermetic."""
    if base_url:
        return HttpBrandLoader(base_url)
    return NullBrandLoader()


__all__ = [
    "BrandLoader",
    "HttpBrandLoader",
    "NullBrandLoader",
    "build_brand_loader",
]
