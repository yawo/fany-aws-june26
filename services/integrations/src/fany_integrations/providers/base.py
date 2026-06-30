"""Data room provider interface (AGENTS_18 §2.5).

Every data room connector implements :class:`DataRoomProvider`. The provider is
constructed with the connection's stored credentials (resolved from the secret
ref by the dataroom sync service) and exposes ``list_documents`` /
``download_document`` / OAuth helpers.

Hermetic by default: the in-memory store + the mock providers (datasite,
intralinks, ansarada, google_drive, sharepoint) all return deterministic
fixtures so the service + tests exercise the full sync contract without a live
data room account (mirrors the AGENTS_08 Presidio mock + AGENTS_16 mock
Stripe). Live providers construct their httpx client lazily so the service
boots without the SDK configured.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DataRoomDocument:
    """A document listed by a data room provider (AGENTS_18 §2.5)."""

    external_id: str
    name: str
    path: str | None
    size_bytes: int | None
    mime_type: str | None
    last_modified_at: str | None
    download_url: str | None


class DataRoomProvider(ABC):
    """Provider interface every data room connector satisfies (AGENTS_18 §2.5)."""

    #: Provider id (matches ``DATAROOM_PROVIDERS``). Subclasses set this.
    provider_id: str = ""

    @abstractmethod
    async def authenticate(self, credentials: dict[str, Any]) -> bool:
        """Validate credentials and return success."""

    @abstractmethod
    async def list_documents(
        self,
        folder_path: str | None = None,
        recursive: bool = True,
    ) -> list[DataRoomDocument]:
        """List documents in the data room."""

    @abstractmethod
    async def download_document(self, external_id: str) -> bytes:
        """Download document content."""

    async def get_authorization_url(self, redirect_uri: str) -> str | None:
        """Return OAuth authorization URL (if applicable). ``None`` otherwise."""
        return None

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        """Exchange OAuth code for credentials. Empty for token providers."""
        return {}


__all__ = ["DataRoomDocument", "DataRoomProvider"]
