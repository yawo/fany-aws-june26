-- AGENTS_15 auth & RBAC schema.
-- Owns the users / sessions / password_resets tables. The organizations
-- table is owned by the admin service (AGENTS_14); the auth service reads
-- org name + id via the user row it stores (mirroring the
-- ``organization_name`` denormalisation the admin service uses).
--
-- The users table extends PLAN_ADDITION_1 §2.2 with the AGENTS_15 §10.1
-- Google-OAuth columns (auth_provider, provider_id, avatar_url,
-- password_hash) so a single table backs email + Google users.

CREATE TABLE IF NOT EXISTS users (
    id               CHAR(26) PRIMARY KEY,
    email            VARCHAR(255) UNIQUE NOT NULL,
    name             VARCHAR(255),
    password_hash    VARCHAR(255),                       -- nullable for OAuth-only users
    role             VARCHAR(50) NOT NULL DEFAULT 'analyst'
                     CHECK (role IN ('analyst','admin')),
    organization_id  CHAR(26),                           -- FK to organizations (AGENTS_14)
    organization_name VARCHAR(255),                      -- denormalised for the auth response
    auth_provider    VARCHAR(50) NOT NULL DEFAULT 'email'
                     CHECK (auth_provider IN ('email','google','sso')),
    provider_id      VARCHAR(255),                       -- Google sub (subject)
    avatar_url       VARCHAR(500),
    status           VARCHAR(50) NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('active','inactive','pending')),
    last_login_at    TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users (email);
CREATE INDEX IF NOT EXISTS idx_users_role ON users (role);
CREATE INDEX IF NOT EXISTS idx_users_status ON users (status);
CREATE INDEX IF NOT EXISTS idx_users_provider ON users (auth_provider, provider_id);

CREATE TABLE IF NOT EXISTS sessions (
    id                  CHAR(26) PRIMARY KEY,
    user_id             CHAR(26) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    refresh_token_hash  VARCHAR(255) NOT NULL,
    user_agent          TEXT,
    ip_address          INET,
    expires_at          TIMESTAMPTZ NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions (expires_at);
CREATE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions (refresh_token_hash);

CREATE TABLE IF NOT EXISTS password_resets (
    id           CHAR(26) PRIMARY KEY,
    user_id      CHAR(26) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   VARCHAR(255) NOT NULL,
    expires_at   TIMESTAMPTZ NOT NULL,
    used_at      TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_password_resets_token ON password_resets (token_hash);
CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets (user_id);

-- Keep updated_at honest on user updates.
CREATE OR REPLACE FUNCTION touch_users_updated_at()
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
    EXECUTE FUNCTION touch_users_updated_at();

-- Seed the default admin + analyst users so the auth service is usable
-- immediately (mirrors the AGENTS_14 admin store seeds; the BFF + admin
-- service already trust these principal ids in dev). Passwords are dev-only
-- and MUST be rotated in any non-dev deployment.
INSERT INTO users (id, email, name, password_hash, role, organization_id,
                   organization_name, auth_provider, status)
VALUES
    ('01HK153X000000000000000008', 'admin@fany.example', 'Fany Admin',
     '$argon2id$dev-only-replace-in-prod', 'admin',
     '01HK153X000000000000000009', 'Fany', 'email', 'active'),
    ('01HK153X000000000000000010', 'analyst@fany.example', 'Fany Analyst',
     '$argon2id$dev-only-replace-in-prod', 'analyst',
     '01HK153X000000000000000009', 'Fany', 'email', 'active')
ON CONFLICT (id) DO NOTHING;


-- AGENTS_16 §2.2: MFA + SSO tables (additive over AGENTS_15).

CREATE TABLE IF NOT EXISTS user_mfa (
    user_id                 CHAR(26) PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    mfa_enabled             BOOLEAN NOT NULL DEFAULT false,
    mfa_secret_encrypted   TEXT,
    backup_codes            JSONB,
    verified_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sso_configurations (
    id                       CHAR(26) PRIMARY KEY,
    organization_id          CHAR(26) NOT NULL REFERENCES organizations(id),
    provider_type            VARCHAR(50) NOT NULL
                             CHECK (provider_type IN ('saml','oidc')),
    name                     VARCHAR(255) NOT NULL,
    config_encrypted         TEXT NOT NULL,
    attribute_mapping        JSONB NOT NULL DEFAULT '{}',
    enabled                  BOOLEAN NOT NULL DEFAULT true,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sso_configurations_org ON sso_configurations (organization_id);

-- SSO users link back to their SSO configuration (AGENTS_16 §2.2).
ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_id CHAR(26) REFERENCES sso_configurations(id);
