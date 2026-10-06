# AGENTS_18 — Integrations

> **Milestone**: M11
> **Depends on**: AGENTS_17 (Teams)
> **Layer**: L1
> **Owner**: Integrations Team

## 1. Scope

Build webhook notifications, data room connectors, and API key management for external integrations.

## 2. Deliverables

### 2.1 Integrations Service (Python)

Location: `services/integrations/`

```
services/integrations/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    webhooks.py           # webhook CRUD
    webhook_deliveries.py # delivery history
    datarooms.py          # data room connections
    api_keys.py           # API key management
  models/
    __init__.py
    webhook.py
    dataroom.py
    api_key.py
  services/
    __init__.py
    webhook_dispatcher.py # async webhook delivery
    dataroom_sync.py      # sync documents from providers
    api_key_service.py    # key generation and validation
  providers/
    __init__.py
    base.py               # provider interface
    datasite.py           # Datasite connector
    intralinks.py         # Intralinks connector
    ansarada.py           # Ansarada connector
    google_drive.py       # Google Drive connector
    sharepoint.py         # SharePoint connector
  tests/
    test_webhooks.py
    test_datarooms.py
    test_api_keys.py
```

### 2.2 Database Schema

```sql
-- Webhooks
CREATE TABLE webhooks (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name VARCHAR(255) NOT NULL,
  url VARCHAR(500) NOT NULL,
  secret VARCHAR(255) NOT NULL,
  events JSONB NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT true,
  last_triggered_at TIMESTAMPTZ,
  last_status INTEGER,
  failure_count INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE webhook_deliveries (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  webhook_id ULID NOT NULL REFERENCES webhooks(id) ON DELETE CASCADE,
  event_type VARCHAR(100) NOT NULL,
  payload JSONB NOT NULL,
  response_status INTEGER,
  response_body TEXT,
  delivered_at TIMESTAMPTZ,
  attempts INTEGER NOT NULL DEFAULT 1,
  next_retry_at TIMESTAMPTZ,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_webhook_deliveries_webhook ON webhook_deliveries(webhook_id);
CREATE INDEX idx_webhook_deliveries_retry ON webhook_deliveries(next_retry_at) 
  WHERE next_retry_at IS NOT NULL;

-- Data room connections
CREATE TABLE data_room_connections (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  organization_id ULID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  provider VARCHAR(50) NOT NULL,
  name VARCHAR(255) NOT NULL,
  credentials_ref VARCHAR(255) NOT NULL,
  config JSONB NOT NULL DEFAULT '{}',
  last_sync_at TIMESTAMPTZ,
  sync_status VARCHAR(50) NOT NULL DEFAULT 'never',
  sync_error TEXT,
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(organization_id, name)
);

CREATE TABLE data_room_documents (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  connection_id ULID NOT NULL REFERENCES data_room_connections(id) ON DELETE CASCADE,
  external_id VARCHAR(255) NOT NULL,
  name VARCHAR(500) NOT NULL,
  path VARCHAR(1000),
  size_bytes BIGINT,
  mime_type VARCHAR(100),
  last_modified_at TIMESTAMPTZ,
  synced_at TIMESTAMPTZ NOT NULL,
  fany_document_id ULID REFERENCES documents(id),
  UNIQUE (connection_id, external_id)
);

CREATE INDEX idx_dataroom_docs_connection ON data_room_documents(connection_id);
CREATE INDEX idx_dataroom_docs_unsynced ON data_room_documents(connection_id) 
  WHERE fany_document_id IS NULL;

-- API keys
CREATE TABLE api_keys (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  user_id ULID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name VARCHAR(255) NOT NULL,
  key_hash VARCHAR(255) NOT NULL,
  key_prefix VARCHAR(8) NOT NULL,
  scopes JSONB NOT NULL DEFAULT '[]',
  expires_at TIMESTAMPTZ,
  last_used_at TIMESTAMPTZ,
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_api_keys_prefix ON api_keys(key_prefix);

CREATE TABLE api_key_usage (
  id ULID PRIMARY KEY DEFAULT gen_ulid(),
  api_key_id ULID NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
  endpoint VARCHAR(255) NOT NULL,
  method VARCHAR(10) NOT NULL,
  status_code INTEGER NOT NULL,
  response_time_ms INTEGER,
  ip_address INET,
  user_agent TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_api_key_usage_key ON api_key_usage(api_key_id);
CREATE INDEX idx_api_key_usage_created ON api_key_usage(created_at);
```

### 2.3 API Endpoints

#### Webhooks

```
GET  /settings/webhooks
  Response: {
    webhooks: [
      {
        id: ulid,
        name: str,
        url: str,
        events: [str],
        enabled: bool,
        last_triggered_at: datetime | null,
        last_status: int | null,
        failure_count: int
      }
    ]
  }

POST /settings/webhooks
  Body: {
    name: str,
    url: str,
    events: ["analysis.completed", "flag.detected", "deal.created"],
    secret: str | null
  }
  Response: {
    id: ulid,
    name: str,
    secret: str    -- returned once on creation
  }

PUT /settings/webhooks/{id}
  Body: {
    name: str,
    url: str,
    events: [str],
    enabled: bool
  }
  Response: { success: true }

DELETE /settings/webhooks/{id}
  Response: { success: true }

GET  /settings/webhooks/{id}/deliveries
  Response: {
    deliveries: [
      {
        id: ulid,
        event_type: str,
        status: "success" | "failed" | "pending",
        response_status: int | null,
        delivered_at: datetime | null,
        attempts: int
      }
    ],
    total: int
  }

POST /settings/webhooks/{id}/test
  Response: {
    success: bool,
    response_status: int | null,
    error: str | null
  }
```

#### Data Room Connectors

```
GET  /settings/data-rooms
  Response: {
    connections: [
      {
        id: ulid,
        provider: str,
        name: str,
        last_sync_at: datetime | null,
        sync_status: str,
        document_count: int,
        enabled: bool
      }
    ]
  }

POST /settings/data-rooms
  Body: {
    provider: "datasite" | "intralinks" | "ansarada" | "google_drive" | "sharepoint",
    name: str,
    credentials: {...},
    config: {...}
  }
  Response: {
    id: ulid,
    authorization_url: str | null   -- for OAuth providers
  }

GET  /settings/data-rooms/{id}
  Response: {
    id: ulid,
    provider: str,
    name: str,
    config: {...},
    last_sync_at: datetime | null,
    sync_status: str,
    document_count: int
  }

DELETE /settings/data-rooms/{id}
  Response: { success: true }

POST /settings/data-rooms/{id}/sync
  Response: {
    sync_started: bool,
    estimated_documents: int
  }

GET  /settings/data-rooms/{id}/documents
  Query: ?synced=true&folder=...
  Response: {
    documents: [
      {
        id: ulid,
        name: str,
        path: str,
        size_bytes: int,
        last_modified_at: datetime,
        synced: bool,
        fany_document_id: ulid | null
      }
    ],
    total: int
  }

POST /settings/data-rooms/{id}/documents/import
  Body: {
    document_ids: [ulid],
    deal_id: ulid
  }
  Response: {
    imported_count: int,
    deals: [...]
  }
```

#### API Keys

```
GET  /settings/api-keys
  Response: {
    api_keys: [
      {
        id: ulid,
        name: str,
        key_prefix: str,
        scopes: [str],
        expires_at: datetime | null,
        last_used_at: datetime | null,
        created_at: datetime
      }
    ]
  }

POST /settings/api-keys
  Body: {
    name: str,
    scopes: ["read:deals", "write:deals", "read:analyses", "write:analyses"],
    expires_at: datetime | null
  }
  Response: {
    id: ulid,
    name: str,
    key: str,         -- full key, shown once
    key_prefix: str
  }

DELETE /settings/api-keys/{id}
  Response: { success: true }

GET  /settings/api-keys/{id}/usage
  Query: ?from=ISO8601&to=ISO8601
  Response: {
    usage: [
      {
        endpoint: str,
        method: str,
        status_code: int,
        response_time_ms: int,
        created_at: datetime
      }
    ],
    summary: {
      total_requests: int,
      by_endpoint: { [endpoint]: int }
    }
  }
```

### 2.4 Webhook Events

**Event Types**:

| Event | Trigger | Payload |
| :-- | :-- | :-- |
| `analysis.completed` | Analysis finishes | `{ analysis_id, deal_id, company_name, signal, completed_at }` |
| `analysis.failed` | Analysis errors | `{ analysis_id, deal_id, error_message }` |
| `flag.detected` | High-confidence flag | `{ flag_id, deal_id, category, description, confidence, financial_impact }` |
| `deal.created` | New deal created | `{ deal_id, company_name, created_by }` |
| `deal.status_changed` | Deal status update | `{ deal_id, old_status, new_status, changed_by }` |
| `document.uploaded` | Document uploaded | `{ document_id, deal_id, filename, size_bytes }` |
| `credit.low` | Credits < 20% | `{ organization_id, credits_remaining, included_deals }` |

**Webhook Dispatcher**:

```python
# services/integrations/services/webhook_dispatcher.py
import httpx
import hmac
import hashlib
import json
from datetime import datetime

class WebhookDispatcher:
    def __init__(self, db, redis):
        self.db = db
        self.redis = redis
        self.client = httpx.AsyncClient(timeout=30.0)
    
    async def dispatch(self, event_type: str, payload: dict):
        webhooks = await self.get_active_webhooks(event_type)
        
        for webhook in webhooks:
            await self._deliver(webhook, event_type, payload)
    
    async def _deliver(self, webhook: Webhook, event_type: str, payload: dict):
        delivery = await self.create_delivery(webhook.id, event_type, payload)
        
        try:
            body = json.dumps({
                "event": event_type,
                "timestamp": datetime.utcnow().isoformat(),
                "data": payload
            })
            
            signature = self._compute_signature(webhook.secret, body)
            
            response = await self.client.post(
                webhook.url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Fany-Signature": signature,
                    "X-Fany-Event": event_type
                }
            )
            
            await self.update_delivery(delivery.id, {
                "response_status": response.status_code,
                "response_body": response.text[:1000],
                "delivered_at": datetime.utcnow()
            })
            
            if response.status_code >= 200 and response.status_code < 300:
                await self.reset_failure_count(webhook.id)
            else:
                await self.increment_failure_count(webhook.id)
                await self.schedule_retry(delivery)
                
        except Exception as e:
            await self.update_delivery(delivery.id, {
                "error_message": str(e),
                "delivered_at": datetime.utcnow()
            })
            await self.increment_failure_count(webhook.id)
            await self.schedule_retry(delivery)
    
    def _compute_signature(self, secret: str, body: str) -> str:
        return hmac.new(
            secret.encode(),
            body.encode(),
            hashlib.sha256
        ).hexdigest()
```

**Retry Strategy**:
- Exponential backoff: 1m, 5m, 15m, 1h, 6h
- Max attempts: 5
- Disable webhook after 10 consecutive failures

### 2.5 Data Room Provider Interface

```python
# services/integrations/providers/base.py
from abc import ABC, abstractmethod
from typing import List, Optional
from dataclasses import dataclass

@dataclass
class DataRoomDocument:
    external_id: str
    name: str
    path: str
    size_bytes: int
    mime_type: str
    last_modified_at: datetime
    download_url: str

class DataRoomProvider(ABC):
    @abstractmethod
    async def authenticate(self, credentials: dict) -> bool:
        """Validate credentials and return success."""
        pass
    
    @abstractmethod
    async def list_documents(
        self, 
        folder_path: Optional[str] = None,
        recursive: bool = True
    ) -> List[DataRoomDocument]:
        """List documents in the data room."""
        pass
    
    @abstractmethod
    async def download_document(self, external_id: str) -> bytes:
        """Download document content."""
        pass
    
    @abstractmethod
    async def get_authorization_url(self, redirect_uri: str) -> str:
        """Return OAuth authorization URL (if applicable)."""
        pass
    
    @abstractmethod
    async def exchange_code(self, code: str, redirect_uri: str) -> dict:
        """Exchange OAuth code for credentials."""
        pass
```

**Datasite Provider Example**:

```python
# services/integrations/providers/datasite.py
from .base import DataRoomProvider, DataRoomDocument
import httpx

class DatasiteProvider(DataRoomProvider):
    BASE_URL = "https://api.datasite.com/v1"
    
    def __init__(self, credentials: dict):
        self.access_token = credentials.get("access_token")
        self.client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={"Authorization": f"Bearer {self.access_token}"}
        )
    
    async def list_documents(self, folder_path: str = None, recursive: bool = True) -> list:
        params = {"recursive": recursive}
        if folder_path:
            params["path"] = folder_path
        
        response = await self.client.get("/documents", params=params)
        response.raise_for_status()
        
        return [
            DataRoomDocument(
                external_id=doc["id"],
                name=doc["name"],
                path=doc["path"],
                size_bytes=doc["size"],
                mime_type=doc["mimeType"],
                last_modified_at=doc["modifiedAt"],
                download_url=doc["downloadUrl"]
            )
            for doc in response.json()["documents"]
        ]
    
    async def download_document(self, external_id: str) -> bytes:
        response = await self.client.get(f"/documents/{external_id}/content")
        response.raise_for_status()
        return response.content
```

### 2.6 API Key Authentication

```python
# services/integrations/middleware/api_key_auth.py
from fastapi import Request, HTTPException, Depends
from services.integrations.services.api_key_service import APIKeyService

async def authenticate_api_key(request: Request) -> dict:
    auth_header = request.headers.get("Authorization", "")
    
    if not auth_header.startswith("Bearer "):
        raise HTTPException(401, "Missing or invalid Authorization header")
    
    key = auth_header[7:]  # Remove "Bearer "
    
    key_service = APIKeyService(request.app.state.db)
    api_key = await key_service.validate(key)
    
    if not api_key:
        raise HTTPException(401, "Invalid API key")
    
    # Check scope requirements
    required_scope = getattr(request.scope["endpoint"], "required_scope", None)
    if required_scope and required_scope not in api_key["scopes"]:
        raise HTTPException(403, f"Missing required scope: {required_scope}")
    
    # Log usage
    await key_service.log_usage(
        api_key_id=api_key["id"],
        endpoint=request.url.path,
        method=request.method,
        ip_address=request.client.host,
        user_agent=request.headers.get("user-agent")
    )
    
    return api_key
```

**Usage in Routes**:

```python
from .middleware.api_key_auth import authenticate_api_key

@router.get("/api/v1/deals")
@require_scope("read:deals")
async def list_deals(api_key = Depends(authenticate_api_key)):
    # api_key contains: { user_id, organization_id, scopes }
    ...
```

### 2.7 Portal UI Components

```
portal/src/routes/settings/
  webhooks/
    +page.svelte
    components/
      WebhookList.svelte
      WebhookForm.svelte
      DeliveryHistory.svelte
  
  data-rooms/
    +page.svelte
    components/
      ConnectionList.svelte
      ProviderSelect.svelte
      DocumentBrowser.svelte
      SyncStatus.svelte
  
  api-keys/
    +page.svelte
    components/
      APIKeyList.svelte
      CreateKeyModal.svelte
      KeyRevealModal.svelte      # shows key once
      UsageChart.svelte
```

## 3. Event Integration

Emit webhook events from other services:

```python
# services/agents/routes/analyze.py
from services.integrations.events import emit_event

@router.post("/deals/{deal_id}/analyze")
async def run_analysis(deal_id: str):
    result = await run_analysis(deal_id)
    
    # Emit webhook event
    await emit_event("analysis.completed", {
        "analysis_id": result.id,
        "deal_id": deal_id,
        "company_name": result.company_name,
        "signal": result.signal,
        "completed_at": datetime.utcnow().isoformat()
    })
    
    return result
```

## 4. Environment Variables

```
# Webhooks
WEBHOOK_MAX_RETRIES=5
WEBHOOK_RETRY_DELAYS=60,300,900,3600,21600
WEBHOOK_FAILURE_THRESHOLD=10

# Data rooms
DATAROOM_SYNC_CONCURRENCY=5
DATAROOM_DOWNLOAD_CHUNK_SIZE=10485760

# API keys
API_KEY_SALT=random-salt-for-hashing
```

## 5. Tests

```python
# tests/test_webhooks.py
def test_create_webhook(client, org):
    resp = client.post("/settings/webhooks", json={
        "name": "Slack notification",
        "url": "https://hooks.slack.com/services/...",
        "events": ["analysis.completed"]
    })
    assert resp.status_code == 200
    assert "secret" in resp.json()

def test_webhook_delivery(mock_http, client, webhook):
    from services.integrations.services.webhook_dispatcher import WebhookDispatcher
    
    dispatcher = WebhookDispatcher(db, redis)
    await dispatcher.dispatch("analysis.completed", {
        "analysis_id": "test",
        "deal_id": "test",
        "company_name": "Test Corp",
        "signal": "proceed"
    })
    
    # Verify HTTP POST was made
    assert mock_http.called
    call = mock_http.call_args
    assert "X-Fany-Signature" in call.kwargs["headers"]

def test_webhook_retry_on_failure(mock_http_failure, webhook, delivery):
    dispatcher = WebhookDispatcher(db, redis)
    await dispatcher._deliver(webhook, "test", {})
    
    # Verify retry scheduled
    updated = db.get(Webhook, webhook.id)
    assert updated.failure_count == 1
    
    delivery = db.get(WebhookDelivery, delivery.id)
    assert delivery.next_retry_at is not None

# tests/test_datarooms.py
def test_create_datasite_connection(client, org, mock_datasite_auth):
    resp = client.post("/settings/data-rooms", json={
        "provider": "datasite",
        "name": "Deal Room A",
        "credentials": {"access_token": "test-token"}
    })
    assert resp.status_code == 200

def test_sync_documents(client, connection, mock_datasite_docs):
    resp = client.post(f"/settings/data-rooms/{connection.id}/sync")
    assert resp.status_code == 200
    
    # Verify documents stored
    docs = client.get(f"/settings/data-rooms/{connection.id}/documents").json()
    assert len(docs["documents"]) > 0

def test_import_document_to_deal(client, connection, deal, dataroom_doc):
    resp = client.post(f"/settings/data-rooms/{connection.id}/documents/import", json={
        "document_ids": [dataroom_doc.id],
        "deal_id": deal.id
    })
    assert resp.json()["imported_count"] == 1

# tests/test_api_keys.py
def test_create_api_key(client, user):
    resp = client.post("/settings/api-keys", json={
        "name": "Integration key",
        "scopes": ["read:deals", "read:analyses"],
        "expires_at": None
    })
    assert resp.status_code == 200
    assert "key" in resp.json()
    assert resp.json()["key"].startswith("fany_")

def test_api_key_auth(api_client, api_key):
    resp = api_client.get("/api/v1/deals", headers={
        "Authorization": f"Bearer {api_key}"
    })
    assert resp.status_code == 200

def test_api_key_wrong_scope(api_client, api_key_readonly):
    resp = api_client.post("/api/v1/deals", headers={
        "Authorization": f"Bearer {api_key_readonly}"
    })
    assert resp.status_code == 403

def test_api_key_usage_logging(api_client, api_key):
    resp = api_client.get("/api/v1/deals", headers={
        "Authorization": f"Bearer {api_key}"
    })
    
    # Check usage logged
    usage = api_client.get(f"/settings/api-keys/{api_key.id}/usage").json()
    assert usage["summary"]["total_requests"] >= 1
```

## 6. Success Criteria

- [ ] `docker compose up` brings integrations service online
- [ ] `/healthz` returns 200
- [ ] Webhook CRUD operations work
- [ ] Webhook delivery posts to URL with signature
- [ ] Retry mechanism works on failure
- [ ] Test webhook endpoint sends test payload
- [ ] Datasite connection authenticates
- [ ] Document sync pulls documents
- [ ] Import document to deal works
- [ ] API key creation returns full key once
- [ ] API key authentication works
- [ ] Scope enforcement works
- [ ] Usage logging records requests
- [ ] Portal renders all integration settings
