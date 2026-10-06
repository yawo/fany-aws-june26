"""Data room connector routes (AGENTS_18 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from fany_integrations.auth import IntegrationsPrincipal, require_principal
from fany_integrations.errors import IntegrationsError
from fany_integrations.models.dataroom import (
    CreateDataRoomRequest,
    CreateDataRoomResponse,
    DataRoomDetailResponse,
    DataRoomDocumentListResponse,
    DataRoomListResponse,
    ImportDocumentsRequest,
    ImportDocumentsResponse,
    SyncDocumentsResponse,
)
from fany_integrations.providers import build_provider, is_oauth_provider
from fany_integrations.services import DataRoomSyncService
from fany_integrations.storage import DuplicateDataRoomError, IntegrationsStore


def build_router(
    sync_service: DataRoomSyncService,
    *,
    store: IntegrationsStore,
) -> APIRouter:
    router = APIRouter(prefix="/settings/data-rooms", tags=["data-rooms"])

    @router.get("", response_model=DataRoomListResponse)
    async def list_connections(
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        connections = store.list_data_room_connections(organization_id=org_id)
        return {
            "connections": [
                {
                    "id": c.id,
                    "provider": c.provider,
                    "name": c.name,
                    "last_sync_at": c.last_sync_at,
                    "sync_status": c.sync_status,
                    "document_count": store.data_room_document_count(c.id),
                    "enabled": c.enabled,
                }
                for c in connections
            ]
        }

    @router.post("", response_model=CreateDataRoomResponse, status_code=201)
    async def create_connection(
        body: CreateDataRoomRequest,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.organization_id or principal.user_id
        # Validate credentials against the provider (AGENTS_18 §2.3: a create
        # with bad credentials should fail fast rather than persist a dead
        # connection). OAuth providers skip auth + return an authorization URL.
        if is_oauth_provider(body.provider):
            provider = build_provider(body.provider, body.credentials)
            authorization_url = await provider.get_authorization_url(
                body.config.get("redirect_uri", "")
            )
            try:
                connection = store.create_data_room_connection(
                    organization_id=org_id,
                    provider=body.provider,
                    name=body.name,
                    credentials_ref="",
                    config=body.config,
                )
            except DuplicateDataRoomError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return {"id": connection.id, "authorization_url": authorization_url}
        try:
            authenticated = await sync_service.authenticate_provider(
                body.provider, body.credentials
            )
        except IntegrationsError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        if not authenticated:
            raise HTTPException(401, f"provider {body.provider!r} authentication failed")
        try:
            connection = store.create_data_room_connection(
                organization_id=org_id,
                provider=body.provider,
                name=body.name,
                credentials_ref=_persist_credentials(body.credentials),
                config=body.config,
            )
        except DuplicateDataRoomError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"id": connection.id, "authorization_url": None}

    @router.get("/{connection_id}", response_model=DataRoomDetailResponse)
    async def get_connection(
        connection_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        connection = store.get_data_room_connection(connection_id)
        if connection is None:
            raise HTTPException(404, f"data room connection {connection_id!r} not found")
        if connection.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's data rooms")
        return {
            "id": connection.id,
            "provider": connection.provider,
            "name": connection.name,
            "config": connection.config,
            "last_sync_at": connection.last_sync_at,
            "sync_status": connection.sync_status,
            "document_count": store.data_room_document_count(connection.id),
        }

    @router.delete("/{connection_id}")
    async def delete_connection(
        connection_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        connection = store.get_data_room_connection(connection_id)
        if connection is None:
            raise HTTPException(404, f"data room connection {connection_id!r} not found")
        if connection.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's data rooms")
        store.delete_data_room_connection(connection_id)
        return {"success": True}

    @router.post("/{connection_id}/sync", response_model=SyncDocumentsResponse)
    async def sync_connection(
        connection_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
        folder: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        connection = store.get_data_room_connection(connection_id)
        if connection is None:
            raise HTTPException(404, f"data room connection {connection_id!r} not found")
        if connection.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's data rooms")
        try:
            count, _docs = await sync_service.sync_documents(connection_id, folder_path=folder)
        except IntegrationsError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"sync_started": True, "estimated_documents": count}

    @router.get("/{connection_id}/documents", response_model=DataRoomDocumentListResponse)
    async def list_documents(
        connection_id: str,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
        synced: Annotated[bool | None, Query()] = None,
        folder: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        connection = store.get_data_room_connection(connection_id)
        if connection is None:
            raise HTTPException(404, f"data room connection {connection_id!r} not found")
        if connection.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's data rooms")
        documents = store.list_data_room_documents(connection_id, synced=synced, folder=folder)
        return {
            "documents": [
                {
                    "id": d.id,
                    "name": d.name,
                    "path": d.path,
                    "size_bytes": d.size_bytes,
                    "last_modified_at": d.last_modified_at,
                    "synced": d.fany_document_id is not None,
                    "fany_document_id": d.fany_document_id,
                }
                for d in documents
            ],
            "total": len(documents),
        }

    @router.post(
        "/{connection_id}/documents/import",
        response_model=ImportDocumentsResponse,
    )
    async def import_documents(
        connection_id: str,
        body: ImportDocumentsRequest,
        principal: Annotated[IntegrationsPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        connection = store.get_data_room_connection(connection_id)
        if connection is None:
            raise HTTPException(404, f"data room connection {connection_id!r} not found")
        if connection.organization_id != (principal.organization_id or principal.user_id):
            raise HTTPException(403, "cannot access another organization's data rooms")
        try:
            response = await sync_service.import_documents(
                connection_id,
                document_ids=body.document_ids,
                deal_id=body.deal_id,
            )
        except IntegrationsError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return response.model_dump(mode="json")

    return router


def _persist_credentials(credentials: dict[str, Any]) -> str:
    """Persist credentials + return a stable credentials ref (AGENTS_18 §2.2).

    v1 dev: the credentials ref is an env var name. The integrations service
    stores the JSON credentials under a deterministic env var so the hermetic
    service resolves them on sync without a live secret provider. Production
    plugs in the AGENTS_00 secret provider (Vault/AWS) via the same ref.
    """
    import json
    import os
    import secrets as _secrets

    if not credentials:
        return ""
    ref = f"FANY_DATAROOM_CREDS_{_secrets.token_hex(8)}"
    os.environ[ref] = json.dumps(credentials)
    return ref


__all__ = ["build_router"]
