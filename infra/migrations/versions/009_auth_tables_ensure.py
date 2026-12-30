"""Ensure auth tables exist (users, sessions, password_resets, user_mfa).

Revision ID: 009
Revises: 008
Create Date: 2026-12-30

Found live 30 Dec 2026 on the GCP VM: Google callback died with
``relation "users" does not exist``. Root cause chain: the postgres
initdb script ``01-ingestion_schema.sql`` failed (documents self-FK to
``ulid`` before its unique index existed), so docker-entrypoint aborted
the remaining init scripts, including ``auth_schema.sql``; the data
directory then existed, so init never re-ran. Migration 001 creates
users/sessions but not password_resets/user_mfa, and a database whose
alembic_version already sits at 008 would never re-run 001 anyway.

This migration is fully idempotent (IF NOT EXISTS / ON CONFLICT DO
NOTHING): on healthy databases it is a no-op apart from widening the
users.status check to accept 'disabled' (the GCP startup script sets
the seeded analyst to 'disabled', which the original check rejected).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "009"
down_revision: str | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
    CREATE TABLE IF NOT EXISTS users (
        id               CHAR(26) PRIMARY KEY,
        email            VARCHAR(255) UNIQUE NOT NULL,
        name             VARCHAR(255),
        password_hash    VARCHAR(255),
        role             VARCHAR(50) NOT NULL DEFAULT 'analyst'
                         CHECK (role IN ('analyst','admin')),
        organization_id  CHAR(26),
        organization_name VARCHAR(255),
        auth_provider    VARCHAR(50) NOT NULL DEFAULT 'email'
                         CHECK (auth_provider IN ('email','google','sso')),
        provider_id      VARCHAR(255),
        avatar_url       VARCHAR(500),
        status           VARCHAR(50) NOT NULL DEFAULT 'pending'
                         CHECK (status IN ('active','inactive','pending','disabled')),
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

    CREATE TABLE IF NOT EXISTS user_mfa (
        user_id                 CHAR(26) PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        mfa_enabled             BOOLEAN NOT NULL DEFAULT false,
        mfa_secret_encrypted   TEXT,
        backup_codes            JSONB,
        verified_at             TIMESTAMPTZ,
        created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Widen the status check on pre-existing users tables (001/init
    -- shape) so 'disabled' is accepted.
    ALTER TABLE users DROP CONSTRAINT IF EXISTS users_status_check;
    ALTER TABLE users ADD CONSTRAINT users_status_check
        CHECK (status IN ('active','inactive','pending','disabled'));

    -- Seed the default admin + analyst (mirrors infra/init/auth_schema.sql;
    -- placeholder hash cannot log in, startup script rotates the admin).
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
    """
    )
    # sso_configurations FKs organizations (admin-owned); only create it
    # when that table exists, matching auth_schema.sql's shape.
    op.execute(
        """
    DO $$
    BEGIN
        IF to_regclass('organizations') IS NOT NULL THEN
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
            CREATE INDEX IF NOT EXISTS idx_sso_configurations_org
                ON sso_configurations (organization_id);
            ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_id
                CHAR(26) REFERENCES sso_configurations(id);
        END IF;
    END $$;
    """
    )


def downgrade() -> None:
    # Tables may pre-date this migration (001/init); dropping them here
    # could destroy real users. Only narrow the status check back is
    # also unsafe if 'disabled' rows exist. Intentional no-op.
    pass
