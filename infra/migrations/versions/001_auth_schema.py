"""Create auth schema (users, sessions, password_resets).

Revision ID: 001
Revises: None
Create Date: 2024-01-01 00:00:00.000000

Reference: infra/init/auth_schema.sql
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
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
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sessions CASCADE;")
    op.execute("DROP TABLE IF EXISTS users CASCADE;")
