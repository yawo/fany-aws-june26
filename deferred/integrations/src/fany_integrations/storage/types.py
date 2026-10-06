"""Integrations store protocol (AGENTS_18 §2.2).

The store owns the ``webhooks``, ``webhook_deliveries``,
``data_room_connections``, ``data_room_documents``, ``api_keys``, and
``api_key_usage`` tables. The ``organizations`` table is owned by the admin
service (AGENTS_14); the ``users`` table is owned by the auth service
(AGENTS_15); the ``documents`` table is owned by the ingestion service
(AGENTS_01). The integrations store reads user + org + document ids through
the webhook / api key / dataroom rows it owns (mirrors the AGENTS_16/17 billing
+ teams store posture: hermetic in-memory seeds so the service is usable
without a live auth/admin/ingestion service).

Hermetic by default: in-memory store when no live postgres is configured
(mirrors AGENTS_08/13/14/15/16/17). The postgres backend is constructed lazily
so the service boots without the container; schema lives in
``infra/init/integrations_schema.sql``.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fany_integrations.models import (
    APIKey,
    APIKeyUsage,
    DataRoomConnection,
    DataRoomDocument,
    Webhook,
    WebhookDelivery,
)


@runtime_checkable
class IntegrationsStore(Protocol):
    """Persistence for webhooks, deliveries, data rooms, and API keys."""

    # --- webhooks --------------------------------------------------------
    def create_webhook(
        self,
        *,
        organization_id: str,
        name: str,
        url: str,
        secret: str,
        events: list[str],
    ) -> Webhook: ...

    def get_webhook(self, webhook_id: str) -> Webhook | None: ...

    def list_webhooks(self, *, organization_id: str) -> list[Webhook]: ...

    def update_webhook(
        self,
        webhook_id: str,
        *,
        name: str,
        url: str,
        events: list[str],
        enabled: bool,
    ) -> Webhook: ...

    def delete_webhook(self, webhook_id: str) -> bool: ...

    def list_active_webhooks_for_event(
        self, *, organization_id: str, event_type: str
    ) -> list[Webhook]: ...

    def mark_webhook_triggered(
        self, webhook_id: str, *, status: int | None, success: bool
    ) -> None: ...

    def reset_failure_count(self, webhook_id: str) -> None: ...

    def increment_failure_count(self, webhook_id: str) -> int: ...

    def disable_webhook(self, webhook_id: str) -> None: ...

    # --- webhook deliveries ---------------------------------------------
    def create_delivery(
        self,
        *,
        webhook_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> WebhookDelivery: ...

    def get_delivery(self, delivery_id: str) -> WebhookDelivery | None: ...

    def update_delivery(self, delivery_id: str, patch: dict[str, Any]) -> WebhookDelivery: ...

    def list_deliveries(self, webhook_id: str) -> list[WebhookDelivery]: ...

    def list_pending_retries(self) -> list[WebhookDelivery]: ...

    # --- data rooms -----------------------------------------------------
    def create_data_room_connection(
        self,
        *,
        organization_id: str,
        provider: str,
        name: str,
        credentials_ref: str,
        config: dict[str, Any],
    ) -> DataRoomConnection: ...

    def get_data_room_connection(self, connection_id: str) -> DataRoomConnection | None: ...

    def list_data_room_connections(self, *, organization_id: str) -> list[DataRoomConnection]: ...

    def delete_data_room_connection(self, connection_id: str) -> bool: ...

    def set_data_room_sync_status(
        self,
        connection_id: str,
        *,
        status: str,
        error: str | None = None,
        last_sync_at: str | None = None,
    ) -> DataRoomConnection: ...

    # --- data room documents --------------------------------------------
    def upsert_data_room_document(
        self,
        *,
        connection_id: str,
        external_id: str,
        name: str,
        path: str | None,
        size_bytes: int | None,
        mime_type: str | None,
        last_modified_at: str | None,
    ) -> DataRoomDocument: ...

    def list_data_room_documents(
        self,
        connection_id: str,
        *,
        synced: bool | None = None,
        folder: str | None = None,
    ) -> list[DataRoomDocument]: ...

    def link_data_room_document(
        self, document_id: str, fany_document_id: str
    ) -> DataRoomDocument: ...

    def get_data_room_document(self, document_id: str) -> DataRoomDocument | None: ...

    def data_room_document_count(self, connection_id: str) -> int: ...

    # --- api keys -------------------------------------------------------
    def create_api_key(
        self,
        *,
        user_id: str,
        name: str,
        key_hash: str,
        key_prefix: str,
        scopes: list[str],
        expires_at: str | None,
    ) -> APIKey: ...

    def get_api_key_by_id(self, api_key_id: str) -> APIKey | None: ...

    def get_api_key_by_prefix(self, key_prefix: str) -> APIKey | None: ...

    def find_api_key_by_hash(self, key_hash: str) -> APIKey | None: ...

    def list_api_keys(self, *, user_id: str) -> list[APIKey]: ...

    def delete_api_key(self, api_key_id: str) -> bool: ...

    def touch_api_key_last_used(self, api_key_id: str, at: str) -> None: ...

    # --- api key usage --------------------------------------------------
    def log_api_key_usage(
        self,
        *,
        api_key_id: str,
        endpoint: str,
        method: str,
        status_code: int,
        response_time_ms: int | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> APIKeyUsage: ...

    def list_api_key_usage(
        self,
        api_key_id: str,
        *,
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> list[APIKeyUsage]: ...

    def close(self) -> None: ...


__all__ = ["IntegrationsStore"]
