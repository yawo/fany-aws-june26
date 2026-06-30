# Fany — Plan Addition 1: User Dashboard, Settings & Admin Panel

> Extends `PLAN.md` with three new features: user dashboard, settings page, and admin panel.
> These features are implemented after M8 (Portal) and before M9 (Wirecard demo).

## 1. Feature Overview

| Feature | User Role | Purpose |
| :-- | :-- | :-- |
| User Dashboard | PE Analyst (VP/Principal) | View deal pipeline, recent analyses, portfolio snapshots, and quick actions |
| Settings Page | PE Analyst | Configure notification preferences, default analysis parameters, export formats, and integration settings |
| Admin Panel | Admin User | Manage users, licenses, feature flags, audit logs, and system configuration |

## 2. Architecture Impact

### 2.1 New Services

```
services/
  dashboard/           # Dashboard data aggregation API (python)
  settings/            # User preferences & configuration API (python)
  admin/               # Admin management API (python)
```

### 2.2 Database Schema Extensions

**users table** (new):
```sql
CREATE TABLE users (
  id ULID PRIMARY KEY,
  email VARCHAR(255) UNIQUE NOT NULL,
  name VARCHAR(255),
  role VARCHAR(50) NOT NULL,  -- 'analyst', 'admin'
  organization_id ULID REFERENCES organizations(id),
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
```

**organizations table** (new):
```sql
CREATE TABLE organizations (
  id ULID PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  license_tier VARCHAR(50) NOT NULL,  -- 'starter', 'professional', 'enterprise'
  deal_credits_remaining INTEGER,
  deal_credits_reset_at TIMESTAMPTZ,
  features JSONB NOT NULL DEFAULT '{}',  -- feature flags per org
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
```

**user_preferences table** (new):
```sql
CREATE TABLE user_preferences (
  user_id ULID PRIMARY KEY REFERENCES users(id),
  notifications JSONB NOT NULL DEFAULT '{}',
  analysis_defaults JSONB NOT NULL DEFAULT '{}',
  export_formats JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
```

**audit_logs table** (new, extends AGENTS_08):
```sql
CREATE TABLE audit_logs (
  id ULID PRIMARY KEY,
  user_id ULID REFERENCES users(id),
  action VARCHAR(100) NOT NULL,
  resource_type VARCHAR(100) NOT NULL,
  resource_id ULID,
  details JSONB NOT NULL DEFAULT '{}',
  ip_address INET,
  created_at TIMESTAMPTZ NOT NULL
);
```

### 2.3 Portal Router Extensions

```
portal/src/routes/
  dashboard/           # /dashboard — main user dashboard
  settings/            # /settings — user preferences
  admin/               # /admin/* — admin panel (admin role only)
```

## 3. Work-Package Breakdown

```
AGENTS_10 (existing)
    │
    └──> AGENTS_12  Dashboard service & UI
    │       │
    │       └──> AGENTS_13  Settings service & UI
    │               │
    │               └──> AGENTS_14  Admin panel (users, licenses, features, audit)
    │                       │
    │                       └── (bidirectional: AGENTS_14 ↔ AGENTS_08 for audit logs)
    │
    └──> AGENTS_15  Auth & RBAC (extends AGENTS_10 portal)
```

## 4. Agent Roster Addition

| File | Owner Scope | Layer | Key Deliverable |
| :-- | :-- | :-- | :-- |
| `AGENTS_12.md` | Dashboard | L1/L5 | Deal pipeline view, recent analyses, portfolio snapshots, quick actions |
| `AGENTS_13.md` | Settings | L1 | User preferences API + UI, notification config, analysis defaults |
| `AGENTS_14.md` | Admin Panel | L1/L2 | User management, license management, feature flags, audit log viewer |
| `AGENTS_15.md` | Auth & RBAC | L0 | Authentication, role-based access control, session management |

## 5. Feature Specifications

### 5.1 User Dashboard

**Purpose**: Central hub for PE analysts to track their deal pipeline and access recent work.

**Components**:
1. **Deal Pipeline Widget**
   - Columns: Active, In Progress, Completed
   - Each deal card shows: company name, status, last activity, EBITDA adjustment %
   - Click → navigate to deal workspace

2. **Recent Analyses Widget**
   - Last 10 analyses with: company name, date, signal (Proceed/Caution/Do Not Proceed)
   - Quick view modal for one-page summary
   - Download PDF link

3. **Portfolio Snapshots Widget** (for portfolio monitoring, M10+)
   - Companies with covenant status
   - Alert indicators for breached thresholds
   - Placeholder in M8.5, fully functional post-MVP

4. **Quick Actions**
   - "New Deal" button → upload flow
   - "Upload Document" button → existing deal selection
   - "Export All Analyses" button

5. **Usage Stats** (for per-deal pricing visibility)
   - Deals this quarter: X / Y credits
   - Current license tier
   - Upgrade prompt if near limit

**API Endpoints** (Dashboard service):
```
GET  /dashboard/summary           # aggregated stats for hero
GET  /dashboard/pipeline          # deal pipeline with status
GET  /dashboard/recent-analyses   # last N analyses
GET  /dashboard/usage             # credit consumption
```

### 5.2 Settings Page

**Purpose**: Let users customize their Fany experience.

**Sections**:

1. **Notifications**
   - Email when analysis completes: on/off
   - Email when flag is detected above threshold: on/off, threshold slider
   - Weekly digest summary: on/off
   - Deal status change notifications: on/off

2. **Analysis Defaults**
   - Default analysis depth: Standard / Deep / Comprehensive
   - Default currency for output: EUR / USD / GBP
   - Default confidence threshold for flag highlighting: Low / Medium / High
   - Auto-generate Excel export: on/off
   - Include management integrity agent: on/off

3. **Export Formats**
   - Default PDF layout: Compact / Full
   - Excel template preference: Standard / Custom (upload)
   - Include audit trail JSON in export: on/off

4. **Integrations** (post-MVP placeholder)
   - API key management
   - Webhook URLs for analysis completion
   - Datasite / Intralinks connection status

5. **Appearance**
   - Theme: Light / Dark / System
   - DateFormat: DD/MM/YYYY vs MM/DD/YYYY
   - Number format: European (1.000,00) vs US (1,000.00)

**API Endpoints** (Settings service):
```
GET    /settings                   # retrieve all preferences
PUT    /settings/notifications     # update notification prefs
PUT    /settings/analysis          # update analysis defaults
PUT    /settings/exports           # update export formats
PUT    /settings/appearance        # update appearance prefs
```

### 5.3 Admin Panel

**Purpose**: Enable admin users to manage the Fany deployment.

**Sections**:

1. **User Management**
   - User list with: email, name, role, organization, last login, status
   - Actions: invite user, deactivate, change role, reset password
   - Bulk actions: deactivate selected, export user list
   - Search and filter by organization, role, status

2. **Organization Management**
   - Organization list with: name, tier, credits remaining, deal count, created date
   - Actions: create org, adjust credits, change tier, manage features
   - View org's users and deals

3. **License Management**
   - License tiers configuration (starter/professional/enterprise feature matrix)
   - Credit allocation per tier
   - Credit reset schedules
   - License key generation (if applicable)

4. **Feature Flags**
   - Toggle features per organization: portfolio_monitoring, dcf_model, lbo_model, experimental_agents
   - Global feature toggles for all orgs
   - Feature rollout percentage

5. **Audit Logs**
   - Searchable log of all admin actions
   - Filter by: user, action type, date range, resource
   - Export to CSV
   - Real-time log streaming (SSE or WebSocket)

6. **System Configuration**
   - LLM provider status and health
   - Storage usage stats
   - Service health dashboard
   - Maintenance mode toggle

7. **Authorization Rules**
   - Define which roles can access which features
   - Control who can invite users, adjust credits, view audit logs
   - Permission templates for common scenarios

**API Endpoints** (Admin service):
```
# User management
GET    /admin/users                # list users
POST   /admin/users/invite         # invite new user
PUT    /admin/users/{id}/role      # change role
PUT    /admin/users/{id}/status    # activate/deactivate
POST   /admin/users/{id}/reset-password

# Organization management
GET    /admin/organizations        # list orgs
POST   /admin/organizations        # create org
PUT    /admin/organizations/{id}   # update org
PUT    /admin/organizations/{id}/credits   # adjust credits
GET    /admin/organizations/{id}/users    # org's users

# License management
GET    /admin/licenses/tiers       # get tier configurations
PUT    /admin/licenses/tiers/{tier} # update tier config

# Feature flags
GET    /admin/features             # list all features
PUT    /admin/features/{feature}   # update feature toggle
PUT    /admin/features/{feature}/orgs/{org_id}  # per-org toggle

# Audit logs
GET    /admin/audit-logs           # list audit logs with filters
GET    /admin/audit-logs/stream    # SSE stream

# System configuration
GET    /admin/system/status        # health of all services
PUT    /admin/system/maintenance   # toggle maintenance mode
GET    /admin/system/storage       # storage usage stats
```

## 6. Milestone Extension

| Milestone | Agents Done | Gate |
| :-- | :-- | :-- |
| M8 — Portal | 10 | Upload + view one-page + run scenario simulator in browser |
| M8.5 — Auth & RBAC | 15 | Login flow works, roles enforced, protected routes redirect |
| M8.6 — Dashboard | 12 | User sees their deal pipeline, recent analyses, and usage stats |
| M8.7 — Settings | 13 | User can save preferences, defaults apply to new analyses |
| M8.8 — Admin Panel | 14 | Admin can invite user, adjust credits, view audit logs |
| M9 — Wirecard & compliance | 11 | Full Wirecard run end-to-end surfaces ≥3 of the 4 PRD red flags |

## 7. Dependencies & Integration

### 7.1 Integration with Existing Agents

| Agent | Integration Point |
| :-- | :-- |
| AGENTS_08 (Audit trail) | Admin panel reads audit logs; all admin actions emit audit events |
| AGENTS_01 (Ingestion) | Dashboard shows document counts per deal |
| AGENTS_09 (Output) | Dashboard links to one-page PDFs and analysis packs |
| AGENTS_10 (Portal) | Auth & RBAC protects all routes; dashboard/settings/admin are new routes |

### 7.2 RBAC Permission Matrix

| Permission | Analyst | Admin |
| :-- | :-- | :-- |
| View own dashboard | ✓ | ✓ |
| View all dashboards | ✗ | ✓ |
| Modify own settings | ✓ | ✓ |
| Modify others' settings | ✗ | ✓ |
| Manage users | ✗ | ✓ |
| Manage organizations | ✗ | ✓ |
| Adjust credits | ✗ | ✓ |
| Toggle features | ✗ | ✓ |
| View audit logs (own) | ✓ | ✓ |
| View audit logs (all) | ✗ | ✓ |
| System configuration | ✗ | ✓ |

## 8. Security Considerations

1. **Authentication**
   - Email/password with bcrypt hashing
   - JWT tokens with short expiry (15 min) + refresh tokens
   - Optional SSO integration (post-MVP)

2. **Authorization**
   - Role-based access control enforced at API middleware layer
   - Resource-level permissions (user can only access their org's deals)
   - Admin actions require MFA (post-MVP)

3. **Audit Trail**
   - All admin actions logged with user, timestamp, IP, and details
   - Audit logs are immutable (append-only)
   - Retention policy: 7 years for compliance

4. **Data Isolation**
   - Multi-tenant: users from org A cannot see org B's data
   - Row-level security in PostgreSQL
   - Encrypted at rest (AES-256)

## 9. Implementation Notes

1. **Authentication Library**: Use `python-jose` for JWT handling, `passlib[bcrypt]` for password hashing.

2. **RBAC Implementation**: Middleware decorator `@require_permission("manage_users")` on admin endpoints.

3. **Dashboard Performance**: Cache dashboard summary in Redis with 5-minute TTL. Invalidate on deal status change.

4. **Feature Flags**: Store in `organizations.features` JSONB column. Check at service start and on flag toggle.

5. **Audit Log Streaming**: Server-Sent Events (SSE) for real-time log streaming to admin panel.

## 10. Authentication Extensions

### 10.1 Google OAuth 2.0 (M8.5)

**Purpose**: Enable users to sign in with their Google Workspace account, reducing friction for enterprise adoption.

**Flow**:
1. User clicks "Sign in with Google" on login page
2. Redirect to Google OAuth consent screen
3. Google redirects back with authorization code
4. Backend exchanges code for Google ID token
5. Verify token, extract email, find or create user
6. Issue Fany JWT tokens

**Database Schema Extensions**:
```sql
ALTER TABLE users ADD COLUMN auth_provider VARCHAR(50) DEFAULT 'email';  -- 'email', 'google'
ALTER TABLE users ADD COLUMN provider_id VARCHAR(255);  -- Google sub (subject)
ALTER TABLE users ADD COLUMN avatar_url VARCHAR(500);
ALTER TABLE users ADD COLUMN password_hash VARCHAR(255);  -- nullable for OAuth-only users
```

**API Endpoints**:
```
GET  /auth/google               # redirect to Google OAuth
GET  /auth/google/callback      # handle OAuth callback, issue tokens
POST /auth/google/mobile        # mobile: exchange Google ID token for Fany tokens
```

**Configuration** (env vars):
```
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=https://fany.example.com/auth/google/callback
```

**Security**:
- Verify `aud` claim matches client ID
- Verify `iss` claim is `accounts.google.com`
- Check token expiry
- Validate email domain against organization whitelist (optional)
- Store only Google `sub` (subject ID), never raw tokens

**Portal UI Changes**:
- Add "Sign in with Google" button on login page
- Settings page: show linked Google account, unlink option
- Admin: view auth provider per user in user list

### 10.2 Multi-Factor Authentication (MFA) (M10)

**Purpose**: Add TOTP-based MFA for admin and high-privilege accounts.

**Database Schema**:
```sql
CREATE TABLE user_mfa (
  user_id ULID PRIMARY KEY REFERENCES users(id),
  mfa_enabled BOOLEAN NOT NULL DEFAULT false,
  mfa_secret VARCHAR(255),  -- encrypted TOTP secret
  backup_codes JSONB,       -- array of hashed backup codes
  verified_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL
);
```

**Flow**:
1. User enables MFA in settings
2. Generate TOTP secret, show QR code
3. User scans with authenticator app, enters code
4. Verify code, store encrypted secret
5. Generate backup codes

**API Endpoints**:
```
POST /auth/mfa/enable         # generate secret + QR code
POST /auth/mfa/verify         # verify TOTP code during setup
POST /auth/mfa/disable        # disable MFA (requires password)
POST /auth/mfa/backup-codes   # regenerate backup codes
POST /auth/login/mfa          # second factor verification
```

### 10.3 SSO / SAML 2.0 (M10)

**Purpose**: Enterprise SSO integration for larger organizations with existing identity providers.

**Database Schema**:
```sql
CREATE TABLE sso_configurations (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  provider_type VARCHAR(50) NOT NULL,  -- 'saml', 'oidc'
  name VARCHAR(255) NOT NULL,
  config JSONB NOT NULL,  -- SAML: entry_point, certificate, issuer
                          -- OIDC: discovery_url, client_id, client_secret
  attribute_mapping JSONB NOT NULL DEFAULT '{}',  -- email, name, groups
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

ALTER TABLE users ADD COLUMN sso_id ULID REFERENCES sso_configurations(id);
```

**Supported Providers**:
- Okta
- Azure AD / Microsoft Entra ID
- Google Workspace (SAML)
- OneLogin
- Custom SAML 2.0 / OIDC

**API Endpoints**:
```
GET  /auth/sso/{org_slug}              # redirect to SSO provider
GET  /auth/sso/{org_slug}/callback     # handle SSO callback
POST /admin/sso                        # create SSO config (admin)
PUT  /admin/sso/{id}                   # update SSO config
DELETE /admin/sso/{id}                 # disable SSO
```

## 11. Billing Integration (M10)

**Purpose**: Self-serve license purchase and subscription management via Stripe.

### 11.1 Database Schema

```sql
CREATE TABLE billing_accounts (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  stripe_customer_id VARCHAR(255) UNIQUE NOT NULL,
  stripe_subscription_id VARCHAR(255),
  billing_email VARCHAR(255),
  billing_address JSONB,
  payment_method_last4 VARCHAR(4),
  payment_method_brand VARCHAR(50),
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE billing_history (
  id ULID PRIMARY KEY,
  billing_account_id ULID NOT NULL REFERENCES billing_accounts(id),
  stripe_invoice_id VARCHAR(255) UNIQUE NOT NULL,
  amount_cents INTEGER NOT NULL,
  currency VARCHAR(3) NOT NULL,
  status VARCHAR(50) NOT NULL,  -- 'paid', 'open', 'void', 'uncollectible'
  invoice_pdf_url VARCHAR(500),
  invoice_date TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE license_tiers (
  id ULID PRIMARY KEY,
  name VARCHAR(50) NOT NULL,  -- 'starter', 'professional', 'enterprise'
  stripe_price_id VARCHAR(255) NOT NULL,
  monthly_price_cents INTEGER NOT NULL,
  included_deals INTEGER NOT NULL,
  overage_price_cents INTEGER NOT NULL,
  features JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
```

### 11.2 Stripe Integration

**Webhooks**:
```
POST /billing/webhooks/stripe
  - invoice.paid → credit allocation
  - invoice.payment_failed → notify admin, flag org
  - customer.subscription.updated → tier change
  - customer.subscription.deleted → downgrade or suspend
```

**API Endpoints**:
```
# Public (authenticated)
GET  /billing/subscription         # current subscription details
POST /billing/checkout             # create Stripe checkout session
POST /billing/portal               # create Stripe customer portal session
GET  /billing/history              # invoice history

# Admin
GET  /admin/billing/accounts       # list billing accounts
GET  /admin/billing/tiers          # list license tiers
PUT  /admin/billing/tiers/{id}     # update tier pricing
POST /admin/billing/refund         # process manual refund
```

### 11.3 License Tier Management

| Tier | Price/Month | Included Deals | Overage/Deal | Features |
| :-- | :-- | :-- | :-- | :-- |
| Starter | EUR 500 | 3 | EUR 200 | Basic analysis, PDF export, 1 user |
| Professional | EUR 2,000 | 10 | EUR 150 | Deep analysis, Excel export, portfolio monitoring, 5 users |
| Enterprise | EUR 8,000 | 50 | EUR 100 | All features, unlimited users, SSO, custom integrations |

## 12. Team Management (M11)

**Purpose**: Sub-organizations, team leads, and granular permissions.

### 12.1 Database Schema

```sql
CREATE TABLE teams (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  name VARCHAR(255) NOT NULL,
  description TEXT,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE team_members (
  team_id ULID REFERENCES teams(id),
  user_id ULID REFERENCES users(id),
  role VARCHAR(50) NOT NULL,  -- 'member', 'lead', 'admin'
  joined_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (team_id, user_id)
);

CREATE TABLE permissions (
  id ULID PRIMARY KEY,
  name VARCHAR(100) UNIQUE NOT NULL,
  description TEXT
);

CREATE TABLE role_permissions (
  role_name VARCHAR(50) NOT NULL,
  permission_id ULID REFERENCES permissions(id),
  PRIMARY KEY (role_name, permission_id)
);

CREATE TABLE team_permissions (
  team_id ULID REFERENCES teams(id),
  permission_id ULID REFERENCES permissions(id),
  PRIMARY KEY (team_id, permission_id)
);

ALTER TABLE deals ADD COLUMN team_id ULID REFERENCES teams(id);
```

### 12.2 Team Roles

| Role | Scope | Permissions |
| :-- | :-- | :-- |
| Member | Team deals | View, create, edit; export; comment |
| Lead | Team deals + members | Member + invite members; remove members; assign deals |
| Admin | Organization | Full org access; manage teams; billing; settings |

### 12.3 API Endpoints

```
# Team management
GET    /teams                        # list user's teams
POST   /teams                        # create team (admin)
GET    /teams/{id}                   # team details
PUT    /teams/{id}                   # update team
DELETE /teams/{id}                   # delete team (admin)

# Team membership
GET    /teams/{id}/members           # list team members
POST   /teams/{id}/members           # add member (lead+)
PUT    /teams/{id}/members/{user_id} # change member role
DELETE /teams/{id}/members/{user_id} # remove member

# Team deals
GET    /teams/{id}/deals             # team's deals
POST   /teams/{id}/deals             # assign deal to team
```

## 13. White-Label / Custom Branding (M12)

**Purpose**: Allow organizations to customize Fany's appearance with their brand.

### 13.1 Database Schema

```sql
CREATE TABLE brand_configurations (
  organization_id ULID PRIMARY KEY REFERENCES organizations(id),
  logo_url VARCHAR(500),
  logo_url_dark VARCHAR(500),  -- for dark mode
  primary_color VARCHAR(7),    -- hex color
  secondary_color VARCHAR(7),
  accent_color VARCHAR(7),
  font_family VARCHAR(100),
  custom_css TEXT,
  report_footer_text TEXT,
  report_footer_logo_url VARCHAR(500),
  email_from_name VARCHAR(100),
  email_reply_to VARCHAR(255),
  custom_domain VARCHAR(255),
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE custom_email_templates (
  organization_id ULID REFERENCES organizations(id),
  template_type VARCHAR(50) NOT NULL,  -- 'analysis_complete', 'invite', 'alert'
  subject_template TEXT NOT NULL,
  body_template TEXT NOT NULL,
  PRIMARY KEY (organization_id, template_type)
);
```

### 13.2 Custom Domains

**Flow**:
1. Admin configures custom domain in settings
2. Fany provides DNS CNAME target
3. Admin adds CNAME record
4. Fany provisions TLS certificate (Let's Encrypt)
5. Domain activated

**Database**:
```sql
CREATE TABLE custom_domains (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  domain VARCHAR(255) UNIQUE NOT NULL,
  verification_token VARCHAR(255) NOT NULL,
  verified_at TIMESTAMPTZ,
  tls_provisioned_at TIMESTAMPTZ,
  status VARCHAR(50) NOT NULL,  -- 'pending', 'verified', 'active', 'failed'
  created_at TIMESTAMPTZ NOT NULL
);
```

### 13.3 API Endpoints

```
# Branding
GET  /settings/branding                # get brand config
PUT  /settings/branding                # update brand config
POST /settings/branding/logo           # upload logo

# Custom domains
GET  /settings/domains                 # list custom domains
POST /settings/domains                 # add custom domain
POST /settings/domains/{id}/verify     # trigger verification
DELETE /settings/domains/{id}          # remove domain
```

## 14. Advanced Integrations (M11-M12)

### 14.1 Webhooks

**Purpose**: Notify external systems when events occur.

**Database Schema**:
```sql
CREATE TABLE webhooks (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  name VARCHAR(255) NOT NULL,
  url VARCHAR(500) NOT NULL,
  secret VARCHAR(255) NOT NULL,  -- for signature verification
  events JSONB NOT NULL,  -- ['analysis.completed', 'flag.detected', 'deal.created']
  enabled BOOLEAN NOT NULL DEFAULT true,
  last_triggered_at TIMESTAMPTZ,
  last_status INTEGER,
  failure_count INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE webhook_deliveries (
  id ULID PRIMARY KEY,
  webhook_id ULID NOT NULL REFERENCES webhooks(id),
  event_type VARCHAR(100) NOT NULL,
  payload JSONB NOT NULL,
  response_status INTEGER,
  response_body TEXT,
  delivered_at TIMESTAMPTZ,
  attempts INTEGER NOT NULL DEFAULT 1,
  next_retry_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL
);
```

**API Endpoints**:
```
GET    /settings/webhooks                 # list webhooks
POST   /settings/webhooks                 # create webhook
GET    /settings/webhooks/{id}            # webhook details
PUT    /settings/webhooks/{id}            # update webhook
DELETE /settings/webhooks/{id}            # delete webhook
GET    /settings/webhooks/{id}/deliveries # delivery history
POST   /settings/webhooks/{id}/test       # send test event
```

### 14.2 Data Room Connectors (M11)

**Supported Platforms**:
- Datasite
- Intralinks
- Ansarada
- Google Drive
- Microsoft SharePoint
- Dropbox

**Database Schema**:
```sql
CREATE TABLE data_room_connections (
  id ULID PRIMARY KEY,
  organization_id ULID NOT NULL REFERENCES organizations(id),
  provider VARCHAR(50) NOT NULL,
  name VARCHAR(255) NOT NULL,
  credentials_ref VARCHAR(255) NOT NULL,  -- encrypted credential ID
  last_sync_at TIMESTAMPTZ,
  sync_status VARCHAR(50) NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE data_room_documents (
  id ULID PRIMARY KEY,
  connection_id ULID NOT NULL REFERENCES data_room_connections(id),
  external_id VARCHAR(255) NOT NULL,
  name VARCHAR(500) NOT NULL,
  path VARCHAR(1000),
  size_bytes BIGINT,
  last_modified_at TIMESTAMPTZ,
  synced_at TIMESTAMPTZ NOT NULL,
  fany_document_id ULID,  -- link to ingested document
  UNIQUE (connection_id, external_id)
);
```

**API Endpoints**:
```
GET    /settings/data-rooms                 # list connections
POST   /settings/data-rooms                 # create connection (OAuth flow)
GET    /settings/data-rooms/{id}            # connection details
DELETE /settings/data-rooms/{id}            # disconnect
POST   /settings/data-rooms/{id}/sync       # trigger manual sync
GET    /settings/data-rooms/{id}/documents  # list synced documents
```

### 14.3 API Access

**Purpose**: Programmatic access to Fany for power users and integrations.

**Database Schema**:
```sql
CREATE TABLE api_keys (
  id ULID PRIMARY KEY,
  user_id ULID NOT NULL REFERENCES users(id),
  name VARCHAR(255) NOT NULL,
  key_hash VARCHAR(255) NOT NULL,  -- hashed API key
  key_prefix VARCHAR(8) NOT NULL,  -- first 8 chars for identification
  scopes JSONB NOT NULL,  -- ['read:deals', 'write:deals', 'read:analyses']
  expires_at TIMESTAMPTZ,
  last_used_at TIMESTAMPTZ,
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE api_key_usage (
  id ULID PRIMARY KEY,
  api_key_id ULID NOT NULL REFERENCES api_keys(id),
  endpoint VARCHAR(255) NOT NULL,
  method VARCHAR(10) NOT NULL,
  status_code INTEGER NOT NULL,
  response_time_ms INTEGER,
  ip_address INET,
  created_at TIMESTAMPTZ NOT NULL
);
```

**API Endpoints**:
```
GET    /settings/api-keys                 # list user's API keys
POST   /settings/api-keys                 # create API key
DELETE /settings/api-keys/{id}            # revoke API key
GET    /settings/api-keys/{id}/usage      # usage statistics
```

## 15. Notification System (M10)

**Purpose**: Email, in-app, and webhook notifications.

### 15.1 Database Schema

```sql
CREATE TABLE notification_preferences (
  user_id ULID PRIMARY KEY REFERENCES users(id),
  email_enabled BOOLEAN NOT NULL DEFAULT true,
  in_app_enabled BOOLEAN NOT NULL DEFAULT true,
  preferences JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE notifications (
  id ULID PRIMARY KEY,
  user_id ULID NOT NULL REFERENCES users(id),
  type VARCHAR(100) NOT NULL,
  title VARCHAR(255) NOT NULL,
  body TEXT NOT NULL,
  data JSONB NOT NULL DEFAULT '{}',
  read_at TIMESTAMPTZ,
  emailed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_notifications_user_unread ON notifications(user_id) 
  WHERE read_at IS NULL;
```

### 15.2 Notification Types

| Type | Trigger | Email | In-App |
| :-- | :-- | :-- | :-- |
| analysis.completed | Analysis finishes | ✓ | ✓ |
| flag.detected | High-confidence flag | ✓ | ✓ |
| deal.invited | Added to deal | ✓ | ✓ |
| team.invited | Added to team | ✓ | ✓ |
| credit.low | Credits < 20% | ✓ | ✓ |
| billing.renewal | Subscription renewal | ✓ | ✓ |
| system.maintenance | Scheduled maintenance | ✓ | ✓ |

### 15.3 API Endpoints

```
GET  /notifications                  # list notifications (paginated)
POST /notifications/{id}/read        # mark as read
POST /notifications/read-all         # mark all as read
GET  /notifications/unread-count     # unread count
```

## 16. Extended Milestone Roadmap

| Milestone | Agents Done | Gate |
| :-- | :-- | :-- |
| M8 — Portal | 10 | Upload + view one-page + run scenario simulator |
| M8.5 — Auth & RBAC | 15 | Login with email/password, Google OAuth, roles enforced |
| M8.6 — Dashboard | 12 | User sees deal pipeline, recent analyses, usage stats |
| M8.7 — Settings | 13 | User saves preferences, defaults apply to new analyses |
| M8.8 — Admin Panel | 14 | Admin manages users, credits, views audit logs |
| M9 — Wirecard & compliance | 11 | Full Wirecard run E2E surfaces ≥3 PRD red flags |
| M10 — Billing & MFA | 16 | Stripe checkout, subscription management, TOTP MFA |
| M11 — Teams & Integrations | 17, 18 | Teams, webhooks, data room connectors, API keys |
| M12 — White-label | 19 | Custom branding, custom domains, email templates |

## 17. Extended Agent Roster

| File | Owner Scope | Layer | Key Deliverable |
| :-- | :-- | :-- | :-- |
| `AGENTS_12.md` | Dashboard | L1/L5 | Deal pipeline, recent analyses, portfolio snapshots |
| `AGENTS_13.md` | Settings | L1 | User preferences, notification config, appearance |
| `AGENTS_14.md` | Admin Panel | L1/L2 | User/org/license management, feature flags, audit logs |
| `AGENTS_15.md` | Auth & RBAC | L0 | Email/password, Google OAuth, JWT, role middleware |
| `AGENTS_16.md` | Billing & MFA | L0 | Stripe integration, subscription management, TOTP MFA, SSO |
| `AGENTS_17.md` | Teams | L1 | Team CRUD, membership, permissions, deal assignment |
| `AGENTS_18.md` | Integrations | L1 | Webhooks, data room connectors, API key management |
| `AGENTS_19.md` | White-label | L1 | Custom branding, domains, email templates |

## 18. Extended Dependency Graph

```
AGENTS_15 (Auth)
    │
    ├──> AGENTS_16 (Billing & MFA)
    │       │
    │       └──> AGENTS_17 (Teams) ←──┐
    │               │                 │
    │               └──> AGENTS_18 (Integrations)
    │                       │
    │                       └──> AGENTS_19 (White-label)
    │
    └──> AGENTS_12 (Dashboard)
            │
            └──> AGENTS_13 (Settings)
                    │
                    └──> AGENTS_14 (Admin Panel)
                            │
                            └── (bidirectional with AGENTS_08 for audit logs)
```
