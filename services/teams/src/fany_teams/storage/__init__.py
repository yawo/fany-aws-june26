"""Teams store (AGENTS_17).

Two backends, mirroring the AGENTS_08/13/14/15/16 store pattern:
  - :class:`InMemoryTeamsStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresTeamsStore` — production (schema in
    ``infra/init/teams_schema.sql``); constructed lazily so the service boots
    without the container.
"""

from fany_teams.storage.repository import (
    InMemoryTeamsStore,
    PostgresTeamsStore,
    build_store,
)
from fany_teams.storage.types import TeamsStore

__all__ = [
    "InMemoryTeamsStore",
    "PostgresTeamsStore",
    "TeamsStore",
    "build_store",
]
