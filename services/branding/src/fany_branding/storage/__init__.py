"""Branding store (AGENTS_19).

Two backends, mirroring the AGENTS_08/13/14/15/16/17/18 store pattern:
  - :class:`InMemoryBrandingStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresBrandingStore` — production (schema in
    ``infra/init/branding_schema.sql``); constructed lazily so the service
    boots without the container.
"""

from fany_branding.storage.repository import (
    InMemoryBrandingStore,
    PostgresBrandingStore,
    build_store,
)
from fany_branding.storage.types import BrandingStore

__all__ = [
    "BrandingStore",
    "InMemoryBrandingStore",
    "PostgresBrandingStore",
    "build_store",
]
