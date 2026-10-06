"""fany-integrations: integrations service (AGENTS_18).

Webhook notifications, data room connectors, and API key management for
external integrations. Hermetic by default: in-memory integrations store +
mock data room providers when no live postgres / provider tokens are
configured (mirrors AGENTS_08/13/14/15/16/17).

Public surface:
    create_app                — FastAPI app (``/settings/*`` + ``/api/v1/*``).
    IntegrationsSettings      — env-driven integrations service settings.
    IntegrationsStore         — integrations persistence protocol.
    InMemoryIntegrationsStore — hermetic tests + dev backend.
    PostgresIntegrationsStore — production backend (lazy; schema in
                                  ``infra/init/integrations_schema.sql``).
    WebhookDispatcher         — async webhook delivery with HMAC + retry.
    DataRoomSyncService       — sync documents from data room providers.
    APIKeyService             — API key generation + validation + usage.
    IntegrationsPrincipal     — principal resolved from BFF-stamped headers.
    emit_event                — webhook event emission seam (AGENTS_18 §3).
    build_provider            — data room provider factory (AGENTS_18 §2.5).
"""

from __future__ import annotations

from fany_integrations.api import create_app
from fany_integrations.auth import (
    IntegrationsPrincipal,
    require_admin,
    require_principal,
)
from fany_integrations.errors import IntegrationsError
from fany_integrations.events import emit_event, validate_event
from fany_integrations.middleware.api_key_auth import (
    authenticate_api_key,
    build_api_key_middleware,
    require_scope,
)
from fany_integrations.models import (
    API_KEY_SCOPES,
    DATAROOM_PROVIDERS,
    WEBHOOK_EVENTS,
    APIKey,
    APIKeyListItem,
    APIKeyListResponse,
    APIKeyUsage,
    APIKeyUsageListItem,
    APIKeyUsageResponse,
    CreateAPIKeyRequest,
    CreateAPIKeyResponse,
    CreateDataRoomRequest,
    CreateDataRoomResponse,
    CreateWebhookRequest,
    CreateWebhookResponse,
    DataRoomConnection,
    DataRoomDetailResponse,
    DataRoomDocument,
    DataRoomDocumentListItem,
    DataRoomDocumentListResponse,
    DataRoomListItem,
    DataRoomListResponse,
    DeliveryStatus,
    ImportDocumentsRequest,
    ImportDocumentsResponse,
    SyncDocumentsResponse,
    UpdateWebhookRequest,
    Webhook,
    WebhookDelivery,
    WebhookDeliveryListItem,
    WebhookDeliveryListResponse,
    WebhookListItem,
    WebhookListResponse,
    WebhookTestResponse,
)
from fany_integrations.providers import (
    OAUTH_PROVIDERS,
    AnsaradaProvider,
    DataRoomProvider,
    DatasiteProvider,
    GoogleDriveProvider,
    IntralinksProvider,
    SharePointProvider,
    build_provider,
    is_oauth_provider,
)
from fany_integrations.providers import (
    DataRoomDocument as ProviderDataRoomDocument,
)
from fany_integrations.services import (
    APIKeyService,
    DataRoomSyncService,
    WebhookDispatcher,
)
from fany_integrations.settings import IntegrationsSettings
from fany_integrations.storage import (
    DuplicateDataRoomError,
    InMemoryIntegrationsStore,
    IntegrationsStore,
    PostgresIntegrationsStore,
    build_store,
)

__all__ = [
    "API_KEY_SCOPES",
    "APIKey",
    "APIKeyListItem",
    "APIKeyListResponse",
    "APIKeyService",
    "APIKeyUsage",
    "APIKeyUsageListItem",
    "APIKeyUsageResponse",
    "AnsaradaProvider",
    "CreateAPIKeyRequest",
    "CreateAPIKeyResponse",
    "CreateDataRoomRequest",
    "CreateDataRoomResponse",
    "CreateWebhookRequest",
    "CreateWebhookResponse",
    "DATAROOM_PROVIDERS",
    "DataRoomConnection",
    "DataRoomDetailResponse",
    "DataRoomDocument",
    "DataRoomListItem",
    "DataRoomListResponse",
    "DataRoomSyncService",
    "DatasiteProvider",
    "DeliveryStatus",
    "DuplicateDataRoomError",
    "GoogleDriveProvider",
    "InMemoryIntegrationsStore",
    "IntegrationsError",
    "IntegrationsPrincipal",
    "IntegrationsSettings",
    "IntegrationsStore",
    "IntralinksProvider",
    "OAUTH_PROVIDERS",
    "PostgresIntegrationsStore",
    "ProviderDataRoomDocument",
    "SharePointProvider",
    "DataRoomProvider",
    "DataRoomDocumentListItem",
    "DataRoomDocumentListResponse",
    "ImportDocumentsRequest",
    "ImportDocumentsResponse",
    "SyncDocumentsResponse",
    "UpdateWebhookRequest",
    "WEBHOOK_EVENTS",
    "Webhook",
    "WebhookDelivery",
    "WebhookDeliveryListItem",
    "WebhookDeliveryListResponse",
    "WebhookDispatcher",
    "WebhookListItem",
    "WebhookListResponse",
    "WebhookTestResponse",
    "authenticate_api_key",
    "build_api_key_middleware",
    "build_provider",
    "build_store",
    "create_app",
    "emit_event",
    "is_oauth_provider",
    "require_admin",
    "require_principal",
    "require_scope",
    "validate_event",
]
