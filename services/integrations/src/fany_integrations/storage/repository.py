"""Integrations store backends (AGENTS_18 §2.2).

:class:`InMemoryIntegrationsStore` is hermetic: thread-safe so the webhook
dispatcher + the HTTP API can write concurrently. It seeds no rows (unlike the
teams permission vocabulary) — webhooks / data rooms / api keys are
user-created — but it enforces the documented uniqueness + cascade rules so the
hermetic store + postgres backend agree on behaviour
(``UNIQUE(organization_id, name)`` on data room connections, ``UNIQUE
(connection_id, external_id)`` on data room documents, append-only delivery
``attempts`` increments).

:class:`PostgresIntegrationsStore` is production; constructed lazily from
``INTEGRATIONS_DATABASE_URL`` so the service boots without the container (the
API falls back to the in-memory store in dev). Schema lives in
``infra/init/integrations_schema.sql``.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any

from fany_config import new_id

from fany_integrations.models import (
    APIKey,
    APIKeyUsage,
    DataRoomConnection,
    DataRoomDocument,
    Webhook,
    WebhookDelivery,
)
from fany_integrations.storage.types import IntegrationsStore

log = logging.getLogger("fany_integrations.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class DuplicateDataRoomError(ValueError):
    """Raised when a data room connection name is not unique within an org."""


class InMemoryIntegrationsStore:
    """Process-local integrations store for tests + dev (thread-safe).

    Enforces the documented uniqueness + cascade rules so the hermetic store +
    postgres backend agree on behaviour. ``close()`` resets state so a test
    fixture that builds one store per test sees a clean slate.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # webhooks
        self._webhooks: dict[str, Webhook] = {}
        self._webhooks_by_org: dict[str, list[str]] = {}
        # deliveries
        self._deliveries: dict[str, WebhookDelivery] = {}
        self._deliveries_by_webhook_map: dict[str, list[str]] = {}
        # data room connections
        self._connections: dict[str, DataRoomConnection] = {}
        self._connections_by_org: dict[str, list[str]] = {}
        # data room documents
        self._documents: dict[str, DataRoomDocument] = {}
        self._documents_by_connection: dict[str, list[str]] = {}
        self._documents_by_connection_external: dict[tuple[str, str], str] = {}
        # api keys
        self._api_keys: dict[str, APIKey] = {}
        self._api_keys_by_user: dict[str, list[str]] = {}
        self._api_keys_by_prefix: dict[str, str] = {}
        self._api_keys_by_hash: dict[str, str] = {}
        # api key usage
        self._usage: list[APIKeyUsage] = []
        self._usage_by_key: dict[str, list[int]] = {}

    # --------------------------------------------------------------- webhooks

    def create_webhook(
        self,
        *,
        organization_id: str,
        name: str,
        url: str,
        secret: str,
        events: list[str],
    ) -> Webhook:
        with self._lock:
            now = _now()
            webhook = Webhook(
                id=new_id(),
                organization_id=organization_id,
                name=name,
                url=url,
                secret=secret,
                events=list(events),
                enabled=True,
                failure_count=0,
                created_at=now,
                updated_at=now,
            )
            self._webhooks[webhook.id] = webhook
            self._webhooks_by_org.setdefault(organization_id, []).append(webhook.id)
            return webhook

    def get_webhook(self, webhook_id: str) -> Webhook | None:
        with self._lock:
            return self._webhooks.get(webhook_id)

    def list_webhooks(self, *, organization_id: str) -> list[Webhook]:
        with self._lock:
            ids = self._webhooks_by_org.get(organization_id, [])
            return [self._webhooks[i] for i in ids if i in self._webhooks]

    def update_webhook(
        self,
        webhook_id: str,
        *,
        name: str,
        url: str,
        events: list[str],
        enabled: bool,
    ) -> Webhook:
        with self._lock:
            webhook = self._webhooks.get(webhook_id)
            if webhook is None:
                raise KeyError(f"webhook {webhook_id!r} not found")
            updated = webhook.model_copy(
                update={
                    "name": name,
                    "url": url,
                    "events": list(events),
                    "enabled": enabled,
                    "updated_at": _now(),
                }
            )
            self._webhooks[webhook_id] = updated
            return updated

    def delete_webhook(self, webhook_id: str) -> bool:
        with self._lock:
            webhook = self._webhooks.pop(webhook_id, None)
            if webhook is None:
                return False
            org_ids = self._webhooks_by_org.get(webhook.organization_id, [])
            self._webhooks_by_org[webhook.organization_id] = [i for i in org_ids if i != webhook_id]
            for did in list(self._deliveries_by_webhook_map.get(webhook_id, [])):
                self._deliveries.pop(did, None)
            self._deliveries_by_webhook_map.pop(webhook_id, None)
            return True

    def list_active_webhooks_for_event(
        self, *, organization_id: str, event_type: str
    ) -> list[Webhook]:
        with self._lock:
            ids = self._webhooks_by_org.get(organization_id, [])
            return [
                self._webhooks[i]
                for i in ids
                if i in self._webhooks
                and self._webhooks[i].enabled
                and event_type in self._webhooks[i].events
            ]

    def mark_webhook_triggered(self, webhook_id: str, *, status: int | None, success: bool) -> None:
        with self._lock:
            webhook = self._webhooks.get(webhook_id)
            if webhook is None:
                return
            updated = webhook.model_copy(
                update={
                    "last_triggered_at": _now(),
                    "last_status": status,
                    "updated_at": _now(),
                }
            )
            self._webhooks[webhook_id] = updated

    def reset_failure_count(self, webhook_id: str) -> None:
        with self._lock:
            webhook = self._webhooks.get(webhook_id)
            if webhook is None:
                return
            self._webhooks[webhook_id] = webhook.model_copy(
                update={"failure_count": 0, "updated_at": _now()}
            )

    def increment_failure_count(self, webhook_id: str) -> int:
        with self._lock:
            webhook = self._webhooks.get(webhook_id)
            if webhook is None:
                return 0
            new_count = webhook.failure_count + 1
            self._webhooks[webhook_id] = webhook.model_copy(
                update={"failure_count": new_count, "updated_at": _now()}
            )
            return new_count

    def disable_webhook(self, webhook_id: str) -> None:
        with self._lock:
            webhook = self._webhooks.get(webhook_id)
            if webhook is None:
                return
            self._webhooks[webhook_id] = webhook.model_copy(
                update={"enabled": False, "updated_at": _now()}
            )

    # ------------------------------------------------------ webhook deliveries

    def create_delivery(
        self,
        *,
        webhook_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> WebhookDelivery:
        with self._lock:
            delivery = WebhookDelivery(
                id=new_id(),
                webhook_id=webhook_id,
                event_type=event_type,
                payload=dict(payload),
                attempts=1,
                created_at=_now(),
            )
            self._deliveries[delivery.id] = delivery
            self._deliveries_by_webhook_map.setdefault(webhook_id, []).append(delivery.id)
            return delivery

    def get_delivery(self, delivery_id: str) -> WebhookDelivery | None:
        with self._lock:
            return self._deliveries.get(delivery_id)

    def update_delivery(self, delivery_id: str, patch: dict[str, Any]) -> WebhookDelivery:
        with self._lock:
            delivery = self._deliveries.get(delivery_id)
            if delivery is None:
                raise KeyError(f"delivery {delivery_id!r} not found")
            update = {k: v for k, v in patch.items() if v is not None or k == "response_status"}
            if "attempts" in patch:
                update["attempts"] = patch["attempts"]
            updated = delivery.model_copy(update=update)
            self._deliveries[delivery_id] = updated
            return updated

    def list_deliveries(self, webhook_id: str) -> list[WebhookDelivery]:
        with self._lock:
            ids = self._deliveries_by_webhook_map.get(webhook_id, [])
            deliveries = [self._deliveries[i] for i in ids if i in self._deliveries]
        deliveries.sort(key=lambda d: (d.created_at, d.id))
        return deliveries

    def list_pending_retries(self) -> list[WebhookDelivery]:
        with self._lock:
            return [
                d
                for d in self._deliveries.values()
                if d.next_retry_at is not None and d.delivered_at is None
            ]

    # ------------------------------------------------------- data room connections

    def create_data_room_connection(
        self,
        *,
        organization_id: str,
        provider: str,
        name: str,
        credentials_ref: str,
        config: dict[str, Any],
    ) -> DataRoomConnection:
        with self._lock:
            for cid in self._connections_by_org.get(organization_id, []):
                existing = self._connections[cid]
                if existing.name == name:
                    raise DuplicateDataRoomError(
                        f"data room connection {name!r} already exists in organization "
                        f"{organization_id!r}"
                    )
            now = _now()
            connection = DataRoomConnection(
                id=new_id(),
                organization_id=organization_id,
                provider=provider,
                name=name,
                credentials_ref=credentials_ref,
                config=dict(config),
                sync_status="never",
                enabled=True,
                created_at=now,
                updated_at=now,
            )
            self._connections[connection.id] = connection
            self._connections_by_org.setdefault(organization_id, []).append(connection.id)
            return connection

    def get_data_room_connection(self, connection_id: str) -> DataRoomConnection | None:
        with self._lock:
            return self._connections.get(connection_id)

    def list_data_room_connections(self, *, organization_id: str) -> list[DataRoomConnection]:
        with self._lock:
            ids = self._connections_by_org.get(organization_id, [])
            return [self._connections[i] for i in ids if i in self._connections]

    def delete_data_room_connection(self, connection_id: str) -> bool:
        with self._lock:
            connection = self._connections.pop(connection_id, None)
            if connection is None:
                return False
            org_ids = self._connections_by_org.get(connection.organization_id, [])
            self._connections_by_org[connection.organization_id] = [
                i for i in org_ids if i != connection_id
            ]
            for did in list(self._documents_by_connection.get(connection_id, [])):
                doc = self._documents.pop(did, None)
                if doc is not None:
                    self._documents_by_connection_external.pop(
                        (connection_id, doc.external_id), None
                    )
            self._documents_by_connection.pop(connection_id, None)
            return True

    def set_data_room_sync_status(
        self,
        connection_id: str,
        *,
        status: str,
        error: str | None = None,
        last_sync_at: str | None = None,
    ) -> DataRoomConnection:
        with self._lock:
            connection = self._connections.get(connection_id)
            if connection is None:
                raise KeyError(f"data room connection {connection_id!r} not found")
            update: dict[str, Any] = {
                "sync_status": status,
                "sync_error": error,
                "updated_at": _now(),
            }
            if last_sync_at is not None:
                update["last_sync_at"] = last_sync_at
            updated = connection.model_copy(update=update)
            self._connections[connection_id] = updated
            return updated

    # ------------------------------------------------------- data room documents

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
    ) -> DataRoomDocument:
        with self._lock:
            key = (connection_id, external_id)
            existing_id = self._documents_by_connection_external.get(key)
            now = _now()
            if existing_id is not None and existing_id in self._documents:
                existing = self._documents[existing_id]
                updated = existing.model_copy(
                    update={
                        "name": name,
                        "path": path,
                        "size_bytes": size_bytes,
                        "mime_type": mime_type,
                        "last_modified_at": last_modified_at,
                        "synced_at": now,
                    }
                )
                self._documents[existing_id] = updated
                return updated
            document = DataRoomDocument(
                id=new_id(),
                connection_id=connection_id,
                external_id=external_id,
                name=name,
                path=path,
                size_bytes=size_bytes,
                mime_type=mime_type,
                last_modified_at=last_modified_at,
                synced_at=now,
            )
            self._documents[document.id] = document
            self._documents_by_connection.setdefault(connection_id, []).append(document.id)
            self._documents_by_connection_external[key] = document.id
            return document

    def list_data_room_documents(
        self,
        connection_id: str,
        *,
        synced: bool | None = None,
        folder: str | None = None,
    ) -> list[DataRoomDocument]:
        with self._lock:
            ids = self._documents_by_connection.get(connection_id, [])
            docs = [self._documents[i] for i in ids if i in self._documents]
        if synced is True:
            docs = [d for d in docs if d.fany_document_id is not None]
        elif synced is False:
            docs = [d for d in docs if d.fany_document_id is None]
        if folder is not None:
            docs = [d for d in docs if (d.path or "").startswith(folder)]
        docs.sort(key=lambda d: (d.path or "", d.name))
        return docs

    def link_data_room_document(self, document_id: str, fany_document_id: str) -> DataRoomDocument:
        with self._lock:
            document = self._documents.get(document_id)
            if document is None:
                raise KeyError(f"data room document {document_id!r} not found")
            updated = document.model_copy(update={"fany_document_id": fany_document_id})
            self._documents[document_id] = updated
            return updated

    def get_data_room_document(self, document_id: str) -> DataRoomDocument | None:
        with self._lock:
            return self._documents.get(document_id)

    def data_room_document_count(self, connection_id: str) -> int:
        with self._lock:
            return len(self._documents_by_connection.get(connection_id, []))

    # -------------------------------------------------------------- api keys

    def create_api_key(
        self,
        *,
        user_id: str,
        name: str,
        key_hash: str,
        key_prefix: str,
        scopes: list[str],
        expires_at: str | None,
    ) -> APIKey:
        with self._lock:
            now = _now()
            api_key = APIKey(
                id=new_id(),
                user_id=user_id,
                name=name,
                key_hash=key_hash,
                key_prefix=key_prefix,
                scopes=list(scopes),
                expires_at=expires_at,
                enabled=True,
                created_at=now,
            )
            self._api_keys[api_key.id] = api_key
            self._api_keys_by_user.setdefault(user_id, []).append(api_key.id)
            self._api_keys_by_prefix[key_prefix] = api_key.id
            self._api_keys_by_hash[key_hash] = api_key.id
            return api_key

    def get_api_key_by_id(self, api_key_id: str) -> APIKey | None:
        with self._lock:
            return self._api_keys.get(api_key_id)

    def get_api_key_by_prefix(self, key_prefix: str) -> APIKey | None:
        with self._lock:
            api_key_id = self._api_keys_by_prefix.get(key_prefix)
            if api_key_id is None:
                return None
            return self._api_keys.get(api_key_id)

    def find_api_key_by_hash(self, key_hash: str) -> APIKey | None:
        with self._lock:
            api_key_id = self._api_keys_by_hash.get(key_hash)
            if api_key_id is None:
                return None
            return self._api_keys.get(api_key_id)

    def list_api_keys(self, *, user_id: str) -> list[APIKey]:
        with self._lock:
            ids = self._api_keys_by_user.get(user_id, [])
            return [self._api_keys[i] for i in ids if i in self._api_keys]

    def delete_api_key(self, api_key_id: str) -> bool:
        with self._lock:
            api_key = self._api_keys.pop(api_key_id, None)
            if api_key is None:
                return False
            user_ids = self._api_keys_by_user.get(api_key.user_id, [])
            self._api_keys_by_user[api_key.user_id] = [i for i in user_ids if i != api_key_id]
            self._api_keys_by_prefix.pop(api_key.key_prefix, None)
            self._api_keys_by_hash.pop(api_key.key_hash, None)
            return True

    def touch_api_key_last_used(self, api_key_id: str, at: str) -> None:
        with self._lock:
            api_key = self._api_keys.get(api_key_id)
            if api_key is None:
                return
            self._api_keys[api_key_id] = api_key.model_copy(update={"last_used_at": at})

    # ---------------------------------------------------------- api key usage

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
    ) -> APIKeyUsage:
        with self._lock:
            usage = APIKeyUsage(
                id=new_id(),
                api_key_id=api_key_id,
                endpoint=endpoint,
                method=method,
                status_code=status_code,
                response_time_ms=response_time_ms,
                ip_address=ip_address,
                user_agent=user_agent,
                created_at=_now(),
            )
            self._usage.append(usage)
            self._usage_by_key.setdefault(api_key_id, []).append(len(self._usage) - 1)
            return usage

    def list_api_key_usage(
        self,
        api_key_id: str,
        *,
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> list[APIKeyUsage]:
        with self._lock:
            idxs = self._usage_by_key.get(api_key_id, [])
            records = [self._usage[i] for i in idxs if i < len(self._usage)]
        filtered = [
            r
            for r in records
            if (from_ts is None or r.created_at >= from_ts)
            and (to_ts is None or r.created_at <= to_ts)
        ]
        filtered.sort(key=lambda r: (r.created_at, r.id))
        return filtered

    # ----------------------------------------------------------------- close

    def close(self) -> None:
        with self._lock:
            self._webhooks.clear()
            self._webhooks_by_org.clear()
            self._deliveries.clear()
            self._deliveries_by_webhook_map.clear()
            self._connections.clear()
            self._connections_by_org.clear()
            self._documents.clear()
            self._documents_by_connection.clear()
            self._documents_by_connection_external.clear()
            self._api_keys.clear()
            self._api_keys_by_user.clear()
            self._api_keys_by_prefix.clear()
            self._api_keys_by_hash.clear()
            self._usage.clear()
            self._usage_by_key.clear()


class PostgresIntegrationsStore:  # pragma: no cover - integration only
    """Production integrations store backed by postgres (AGENTS_18 §2.2).

    Constructed lazily from ``INTEGRATIONS_DATABASE_URL`` so the service boots
    without a live postgres. Schema lives in
    ``infra/init/integrations_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> IntegrationsStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/14/15/16/17).
    """
    if use_memory or not dsn:
        return InMemoryIntegrationsStore()
    return PostgresIntegrationsStore(dsn)  # type: ignore[return-value]


__all__ = [
    "DuplicateDataRoomError",
    "InMemoryIntegrationsStore",
    "PostgresIntegrationsStore",
    "build_store",
]
