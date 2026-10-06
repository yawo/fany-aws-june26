"""Integrations store (AGENTS_18).

Two backends, mirroring the AGENTS_08/13/14/15/16/17 store pattern:
  - :class:`InMemoryIntegrationsStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresIntegrationsStore` — production (schema in
    ``infra/init/integrations_schema.sql``); constructed lazily so the service
    boots without the container.
"""

from fany_integrations.storage.repository import (
    DuplicateDataRoomError,
    InMemoryIntegrationsStore,
    PostgresIntegrationsStore,
    build_store,
)
from fany_integrations.storage.types import IntegrationsStore

__all__ = [
    "DuplicateDataRoomError",
    "InMemoryIntegrationsStore",
    "IntegrationsStore",
    "PostgresIntegrationsStore",
    "build_store",
]
