"""Billing store (AGENTS_16).

Two backends, mirroring the AGENTS_08/13/14/15 store pattern:
  - :class:`InMemoryBillingStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresBillingStore` — production (schema in
    ``infra/init/billing_schema.sql``); constructed lazily so the service boots
    without the container.
"""

from fany_billing.storage.repository import (
    InMemoryBillingStore,
    PostgresBillingStore,
    build_store,
)
from fany_billing.storage.types import BillingStore

__all__ = [
    "BillingStore",
    "InMemoryBillingStore",
    "PostgresBillingStore",
    "build_store",
]
