"""Data room models (AGENTS_18 §2.2 + §2.3).

``DataRoomConnection`` mirrors ``data_room_connections``; ``DataRoomDocument``
mirrors ``data_room_documents``. The models round-trip through both the
in-memory store (hermetic tests) and the postgres backend (production; schema
in ``infra/init/integrations_schema.sql``).
"""

from __future__ import annotations

from typing import Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

#: Supported data room providers (AGENTS_18 §2.3 + §2.5). The provider id is
#: the discriminator for the provider factory in
#: :mod:`fany_integrations.providers`.
DATAROOM_PROVIDERS: tuple[str, ...] = (
    "datasite",
    "intralinks",
    "ansarada",
    "google_drive",
    "sharepoint",
)


class DataRoomConnection(BaseModel):
    """One row from ``data_room_connections`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    provider: str
    name: str
    credentials_ref: str
    config: dict[str, Any] = Field(default_factory=dict)
    last_sync_at: str | None = None
    sync_status: str = "never"
    sync_error: str | None = None
    enabled: bool = True
    created_at: str
    updated_at: str


class CreateDataRoomRequest(BaseModel):
    """Body of ``POST /settings/data-rooms`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    name: str = Field(min_length=1, max_length=255)
    credentials: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict)


class CreateDataRoomResponse(BaseModel):
    """Response of ``POST /settings/data-rooms`` (returns the connection id).

    ``authorization_url`` is set for OAuth providers (google_drive, sharepoint)
    when the provider can build one from the supplied credentials/config;
    ``None`` for token-based providers (datasite, intralinks, ansarada).
    """

    model_config = ConfigDict(extra="forbid")

    id: ULID
    authorization_url: str | None = None


class DataRoomListItem(BaseModel):
    """One row of ``GET /settings/data-rooms`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    provider: str
    name: str
    last_sync_at: str | None = None
    sync_status: str
    document_count: int = 0
    enabled: bool = True


class DataRoomListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connections: list[DataRoomListItem]


class DataRoomDetailResponse(BaseModel):
    """Body of ``GET /settings/data-rooms/{id}`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    provider: str
    name: str
    config: dict[str, Any] = Field(default_factory=dict)
    last_sync_at: str | None = None
    sync_status: str
    document_count: int = 0


class DataRoomDocument(BaseModel):
    """One row from ``data_room_documents`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    connection_id: ULID
    external_id: str
    name: str
    path: str | None = None
    size_bytes: int | None = None
    mime_type: str | None = None
    last_modified_at: str | None = None
    synced_at: str
    fany_document_id: ULID | None = None


class DataRoomDocumentListItem(BaseModel):
    """One row of ``GET /settings/data-rooms/{id}/documents`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    path: str | None = None
    size_bytes: int | None = None
    last_modified_at: str | None = None
    synced: bool
    fany_document_id: ULID | None = None


class DataRoomDocumentListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[DataRoomDocumentListItem]
    total: int


class ImportDocumentsRequest(BaseModel):
    """Body of ``POST /settings/data-rooms/{id}/documents/import``."""

    model_config = ConfigDict(extra="forbid")

    document_ids: list[str] = Field(min_length=1)
    deal_id: str


class ImportDocumentsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    imported_count: int
    deals: list[dict[str, Any]] = Field(default_factory=list)


class SyncDocumentsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sync_started: bool
    estimated_documents: int


__all__ = [
    "CreateDataRoomRequest",
    "CreateDataRoomResponse",
    "DATAROOM_PROVIDERS",
    "DataRoomConnection",
    "DataRoomDetailResponse",
    "DataRoomDocument",
    "DataRoomDocumentListItem",
    "DataRoomDocumentListResponse",
    "DataRoomListItem",
    "DataRoomListResponse",
    "ImportDocumentsRequest",
    "ImportDocumentsResponse",
    "SyncDocumentsResponse",
]
