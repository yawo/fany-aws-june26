-- AGENTS_14 admin panel schema.
-- Owns the users / organizations / license_tiers / audit_logs tables referenced
-- by PLAN_ADDITION_1.md §2.2, plus the feature_flags + feature_flag_overrides
-- tables from AGENTS_14 §2.2. The admin service is the only writer for these
-- tables (read replicas for the portal BFF/dashboard go through their own
-- services); audit_logs are distinct from the AGENTS_08 append-only
-- audit_events trail — they record *admin* actions specifically, and every
-- admin action is *also* emitted as an AGENTS_08 AuditEvent so the two trails
-- stay consistent (AGENTS_14 §4 "Every admin action emits an audit event").

-- organizations MUST be created before users (FK dependency).
CREATE TABLE IF NOT EXISTS organizations (
    id                       CHAR(26) PRIMARY KEY,
    name                     VARCHAR(255) NOT NULL,
    license_tier             VARCHAR(50) NOT NULL DEFAULT 'starter'
                             CHECK (license_tier IN ('starter','professional','enterprise')),
    deal_credits_remaining   INTEGER NOT NULL DEFAULT 3,
    deal_credits_reset_at    TIMESTAMPTZ,
    features                 JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_organizations_tier ON organizations (license_tier);

CREATE TABLE IF NOT EXISTS users (
    id               CHAR(26) PRIMARY KEY,
    email            VARCHAR(255) UNIQUE NOT NULL,
    name             VARCHAR(255),
    password_hash    VARCHAR(255),
    role             VARCHAR(50) NOT NULL DEFAULT 'analyst'
                     CHECK (role IN ('analyst','admin')),
    organization_id  CHAR(26) REFERENCES organizations(id),
    organization_name VARCHAR(255),
    auth_provider    VARCHAR(50) NOT NULL DEFAULT 'email'
                     CHECK (auth_provider IN ('email','google','sso')),
    provider_id      VARCHAR(255),
    avatar_url       VARCHAR(500),
    status           VARCHAR(50) NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('active','inactive','pending')),
    last_login_at    TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_organization ON users (organization_id);
CREATE INDEX IF NOT EXISTS idx_users_role ON users (role);
CREATE INDEX IF NOT EXISTS idx_users_status ON users (status);

CREATE TABLE IF NOT EXISTS license_tiers (
    id                    CHAR(26) PRIMARY KEY,
    name                  VARCHAR(50) UNIQUE NOT NULL
                          CHECK (name IN ('starter','professional','enterprise')),
    stripe_price_id       VARCHAR(255),
    monthly_price_cents   INTEGER NOT NULL,
    included_deals        INTEGER NOT NULL,
    overage_price_cents   INTEGER NOT NULL,
    features              JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Admin action log (distinct from AGENTS_08 append-only audit_events, which is
-- the canonical, versioned trail). One row per admin action: who, what, when,
-- ip, details. Append-only in practice (no UPDATE/DELETE path in the service).
CREATE TABLE IF NOT EXISTS audit_logs (
    id             CHAR(26) PRIMARY KEY,
    user_id        CHAR(26) REFERENCES users(id),
    user_email     VARCHAR(255),
    action         VARCHAR(100) NOT NULL,
    resource_type  VARCHAR(100) NOT NULL,
    resource_id    CHAR(26),
    details        JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address     VARCHAR(45),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON audit_logs (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs (action, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_resource ON audit_logs (resource_type, resource_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs (created_at DESC);

CREATE TABLE IF NOT EXISTS feature_flags (
    id                   CHAR(26) PRIMARY KEY,
    name                 VARCHAR(100) UNIQUE NOT NULL,
    description          TEXT,
    enabled_globally     BOOLEAN NOT NULL DEFAULT false,
    rollout_percentage   INTEGER NOT NULL DEFAULT 100
                         CHECK (rollout_percentage BETWEEN 0 AND 100),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS feature_flag_overrides (
    feature_id       CHAR(26) REFERENCES feature_flags(id) ON DELETE CASCADE,
    organization_id  CHAR(26) REFERENCES organizations(id) ON DELETE CASCADE,
    enabled          BOOLEAN NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (feature_id, organization_id)
);

-- INFRA-N1: Seed the default organization referenced by auth_schema user seeds.
INSERT INTO organizations (id, name, license_tier, deal_credits_remaining)
VALUES ('01HK153X000000000000000009', 'Fany', 'starter', 99)
ON CONFLICT (id) DO NOTHING;

-- deals table (owned by ingestion, created here because teams_schema + others FK to it).
CREATE TABLE IF NOT EXISTS deals (
    id               CHAR(26) PRIMARY KEY,
    name             VARCHAR(500) NOT NULL,
    organization_id  CHAR(26) REFERENCES organizations(id),
    status           VARCHAR(50) NOT NULL DEFAULT 'active',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- documents table (owned by ingestion, created here because integrations_schema FKs to it).
CREATE TABLE IF NOT EXISTS documents (
    id               CHAR(26) PRIMARY KEY,
    deal_id          CHAR(26) REFERENCES deals(id) ON DELETE CASCADE,
    filename         VARCHAR(500) NOT NULL,
    mime_type        VARCHAR(100),
    size_bytes       BIGINT,
    storage_key      VARCHAR(1000),
    status           VARCHAR(50) NOT NULL DEFAULT 'pending',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed the four documented feature flags (AGENTS_14 §2.2). Stable ULIDs so the
-- admin service + tests can reference them by name without a live DB.
INSERT INTO feature_flags (id, name, description, enabled_globally) VALUES
  ('01HK153X000000000000000001', 'portfolio_monitoring',
   'Portfolio company monitoring and covenant tracking', false),
  ('01HK153X000000000000000002', 'dcf_model',
   'DCF valuation model generation', true),
  ('01HK153X000000000000000003', 'lbo_model',
   'LBO model generation', true),
  ('01HK153X000000000000000004', 'experimental_agents',
   'Beta access to experimental analysis agents', false)
ON CONFLICT (name) DO NOTHING;

-- Seed the three documented license tiers (PLAN_ADDITION_1.md §11.3).
INSERT INTO license_tiers (id, name, monthly_price_cents, included_deals, overage_price_cents, features) VALUES
  ('01HK153X000000000000000005', 'starter', 50000, 3, 20000,
   '{"portfolio_monitoring": false, "dcf_model": true, "lbo_model": false, "sso": false, "max_users": 1}'::jsonb),
  ('01HK153X000000000000000006', 'professional', 200000, 10, 15000,
   '{"portfolio_monitoring": true, "dcf_model": true, "lbo_model": true, "sso": false, "max_users": 5}'::jsonb),
  ('01HK153X000000000000000007', 'enterprise', 800000, 50, 10000,
   '{"portfolio_monitoring": true, "dcf_model": true, "lbo_model": true, "sso": true, "max_users": 100000}'::jsonb)
ON CONFLICT (name) DO NOTHING;

CREATE OR REPLACE FUNCTION touch_admin_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_users_updated_at ON users;
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW
    EXECUTE FUNCTION touch_admin_updated_at();

DROP TRIGGER IF EXISTS trg_organizations_updated_at ON organizations;
CREATE TRIGGER trg_organizations_updated_at
    BEFORE UPDATE ON organizations
    FOR EACH ROW
    EXECUTE FUNCTION touch_admin_updated_at();

DROP TRIGGER IF EXISTS trg_license_tiers_updated_at ON license_tiers;
CREATE TRIGGER trg_license_tiers_updated_at
    BEFORE UPDATE ON license_tiers
    FOR EACH ROW
    EXECUTE FUNCTION touch_admin_updated_at();

DROP TRIGGER IF EXISTS trg_feature_flags_updated_at ON feature_flags;
CREATE TRIGGER trg_feature_flags_updated_at
    BEFORE UPDATE ON feature_flags
    FOR EACH ROW
    EXECUTE FUNCTION touch_admin_updated_at();
