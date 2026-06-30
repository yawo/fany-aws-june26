"""Admin store (AGENTS_14).

Two backends, mirroring the AGENTS_08/13 store pattern:
  - :class:`InMemoryAdminStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresAdminStore` — production (schema in
    ``infra/init/admin_schema.sql``); constructed lazily so the service boots
    without the container (the API falls back to in-memory in dev).
"""

from fany_admin.storage.repository import (
    InMemoryAdminStore,
    PostgresAdminStore,
    build_store,
)
from fany_admin.storage.types import AdminStore

__all__ = [
    "AdminStore",
    "InMemoryAdminStore",
    "PostgresAdminStore",
    "build_store",
]
