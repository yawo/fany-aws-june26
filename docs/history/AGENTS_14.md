# AGENTS_14 — Admin Panel

> **Milestone**: M8.8
> **Depends on**: AGENTS_13 (Settings), AGENTS_08 (Audit trail), AGENTS_15 (Auth & RBAC)
> **Layer**: L1/L2
> **Owner**: Admin Team

## 1. Scope

Build the admin panel for managing users, organizations, licenses, feature flags, and system configuration.

## 2. Deliverables

### 2.1 Admin Service (Python)

Location: `services/admin/`

```
services/admin/
  __init__.py
  main.py                 # FastAPI app
  routes/
    __init__.py
    users.py              # user management endpoints
    organizations.py      # org management endpoints
    licenses.py           # license tier endpoints
    features.py           # feature flag endpoints
    audit.py              # audit log endpoints
    system.py             # system status endpoints
  models/
    __init__.py
    user.py
    organization.py
    license.py
    feature.py
    audit_log.py
  services/
    __init__.py
    user_service.py       # invite, deactivate, role change
    org_service.py        # create, adjust credits, tier change
    feature_service.py    # toggle features per org/global
    audit_service.py      # query audit logs
  tests/
    test_users.py
    test_organizations.py
    test_features.py
    test_audit.py
```

### 2.2 Database Schema

Uses tables defined in PLAN_ADDITION_1.md:
- `users`
- `organizations`
- `audit_logs`
- `license_tiers`

Additional tables:

```sql
CREATE TABLE feature_flags (
  id ULID PRIMARY KEY,
  name VARCHAR(100) UNIQUE NOT NULL,
  description TEXT,
  enabled_globally BOOLEAN NOT NULL DEFAULT false,
  rollout_percentage INTEGER NOT NULL DEFAULT 100,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE feature_flag_overrides (
  feature_id ULID REFERENCES feature_flags(id),
  organization_id ULID REFERENCES organizations(id),
  enabled BOOLEAN NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (feature_id, organization_id)
);

-- Seed feature flags
INSERT INTO feature_flags (id, name, description, enabled_globally) VALUES
  ('01HXYZ...', 'portfolio_monitoring', 'Portfolio company monitoring and covenant tracking', false),
  ('01HXYZ...', 'dcf_model', 'DCF valuation model generation', true),
  ('01HXYZ...', 'lbo_model', 'LBO model generation', true),
  ('01HXYZ...', 'experimental_agents', 'Beta access to experimental analysis agents', false);
```

### 2.3 API Endpoints

#### User Management

```
GET  /admin/users?page=1&limit=50&role=analyst|admin&status=active|inactive&org_id=ulid
  Response: {
    users: [
      {
        id: ulid,
        email: str,
        name: str,
        role: "analyst" | "admin",
        organization_id: ulid,
        organization_name: str,
        last_login_at: datetime | null,
        status: "active" | "inactive" | "pending",
        created_at: datetime,
        auth_provider: "email" | "google" | "sso"
      }
    ],
    total: int,
    page: int,
    limit: int
  }

POST /admin/users/invite
  Body: {
    email: str,
    name: str,
    role: "analyst" | "admin",
    organization_id: ulid
  }
  Response: {
    id: ulid,
    invite_sent: bool,
    invite_expires_at: datetime
  }

PUT /admin/users/{id}/role
  Body: { role: "analyst" | "admin" }
  Response: { success: true }

PUT /admin/users/{id}/status
  Body: { status: "active" | "inactive" }
  Response: { success: true }

POST /admin/users/{id}/reset-password
  Response: {
    reset_sent: bool,
    reset_expires_at: datetime
  }

POST /admin/users/bulk-deactivate
  Body: { user_ids: [ulid] }
  Response: { deactivated_count: int }

GET /admin/users/export
  Response: application/csv
```

#### Organization Management

```
GET  /admin/organizations?page=1&limit=50&tier=starter|professional|enterprise
  Response: {
    organizations: [
      {
        id: ulid,
        name: str,
        license_tier: str,
        deal_credits_remaining: int,
        deal_count: int,
        user_count: int,
        created_at: datetime
      }
    ],
    total: int
  }

POST /admin/organizations
  Body: {
    name: str,
    license_tier: "starter" | "professional" | "enterprise",
    initial_credits: int
  }
  Response: { id: ulid }

PUT /admin/organizations/{id}
  Body: { name: str }
  Response: { success: true }

PUT /admin/organizations/{id}/credits
  Body: {
    operation: "set" | "add" | "subtract",
    amount: int,
    reason: str
  }
  Response: {
    previous_credits: int,
    new_credits: int
  }

PUT /admin/organizations/{id}/tier
  Body: { tier: "starter" | "professional" | "enterprise" }
  Response: { success: true }

GET /admin/organizations/{id}/users
  Response: { users: [...] }

GET /admin/organizations/{id}/deals
  Response: { deals: [...] }
```

#### License Management

```
GET  /admin/licenses/tiers
  Response: {
    tiers: [
      {
        id: ulid,
        name: str,
        monthly_price_cents: int,
        included_deals: int,
        overage_price_cents: int,
        features: {
          portfolio_monitoring: bool,
          dcf_model: bool,
          lbo_model: bool,
          sso: bool,
          max_users: int
        }
      }
    ]
  }

PUT /admin/licenses/tiers/{tier_name}
  Body: {
    monthly_price_cents: int,
    included_deals: int,
    overage_price_cents: int,
    features: {...}
  }
  Response: { success: true }
```

#### Feature Flags

```
GET  /admin/features
  Response: {
    features: [
      {
        id: ulid,
        name: str,
        description: str,
        enabled_globally: bool,
        rollout_percentage: int,
        override_count: int
      }
    ]
  }

PUT /admin/features/{feature_id}
  Body: {
    enabled_globally: bool,
    rollout_percentage: int
  }
  Response: { success: true }

PUT /admin/features/{feature_id}/orgs/{org_id}
  Body: { enabled: bool }
  Response: { success: true }

DELETE /admin/features/{feature_id}/orgs/{org_id}
  Response: { success: true }
```

#### Audit Logs

```
GET  /admin/audit-logs?user_id=ulid&action=login|create|update|delete&from=ISO8601&to=ISO8601&page=1&limit=100
  Response: {
    logs: [
      {
        id: ulid,
        user_id: ulid,
        user_email: str,
        action: str,
        resource_type: str,
        resource_id: ulid,
        details: {...},
        ip_address: str,
        created_at: datetime
      }
    ],
    total: int
  }

GET  /admin/audit-logs/stream
  Response: text/event-stream
  Events: {
    event: audit_log,
    data: { id, user_email, action, resource_type, created_at }
  }

GET  /admin/audit-logs/export?from=ISO8601&to=ISO8601
  Response: application/csv
```

#### System Configuration

```
GET  /admin/system/status
  Response: {
    services: [
      {
        name: "ingestion",
        status: "healthy" | "degraded" | "down",
        last_check: datetime,
        latency_ms: int
      },
      { name: "graph", ... },
      { name: "agents", ... },
      { name: "rules", ... },
      { name: "models", ... },
      { name: "output", ... }
    ],
    overall: "healthy" | "degraded" | "down"
  }

GET  /admin/system/storage
  Response: {
    total_bytes: int,
    used_bytes: int,
    available_bytes: int,
    by_type: {
      documents: int,
      analyses: int,
      exports: int,
      other: int
    }
  }

PUT /admin/system/maintenance
  Body: {
    enabled: bool,
    message: str,
    estimated_duration_minutes: int
  }
  Response: { success: true }

GET  /admin/system/llm-providers
  Response: {
    providers: [
      {
        name: "deepseek",
        category: "fast_extract",
        status: "healthy" | "degraded" | "down",
        last_success: datetime,
        error_rate_pct: float
      }
    ]
  }
```

### 2.4 Portal UI Components

Location: `portal/src/routes/admin/`

```
portal/src/routes/admin/
  +layout.svelte           # admin layout with sidebar
  +layout.ts               # admin role check, redirect if not admin
  +page.svelte             # admin home (redirect to users)
  
  users/
    +page.svelte           # user list
    components/
      UserTable.svelte
      UserInviteModal.svelte
      UserBulkActions.svelte
  
  organizations/
    +page.svelte           # org list
    +page.ts
    [id]/
      +page.svelte         # org detail
      components/
        OrgDetails.svelte
        OrgUsersTable.svelte
        OrgDealsTable.svelte
        CreditAdjustModal.svelte
  
  licenses/
    +page.svelte           # license tiers
    components/
      TierCard.svelte
  
  features/
    +page.svelte           # feature flags
    components/
      FeatureTable.svelte
      FeatureOverrideModal.svelte
  
  audit/
    +page.svelte           # audit logs
    components/
      AuditLogTable.svelte
      AuditLogFilters.svelte
      AuditLogStream.svelte    # real-time SSE display
  
  system/
    +page.svelte           # system status
    components/
      ServiceHealthGrid.svelte
      StorageUsageCard.svelte
      LLMProvidersCard.svelte
      MaintenanceModeCard.svelte
```

## 3. Authorization

All endpoints require `admin` role. Enforced via middleware:

```python
from fastapi import Depends, HTTPException
from services.auth.middleware import get_current_user, require_role

@router.get("/admin/users")
async def list_users(
    user = Depends(require_role("admin")),
    ...
):
    ...
```

## 4. Audit Trail Integration

Every admin action emits an audit event to AGENTS_08:

```python
from services.audit.client import emit_audit_event

async def update_user_role(user_id: ulid, new_role: str, actor: User):
    # ... perform update ...
    await emit_audit_event(
        action="user.role_changed",
        resource_type="user",
        resource_id=user_id,
        details={"old_role": old_role, "new_role": new_role},
        actor_id=actor.id,
        ip_address=actor.ip_address
    )
```

Audit event types:
- `user.invited`, `user.deactivated`, `user.role_changed`, `user.password_reset`
- `organization.created`, `organization.credits_adjusted`, `organization.tier_changed`
- `feature.enabled`, `feature.disabled`, `feature.override_set`
- `system.maintenance_enabled`, `system.maintenance_disabled`

## 5. Feature Flag Resolution

```python
def is_feature_enabled(feature_name: str, org_id: ulid) -> bool:
    # Check org-specific override
    override = db.execute(
        "SELECT enabled FROM feature_flag_overrides WHERE feature_id = ? AND organization_id = ?",
        feature_id, org_id
    )
    if override:
        return override.enabled
    
    # Check global flag
    flag = db.execute("SELECT enabled_globally, rollout_percentage FROM feature_flags WHERE name = ?", feature_name)
    
    if not flag.enabled_globally:
        return False
    
    # Rollout percentage check (deterministic by org_id)
    org_hash = hash(org_id) % 100
    return org_hash < flag.rollout_percentage
```

## 6. SSE for Real-time Audit Logs

```python
from fastapi.responses import StreamingResponse

@router.get("/admin/audit-logs/stream")
async def stream_audit_logs():
    async def event_generator():
        async for event in subscribe_to_audit_events():
            yield f"event: audit_log\ndata: {event.json()}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream"
    )
```

## 7. Tests

```python
# tests/test_users.py
def test_list_users_returns_paginated(admin_client, org_with_users):
    resp = admin_client.get("/admin/users?page=1&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["users"]) <= 10
    assert "total" in data

def test_invite_user_creates_pending_user(admin_client, org):
    resp = admin_client.post("/admin/users/invite", json={
        "email": "newuser@example.com",
        "name": "New User",
        "role": "analyst",
        "organization_id": org.id
    })
    assert resp.status_code == 200
    assert resp.json()["invite_sent"] == True

def test_non_admin_cannot_access_users(analyst_client):
    resp = analyst_client.get("/admin/users")
    assert resp.status_code == 403

def test_bulk_deactivate(admin_client, users_to_deactivate):
    resp = admin_client.post("/admin/users/bulk-deactivate", json={
        "user_ids": [u.id for u in users_to_deactivate]
    })
    assert resp.json()["deactivated_count"] == len(users_to_deactivate)

# tests/test_organizations.py
def test_adjust_credits(admin_client, org):
    resp = admin_client.put(f"/admin/organizations/{org.id}/credits", json={
        "operation": "add",
        "amount": 5,
        "reason": "Promotional credit"
    })
    assert resp.json()["new_credits"] == org.deal_credits_remaining + 5

# tests/test_features.py
def test_feature_override_per_org(admin_client, org, feature):
    # Enable feature for specific org
    resp = admin_client.put(f"/admin/features/{feature.id}/orgs/{org.id}", json={
        "enabled": True
    })
    assert resp.status_code == 200
    
    # Verify resolution
    enabled = is_feature_enabled(feature.name, org.id)
    assert enabled == True

# tests/test_audit.py
def test_audit_log_emitted_on_user_creation(admin_client, org):
    resp = admin_client.post("/admin/users/invite", json={...})
    
    # Check audit log
    logs = admin_client.get("/admin/audit-logs?action=user.invited").json()["logs"]
    assert len(logs) == 1
    assert logs[0]["resource_type"] == "user"
```

## 8. Success Criteria

- [ ] `docker compose up` brings admin service online
- [ ] `/healthz` returns 200
- [ ] Non-admin users receive 403 on all admin endpoints
- [ ] User list with pagination works
- [ ] User invite sends email (mock in tests)
- [ ] Credit adjustment persists and emits audit event
- [ ] Feature flags can be toggled globally and per-org
- [ ] Audit log streaming via SSE works
- [ ] System status returns health of all services
- [ ] Portal renders admin panel with all sections
- [ ] Maintenance mode blocks non-admin access
