"""Auth store backends (AGENTS_15 §2.2).

Two backends, mirroring the AGENTS_08/13/14 store pattern:
  - :class:`InMemoryAuthStore` — hermetic tests + dev (seeds a default org +
    admin + analyst so the service is usable immediately).
  - :class:`PostgresAuthStore` — production (schema in
    ``infra/init/auth_schema.sql``); constructed lazily so the service boots
    without the container.
"""

from fany_auth.storage.repository import (
    InMemoryAuthStore,
    PostgresAuthStore,
    build_store,
)
from fany_auth.storage.types import AuthStore

__all__ = [
    "AuthStore",
    "InMemoryAuthStore",
    "PostgresAuthStore",
    "build_store",
]
