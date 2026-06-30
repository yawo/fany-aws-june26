"""Data room provider factory (AGENTS_18 §2.5).

Each provider is constructed with the connection's stored credentials (resolved
from the secret ref by the dataroom sync service). The factory is the single
seam the dataroom sync service talks to; the route layer never instantiates a
provider directly (mirrors the AGENTS_16 StripeClient factory).
"""

from __future__ import annotations

from typing import Any

from fany_integrations.providers.base import DataRoomDocument, DataRoomProvider
from fany_integrations.providers.datasite import DatasiteProvider
from fany_integrations.providers.oauth_providers import (
    AnsaradaProvider,
    GoogleDriveProvider,
    IntralinksProvider,
    SharePointProvider,
)

#: OAuth providers return an authorization URL from ``get_authorization_url``.
OAUTH_PROVIDERS: frozenset[str] = frozenset({"google_drive", "sharepoint"})


_PROVIDER_CLASSES: dict[str, type[DataRoomProvider]] = {
    "datasite": DatasiteProvider,
    "intralinks": IntralinksProvider,
    "ansarada": AnsaradaProvider,
    "google_drive": GoogleDriveProvider,
    "sharepoint": SharePointProvider,
}


def build_provider(provider: str, credentials: dict[str, Any]) -> DataRoomProvider:
    """Construct a data room provider from the provider id + credentials."""
    cls = _PROVIDER_CLASSES.get(provider)
    if cls is None:
        raise ValueError(f"unknown data room provider {provider!r}")
    instance: DataRoomProvider = cls(credentials)  # type: ignore[call-arg]
    return instance


def is_oauth_provider(provider: str) -> bool:
    """Return ``True`` when ``provider`` is an OAuth provider."""
    return provider in OAUTH_PROVIDERS


__all__ = [
    "AnsaradaProvider",
    "DataRoomDocument",
    "DataRoomProvider",
    "DatasiteProvider",
    "GoogleDriveProvider",
    "IntralinksProvider",
    "OAUTH_PROVIDERS",
    "SharePointProvider",
    "build_provider",
    "is_oauth_provider",
]
