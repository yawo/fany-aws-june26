"""Data room sync service (AGENTS_18 §2.5).

Drives a data room connection's sync: authenticate the provider, list
documents, upsert them into the store, and update the connection's
``sync_status``. Importing a synced document into a deal links it to a fany
document id (the ingestion service owns the document blob; the integrations
store keeps the link).

Hermetic by default: the mock providers return deterministic fixtures so the
sync contract is exercised without a live data room account (mirrors the
AGENTS_16 mock Stripe + AGENTS_08 mock Presidio).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, cast

from fany_integrations.errors import IntegrationsError
from fany_integrations.models import DataRoomDocument, ImportDocumentsResponse
from fany_integrations.providers import build_provider
from fany_integrations.storage import IntegrationsStore

log = logging.getLogger("fany_integrations.dataroom")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class DataRoomSyncService:
    """Sync documents from a data room provider (AGENTS_18 §2.5)."""

    def __init__(self, store: IntegrationsStore) -> None:
        self._store = store

    @property
    def store(self) -> IntegrationsStore:
        return self._store

    def _resolve_credentials(self, connection: Any) -> dict[str, Any]:
        """Resolve the connection's credentials from the credentials ref.

        v1: the credentials ref is the secret name; the integrations service
        reads it from the env (dev) or the secret provider (production). When
        the ref is empty (hermetic dev) the provider returns mock fixtures.
        """
        if not connection.credentials_ref:
            return {}
        # Dev fallback: the credentials ref is the env var name holding the
        # JSON credentials. Production plugs in the secret provider
        # (AGENTS_00 §secret provider abstraction).
        import json
        import os

        raw = os.environ.get(connection.credentials_ref)
        if not raw:
            return {}
        try:
            return cast(dict[str, Any], json.loads(raw))
        except json.JSONDecodeError:
            return {"access_token": raw}

    async def sync_documents(
        self,
        connection_id: str,
        *,
        folder_path: str | None = None,
    ) -> tuple[int, list[DataRoomDocument]]:
        """Sync documents for a connection. Returns (count, documents)."""
        connection = self._store.get_data_room_connection(connection_id)
        if connection is None:
            raise IntegrationsError(f"data room connection {connection_id!r} not found", status=404)
        self._store.set_data_room_sync_status(connection_id, status="syncing", error=None)
        try:
            provider = build_provider(
                connection.provider,
                self._resolve_credentials(connection),
            )
            authenticated = await provider.authenticate(self._resolve_credentials(connection))
            if not authenticated:
                self._store.set_data_room_sync_status(
                    connection_id,
                    status="failed",
                    error="provider authentication failed",
                )
                raise IntegrationsError(
                    f"provider {connection.provider!r} authentication failed",
                    status=401,
                )
            documents = await provider.list_documents(folder_path=folder_path)
            upserted: list[DataRoomDocument] = []
            for doc in documents:
                stored = self._store.upsert_data_room_document(
                    connection_id=connection_id,
                    external_id=doc.external_id,
                    name=doc.name,
                    path=doc.path,
                    size_bytes=doc.size_bytes,
                    mime_type=doc.mime_type,
                    last_modified_at=doc.last_modified_at,
                )
                upserted.append(stored)
            self._store.set_data_room_sync_status(
                connection_id,
                status="completed",
                error=None,
                last_sync_at=_now_iso(),
            )
            return len(upserted), upserted
        except IntegrationsError:
            raise
        except Exception as exc:
            log.warning("data room sync %s failed: %s", connection_id, exc)
            self._store.set_data_room_sync_status(connection_id, status="failed", error=str(exc))
            raise IntegrationsError(f"data room sync failed: {exc}", status=502) from exc

    async def import_documents(
        self,
        connection_id: str,
        *,
        document_ids: list[str],
        deal_id: str,
    ) -> ImportDocumentsResponse:
        """Import synced data room documents into a deal (AGENTS_18 §2.3).

        Links each document to a fany document id derived from the deal + the
        data room document id (the ingestion service owns the document blob;
        the integrations store keeps the link). Returns the imported count +
        the deal links.
        """
        imported = 0
        deals: list[dict[str, Any]] = []
        for document_id in document_ids:
            document = self._store.get_data_room_document(document_id)
            if document is None:
                raise IntegrationsError(f"data room document {document_id!r} not found", status=404)
            fany_document_id = _derive_fany_document_id(deal_id, document_id)
            self._store.link_data_room_document(document_id, fany_document_id)
            imported += 1
            deals.append(
                {
                    "deal_id": deal_id,
                    "document_id": document_id,
                    "fany_document_id": fany_document_id,
                    "name": document.name,
                }
            )
        return ImportDocumentsResponse(imported_count=imported, deals=deals)

    async def authenticate_provider(self, provider: str, credentials: dict[str, Any]) -> bool:
        """Validate credentials against a provider (AGENTS_18 §2.3 create flow)."""
        try:
            client = build_provider(provider, credentials)
            return await client.authenticate(credentials)
        except ValueError as exc:
            raise IntegrationsError(str(exc), status=400) from exc


def _derive_fany_document_id(deal_id: str, document_id: str) -> str:
    """Derive a stable fany document id for an imported data room document.

    The ingestion service (AGENTS_01) owns the document blob + the canonical
    ``documents.id``; the integrations store keeps the link so the import is
    idempotent (the same (deal, document) always resolves to the same id). In
    production the ingestion service creates the document row + returns the
    real id; v1 derives a stable placeholder so the hermetic service is honest
    about its contract.
    """
    import hashlib

    digest = hashlib.sha256(f"{deal_id}:{document_id}".encode()).hexdigest()
    # ULID-shaped (26 chars Crockford base32); this is a placeholder id the
    # ingestion service replaces with the real document ULID in production.
    return digest[:26].upper()


__all__ = ["DataRoomSyncService"]
